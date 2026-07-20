"""
Pydantic schemas for authentication responses.
"""
from pydantic import BaseModel


class TokenResponse(BaseModel):
    """Returned by POST /auth/login on successful authentication."""

    access_token: str
    token_type: str = "bearer"
