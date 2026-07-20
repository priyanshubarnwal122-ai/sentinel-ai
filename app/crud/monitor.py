"""
CRUD operations for the Monitor resource.

Design principles:
- This layer has ZERO HTTP concerns — no HTTPException, no status codes.
- All functions accept and return SQLAlchemy ORM objects + Pydantic schemas.
- Ownership checks live in the router layer, not here, keeping functions reusable.
- ``update_monitor`` explicitly sets ``updated_at`` as a safety net in case
  SQLAlchemy's ``onupdate`` hook doesn't fire (e.g., no-op column update).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.models.monitor import Monitor
from app.schemas.monitor import MonitorCreate, MonitorUpdate


def create_monitor(
    db: Session,
    data: MonitorCreate,
    owner_id: int,
) -> Monitor:
    """Persist a new Monitor owned by the given user.

    Args:
        db: Active SQLAlchemy session.
        data: Validated ``MonitorCreate`` payload from the request body.
        owner_id: The primary key of the authenticated user creating this monitor.

    Returns:
        The newly created Monitor ORM instance (DB-refreshed with generated ID
        and server-set timestamps).
    """
    db_monitor = Monitor(
        **data.model_dump(),
        owner_id=owner_id,
    )
    db.add(db_monitor)
    db.commit()
    db.refresh(db_monitor)
    return db_monitor


def get_monitor_by_id(db: Session, monitor_id: int) -> Optional[Monitor]:
    """Fetch a single Monitor by its primary key.

    Args:
        db: Active SQLAlchemy session.
        monitor_id: The primary key to look up.

    Returns:
        The matching Monitor ORM instance, or ``None`` if not found.
    """
    return db.query(Monitor).filter(Monitor.id == monitor_id).first()


def get_monitors_by_owner(
    db: Session,
    owner_id: int,
    skip: int = 0,
    limit: int = 100,
) -> list[Monitor]:
    """Fetch a paginated list of Monitors belonging to a user.

    Results are ordered newest-first (``created_at DESC``) so new monitors
    appear at the top without the client having to sort.

    Args:
        db: Active SQLAlchemy session.
        owner_id: The primary key of the owning user.
        skip: Number of records to skip (zero-based offset for pagination).
        limit: Maximum number of records to return (hard capped at 100 by the
               router — this parameter is passed through for flexibility).

    Returns:
        A list (possibly empty) of Monitor ORM instances.
    """
    return (
        db.query(Monitor)
        .filter(Monitor.owner_id == owner_id)
        .order_by(Monitor.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def update_monitor(
    db: Session,
    monitor: Monitor,
    data: MonitorUpdate,
) -> Monitor:
    """Apply a partial or full update to an existing Monitor.

    Only fields explicitly included in the request body are written
    (``exclude_unset=True``).  Fields not present in the payload are
    left untouched in the database.

    ``updated_at`` is set explicitly here as a defensive measure in
    addition to the model's ``onupdate`` hook.

    Args:
        db: Active SQLAlchemy session.
        monitor: The ORM instance to modify. Must already be fetched and
                 ownership-verified by the calling router.
        data: Validated ``MonitorUpdate`` payload containing only the
              fields the caller wants to change.

    Returns:
        The updated and DB-refreshed Monitor ORM instance.
    """
    update_fields = data.model_dump(exclude_unset=True)

    for field, value in update_fields.items():
        setattr(monitor, field, value)

    # Defensive explicit touch — ensures updated_at is always current
    monitor.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(monitor)
    return monitor


def delete_monitor(db: Session, monitor: Monitor) -> None:
    """Permanently delete a Monitor record.

    Args:
        db: Active SQLAlchemy session.
        monitor: The ORM instance to delete. Must already be fetched and
                 ownership-verified by the calling router.
    """
    db.delete(monitor)
    db.commit()
