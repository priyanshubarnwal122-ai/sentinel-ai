from pydantic import BaseModel, HttpUrl
from datetime import datetime
from typing import Optional


class MonitorBase(BaseModel):
    name: str
    url: HttpUrl
    method: str = "GET"
    interval_seconds: int = 60
    expected_status_code: int = 200


class MonitorCreate(MonitorBase):
    pass


class MonitorUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[HttpUrl] = None
    method: Optional[str] = None
    interval_seconds: Optional[int] = None
    is_active: Optional[bool] = None
    expected_status_code: Optional[int] = None


class MonitorResponse(MonitorBase):
    id: int
    is_active: bool
    last_checked: Optional[datetime] = None
    last_status_code: Optional[int] = None
    last_response_time_ms: Optional[float] = None
    owner_id: int
    created_at: datetime

    class Config:
        from_attributes = True
