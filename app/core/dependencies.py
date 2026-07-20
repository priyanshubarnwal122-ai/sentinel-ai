"""
FastAPI dependency providers shared across all protected routers.

Import ``get_current_user`` in any router that requires authentication:

    from app.core.dependencies import get_current_user
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database import get_db
from app.models.user import User

# Points FastAPI's OpenAPI UI to the correct login URL so the
# "Authorize" button in /docs works out of the box.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the currently authenticated user from the JWT bearer token.

    This dependency:
    1. Extracts the token from the ``Authorization: Bearer <token>`` header.
    2. Decodes and validates the JWT signature and expiry.
    3. Fetches the corresponding User from the database.
    4. Raises 401 if any step fails.
    5. Raises 403 if the user account is deactivated.

    Args:
        token: Raw JWT string injected by FastAPI from the auth header.
        db: Database session injected via ``get_db``.

    Returns:
        The authenticated and active User ORM instance.

    Raises:
        HTTPException 401: Token missing, malformed, expired, or user not found.
        HTTPException 403: User account is inactive.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception

    # ``sub`` stores the user ID as a string (standard JWT claim)
    raw_sub = payload.get("sub")
    if raw_sub is None:
        raise credentials_exception

    try:
        user_id = int(raw_sub)
    except (ValueError, TypeError):
        raise credentials_exception

    user: User | None = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )

    return user
