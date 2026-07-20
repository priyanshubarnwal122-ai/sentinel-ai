"""
Authentication router — issues JWT access tokens via username/password login.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.security import create_access_token, verify_password
from app.database import get_db
from app.models.user import User
from app.schemas.auth import TokenResponse

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login — obtain a JWT access token",
)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate with username and password; receive a JWT bearer token.

    The token must be passed in the ``Authorization: Bearer <token>`` header
    for all protected endpoints.

    - Looks up the user by ``username``.
    - Verifies the plaintext password against the stored bcrypt hash.
    - Returns a signed JWT on success.

    Args:
        form_data: ``application/x-www-form-urlencoded`` body with
                   ``username`` and ``password`` fields.
        db: Database session.

    Returns:
        A ``TokenResponse`` containing ``access_token`` and ``token_type``.

    Raises:
        HTTPException 401: If credentials are incorrect or user not found.
    """
    user: User | None = (
        db.query(User).filter(User.username == form_data.username).first()
    )

    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(data={"sub": str(user.id)})
    return TokenResponse(access_token=access_token, token_type="bearer")
