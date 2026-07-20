"""
Pydantic schemas for the Monitor CRUD module.

Design decisions:
- ``AnyHttpUrl`` validates the URL structure; a ``field_validator`` coerces
  the result to a plain ``str`` before it reaches the ORM, avoiding Pydantic
  v2's ``Url`` object being passed to SQLAlchemy.
- ``HttpMethod`` is a ``Literal`` type — invalid methods are rejected at the
  validation layer with a clear 422 error, never reaching the database.
- ``check_interval`` is bounded [5, 86400] seconds — polling faster than 5s
  is operationally dangerous; 86400s = 24 hours is the practical upper limit.
- ``expected_status_code`` is bounded [100, 599] per HTTP spec.
- ``MonitorUpdate`` uses ``model_dump(exclude_unset=True)`` in the CRUD layer
  so only explicitly provided fields are written — true partial update behaviour.
"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import AnyHttpUrl, BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# Allowed HTTP methods
# ---------------------------------------------------------------------------
HttpMethod = Literal["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD"]


class MonitorBase(BaseModel):
    """Shared fields used by create and response schemas."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Human-readable label for this monitor",
        examples=["Production API Health"],
    )
    url: AnyHttpUrl = Field(
        ...,
        description="The full URL to probe (must be http or https)",
        examples=["https://api.example.com/health"],
    )
    method: HttpMethod = Field(
        "GET",
        description="HTTP method to use for the probe request",
    )
    check_interval: int = Field(
        60,
        ge=5,
        le=86400,
        description="How often to probe the URL, in seconds (min 5, max 86400)",
    )
    expected_status_code: int = Field(
        200,
        ge=100,
        le=599,
        description="HTTP status code that signals a healthy response",
    )

    @field_validator("url", mode="before")
    @classmethod
    def coerce_url_to_str(cls, v: object) -> str:
        """Normalise AnyHttpUrl to a plain string for SQLAlchemy compatibility."""
        return str(v)


class MonitorCreate(MonitorBase):
    """Request body for ``POST /monitors/``.

    Inherits all fields and validators from ``MonitorBase``.
    No extra fields are required at creation time; ``owner_id`` is
    injected server-side from the authenticated user's JWT.
    """


class MonitorUpdate(BaseModel):
    """Request body for ``PUT /monitors/{id}``.

    All fields are optional — supply only the fields you want to change.
    The CRUD layer uses ``model_dump(exclude_unset=True)`` to ensure
    that omitted fields are never overwritten.
    """

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    url: Optional[AnyHttpUrl] = Field(None, description="Updated probe URL")
    method: Optional[HttpMethod] = None
    check_interval: Optional[int] = Field(None, ge=5, le=86400)
    expected_status_code: Optional[int] = Field(None, ge=100, le=599)
    is_active: Optional[bool] = Field(
        None, description="Set False to pause monitoring without deleting"
    )

    @field_validator("url", mode="before")
    @classmethod
    def coerce_url_to_str(cls, v: object) -> Optional[str]:
        """Normalise AnyHttpUrl to a plain string; pass through None."""
        if v is None:
            return None
        return str(v)


class MonitorResponse(MonitorBase):
    """Full monitor representation returned by all read/write endpoints."""

    id: int
    is_active: bool
    owner_id: int

    # Runtime health data (written by the async check engine)
    last_checked: Optional[datetime] = None
    last_status_code: Optional[int] = None
    last_response_time_ms: Optional[float] = None

    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
