"""
Check Engine — SentinelAI Phase 2.

Responsibilities:
- On each scheduler tick, determine which active monitors are *due* for a probe
  (i.e., ``last_checked`` is older than ``check_interval`` seconds ago, or NULL).
- Probe each due monitor concurrently using ``httpx.AsyncClient`` with a
  bounded semaphore (max 10 simultaneous requests) so one slow endpoint
  cannot stall the entire tick.
- Write ``last_checked``, ``last_status_code``, and ``last_response_time_ms``
  back to the DB via ``crud.monitor.update_check_result``.
- Treat any network-level failure (timeout, DNS error, connection refused)
  as a DOWN result — store ``status_code=None`` and ``response_time_ms=None``
  so downstream phases (Phase 3 Incidents) can detect UP vs DOWN cleanly.

Design decisions:
- Single recurring job (30-second tick) with per-monitor ``check_interval``
  filtering inside the job — simpler than N individual scheduled jobs, and
  avoids scheduler state drift when monitors are created/deleted at runtime.
- ``asyncio.run()`` bridges the APScheduler sync job into async httpx calls.
  APScheduler 3.x's AsyncIOScheduler can run coroutines natively, but it
  requires sharing the event loop with uvicorn, which is fragile. The
  sync-job + asyncio.run() approach is self-contained and predictable.
- The DB session is opened and closed inside each tick, independent of
  FastAPI's ``get_db()`` dependency (which is request-scoped only).
- Extension point for Phase 3: after writing results, the code logs whether
  a monitor is UP or DOWN. Replace/extend the ``_log_result`` helper with
  Incident creation logic in Phase 3 without touching anything else here.
"""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from app.crud.monitor import get_active_monitors, update_check_result
from app.database import SessionLocal
from app.models.monitor import Monitor

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# How many monitors we probe at the same time inside one tick.
# Prevents thundering-herd if a user has hundreds of monitors.
_MAX_CONCURRENT_PROBES: int = 10

# Hard timeout per individual HTTP probe (seconds).
# Must be shorter than the scheduler tick interval.
_PROBE_TIMEOUT_SECONDS: float = 10.0


# ---------------------------------------------------------------------------
# Individual probe logic
# ---------------------------------------------------------------------------

async def _probe_monitor(
    monitor: Monitor,
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
) -> tuple[Monitor, Optional[int], Optional[float], datetime]:
    """Fire a single HTTP probe against one monitor's URL.

    Runs under the shared ``semaphore`` so concurrency is bounded.

    Args:
        monitor:   The Monitor ORM instance to probe (read-only here).
        client:    The shared ``httpx.AsyncClient`` for this tick.
        semaphore: Shared semaphore limiting concurrent probes.

    Returns:
        A 4-tuple of:
            - monitor         : the same Monitor instance (for CRUD write-back)
            - status_code     : HTTP status code, or None on connection failure
            - response_time_ms: round-trip in milliseconds, or None on failure
            - checked_at      : UTC timestamp captured before the request fired
    """
    checked_at = datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC for SQLAlchemy
    status_code: Optional[int] = None
    response_time_ms: Optional[float] = None

    async with semaphore:
        t_start = time.perf_counter()
        try:
            response = await client.request(
                method=monitor.method,
                url=monitor.url,
                timeout=_PROBE_TIMEOUT_SECONDS,
                follow_redirects=True,
            )
            elapsed = (time.perf_counter() - t_start) * 1000
            status_code = response.status_code
            response_time_ms = round(elapsed, 2)

        except httpx.TimeoutException:
            logger.warning(
                "Monitor %d (%s) timed out after %.1fs",
                monitor.id, monitor.url, _PROBE_TIMEOUT_SECONDS,
            )
        except httpx.RequestError as exc:
            # Covers DNS failure, connection refused, SSL errors, etc.
            logger.warning(
                "Monitor %d (%s) request error: %s",
                monitor.id, monitor.url, exc,
            )

    return monitor, status_code, response_time_ms, checked_at


# ---------------------------------------------------------------------------
# Per-tick orchestration (async)
# ---------------------------------------------------------------------------

async def _run_tick_async(due_monitors: list[Monitor]) -> list[tuple]:
    """Probe all due monitors concurrently and return their results.

    Uses a single shared ``AsyncClient`` (connection pooling) and a
    semaphore to cap concurrent requests at ``_MAX_CONCURRENT_PROBES``.

    Args:
        due_monitors: Monitors that are active and overdue for a check.

    Returns:
        List of (monitor, status_code, response_time_ms, checked_at) tuples.
    """
    semaphore = asyncio.Semaphore(_MAX_CONCURRENT_PROBES)
    async with httpx.AsyncClient() as client:
        tasks = [
            _probe_monitor(m, client, semaphore)
            for m in due_monitors
        ]
        results = await asyncio.gather(*tasks, return_exceptions=False)
    return list(results)


# ---------------------------------------------------------------------------
# Extension point for Phase 3 (Incident creation)
# ---------------------------------------------------------------------------

def _log_result(
    monitor: Monitor,
    status_code: Optional[int],
) -> None:
    """Log probe outcome and mark extension point for Phase 3 Incidents.

    In Phase 3, replace this function body (or call it and then also
    create/resolve Incident records) based on the UP/DOWN transition.

    Args:
        monitor:     The probed Monitor ORM instance.
        status_code: Actual HTTP status code, or None on failure.
    """
    is_up = (status_code is not None and status_code == monitor.expected_status_code)

    if is_up:
        logger.info(
            "Monitor %d [%s] UP — %s returned %d (expected %d)",
            monitor.id, monitor.name, monitor.url,
            status_code, monitor.expected_status_code,
        )
    else:
        logger.warning(
            "Monitor %d [%s] DOWN — %s returned %s (expected %d)",
            monitor.id, monitor.name, monitor.url,
            status_code if status_code is not None else "no response",
            monitor.expected_status_code,
        )

    # -----------------------------------------------------------------
    # PHASE 3 EXTENSION POINT
    # -----------------------------------------------------------------
    # To add incident creation, import and call something like:
    #
    #   from app.crud.incident import open_incident, resolve_incident
    #
    #   if not is_up:
    #       open_incident(db, monitor)   # no-op if one is already open
    #   else:
    #       resolve_incident(db, monitor) # no-op if none is open
    #
    # The monitor object and the is_up boolean are all the context needed.
    # -----------------------------------------------------------------


# ---------------------------------------------------------------------------
# Scheduled job entry point (sync — called by APScheduler)
# ---------------------------------------------------------------------------

def run_checks() -> None:
    """Scheduler tick entry point — called every 30 seconds by APScheduler.

    1. Opens its own DB session (independent of FastAPI's request scope).
    2. Fetches all active monitors.
    3. Filters to those that are due (``last_checked`` is None or older
       than ``check_interval`` seconds).
    4. Runs async probes via ``asyncio.run()``.
    5. Writes results back via ``update_check_result``.
    6. Closes the session in ``finally`` to prevent connection leaks.

    This function is intentionally sync so APScheduler can call it
    without needing to share an event loop with uvicorn.
    """
    db: Session = SessionLocal()
    try:
        active_monitors = get_active_monitors(db)
        if not active_monitors:
            logger.debug("Check engine tick: no active monitors, skipping.")
            return

        # ---------------------------------------------------------------
        # Filter: only probe monitors that are actually due this tick.
        # ---------------------------------------------------------------
        now = datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC
        due: list[Monitor] = []

        for monitor in active_monitors:
            if monitor.last_checked is None:
                # Never been checked — always due immediately.
                due.append(monitor)
            else:
                elapsed_since_last = (now - monitor.last_checked).total_seconds()
                if elapsed_since_last >= monitor.check_interval:
                    due.append(monitor)

        if not due:
            logger.debug(
                "Check engine tick: %d active monitors, none due yet.",
                len(active_monitors),
            )
            return

        logger.info(
            "Check engine tick: probing %d/%d monitors.",
            len(due), len(active_monitors),
        )

        # ---------------------------------------------------------------
        # Run all probes concurrently.
        # ---------------------------------------------------------------
        results = asyncio.run(_run_tick_async(due))

        # ---------------------------------------------------------------
        # Write results back to DB.
        # ---------------------------------------------------------------
        for monitor, status_code, response_time_ms, checked_at in results:
            update_check_result(
                db,
                monitor,
                status_code=status_code,
                response_time_ms=response_time_ms,
                checked_at=checked_at,
            )
            _log_result(monitor, status_code)

    except Exception:
        logger.exception("Unhandled error in check engine tick — will retry next tick.")
    finally:
        db.close()
