"""
SQLAlchemy ORM model for the ``monitors`` table.

Each Monitor represents a single API endpoint that SentinelAI
will periodically probe and record health data for.
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base


class Monitor(Base):
    """ORM representation of a monitored API endpoint."""

    __tablename__ = "monitors"

    # ---------------------------------------------------------------------------
    # Primary key
    # ---------------------------------------------------------------------------
    id = Column(Integer, primary_key=True, index=True)

    # ---------------------------------------------------------------------------
    # Configuration fields (set by the user via API)
    # ---------------------------------------------------------------------------
    name = Column(String(255), nullable=False)
    url = Column(String(2048), nullable=False)
    method = Column(String(10), nullable=False, default="GET")
    check_interval = Column(Integer, nullable=False, default=60)
    expected_status_code = Column(Integer, nullable=False, default=200)
    is_active = Column(Boolean, nullable=False, default=True)

    # ---------------------------------------------------------------------------
    # Runtime fields (populated by the async check engine, not the CRUD API)
    # ---------------------------------------------------------------------------
    last_checked = Column(DateTime, nullable=True)
    last_status_code = Column(Integer, nullable=True)
    last_response_time_ms = Column(Float, nullable=True)

    # ---------------------------------------------------------------------------
    # Ownership & timestamps
    # ---------------------------------------------------------------------------
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    # ---------------------------------------------------------------------------
    # Relationships
    # ---------------------------------------------------------------------------
    owner = relationship("User", back_populates="monitors")
