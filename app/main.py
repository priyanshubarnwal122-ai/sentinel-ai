"""
SentinelAI — API Monitoring & Incident Management Platform.

Application entry point. Responsibilities:
- Creates all database tables on startup (development mode).
- Registers all API routers with their prefix/tag configuration.
- Starts and stops the APScheduler background scheduler via the FastAPI
  lifespan context manager (the modern replacement for @app.on_event).
- Exposes a root health-check endpoint.

Scheduler design:
- A single ``BackgroundScheduler`` (thread-based, runs alongside uvicorn).
- One recurring job: ``check_engine.run_checks`` fires every 30 seconds.
- The 30-second tick is a *polling interval*, not the per-monitor check
  interval. Each monitor's own ``check_interval`` is enforced inside
  ``run_checks`` by skipping monitors that were checked recently enough.

For production, table creation should be handled by Alembic migrations,
not ``Base.metadata.create_all``. The call here is kept for local development
convenience.
"""
from contextlib import asynccontextmanager
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI

from app.core.check_engine import run_checks
from app.database import Base, engine
from app.routers import auth, monitors, users

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Create all tables (dev convenience — replace with Alembic in production)
# ---------------------------------------------------------------------------
Base.metadata.create_all(bind=engine)


# ---------------------------------------------------------------------------
# Scheduler — one instance, managed by lifespan
# ---------------------------------------------------------------------------
scheduler = BackgroundScheduler(
    job_defaults={
        # If a tick is still running when the next one fires, skip the
        # new trigger rather than stacking jobs. Prevents pile-up if the
        # DB or network is slow.
        "coalesce": True,
        "max_instances": 1,
    }
)


# ---------------------------------------------------------------------------
# Lifespan — startup and shutdown hooks (replaces deprecated @app.on_event)
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan handler.

    Everything before ``yield`` runs on startup.
    Everything after ``yield`` runs on shutdown.
    """
    # --- Startup ---
    scheduler.add_job(
        run_checks,
        trigger="interval",
        seconds=30,
        id="check_engine",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Check engine scheduler started — tick every 30 seconds.")

    yield  # App is running here

    # --- Shutdown ---
    scheduler.shutdown(wait=False)
    logger.info("Check engine scheduler stopped.")


# ---------------------------------------------------------------------------
# Application instance
# ---------------------------------------------------------------------------
app = FastAPI(
    title="SentinelAI",
    description=(
        "API Monitoring & Incident Management Platform. "
        "Monitor external endpoints, track uptime, and manage incidents."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(monitors.router)


# ---------------------------------------------------------------------------
# Root health check
# ---------------------------------------------------------------------------
@app.get("/", tags=["Health"])
def root() -> dict:
    """Basic health check — confirms the application is running."""
    return {
        "status": "ok",
        "service": "SentinelAI",
        "scheduler_running": scheduler.running,
    }
