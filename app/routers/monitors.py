"""
Monitor REST API endpoints.

All endpoints are protected — a valid JWT bearer token is required.
Users may only read and modify their own monitors; attempts to access
another user's monitor return 403 Forbidden, not 404, to avoid
leaking the existence of resources.

Flow:
    HTTP Request
        → FastAPI validates request body (Pydantic 422 on failure)
        → get_current_user() resolves authenticated user (401 if invalid)
        → _get_owned_monitor() fetches + checks ownership (404 / 403)
        → crud.monitor.*() performs the DB operation
        → MonitorResponse serialises and returns the result
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.crud import monitor as monitor_crud
from app.database import get_db
from app.models.monitor import Monitor
from app.models.user import User
from app.schemas.monitor import MonitorCreate, MonitorResponse, MonitorUpdate

router = APIRouter(prefix="/monitors", tags=["Monitors"])


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _get_owned_monitor(
    monitor_id: int,
    db: Session,
    current_user: User,
) -> Monitor:
    """Fetch a monitor and verify the requesting user owns it.

    This helper is shared by GET/{id}, PUT/{id}, and DELETE/{id} to
    avoid duplicating the fetch + ownership-check logic.

    Args:
        monitor_id: The monitor's primary key from the URL path.
        db: Active database session.
        current_user: The authenticated user resolved by ``get_current_user``.

    Returns:
        The Monitor ORM instance if found and owned by ``current_user``.

    Raises:
        HTTPException 404: Monitor does not exist.
        HTTPException 403: Monitor exists but belongs to another user.
    """
    monitor = monitor_crud.get_monitor_by_id(db, monitor_id)

    if monitor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Monitor with id={monitor_id} not found",
        )

    if monitor.owner_id != current_user.id:
        # Intentionally 403 (not 404) — we confirm the resource exists
        # but deny access. Returning 404 here would hide info but also
        # confuse legitimate debugging for the owner.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this monitor",
        )

    return monitor


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/",
    response_model=MonitorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new monitor",
)
def create_monitor(
    payload: MonitorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MonitorResponse:
    """Create a new API monitor owned by the authenticated user.

    Validates the URL, HTTP method, and check_interval before writing to
    the database. The ``owner_id`` is injected from the JWT — it is never
    accepted from the request body.

    Returns:
        The created monitor with server-generated ``id``, ``created_at``,
        and ``updated_at`` fields.
    """
    return monitor_crud.create_monitor(db, payload, owner_id=current_user.id)


@router.get(
    "/",
    response_model=List[MonitorResponse],
    summary="List all monitors for the current user",
)
def list_monitors(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[MonitorResponse]:
    """Return a paginated list of all monitors owned by the authenticated user.

    Results are ordered newest-first. Use ``skip`` and ``limit`` for
    cursor-style pagination (e.g., ``?skip=0&limit=20``).

    Returns:
        A (possibly empty) list of monitor objects.
    """
    return monitor_crud.get_monitors_by_owner(
        db,
        owner_id=current_user.id,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{monitor_id}",
    response_model=MonitorResponse,
    summary="Get a single monitor by ID",
)
def get_monitor(
    monitor_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MonitorResponse:
    """Fetch the details of a single monitor by its ID.

    Returns:
        The monitor object.

    Raises:
        404: Monitor not found.
        403: Monitor belongs to a different user.
    """
    return _get_owned_monitor(monitor_id, db, current_user)


@router.put(
    "/{monitor_id}",
    response_model=MonitorResponse,
    summary="Update a monitor (full or partial)",
)
def update_monitor(
    monitor_id: int,
    payload: MonitorUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MonitorResponse:
    """Update configuration fields on an existing monitor.

    Only the fields included in the request body are changed — this
    endpoint behaves as a partial update despite using ``PUT``, because
    ``MonitorUpdate`` has all-optional fields (more ergonomic than requiring
    a full representation on every update).

    Returns:
        The updated monitor with a refreshed ``updated_at`` timestamp.

    Raises:
        404: Monitor not found.
        403: Monitor belongs to a different user.
    """
    monitor = _get_owned_monitor(monitor_id, db, current_user)
    return monitor_crud.update_monitor(db, monitor, payload)


@router.delete(
    "/{monitor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a monitor",
)
def delete_monitor(
    monitor_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    """Permanently delete a monitor and all its associated data.

    Returns:
        204 No Content on success (no response body).

    Raises:
        404: Monitor not found.
        403: Monitor belongs to a different user.
    """
    monitor = _get_owned_monitor(monitor_id, db, current_user)
    monitor_crud.delete_monitor(db, monitor)
