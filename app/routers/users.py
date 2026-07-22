"""
Users router — registration and profile management.

Auth rules:
- POST /users/         → public (anyone can register, no token needed)
- GET  /users/me       → authenticated (returns YOUR own profile)
- GET  /users/         → authenticated (list all users — read-only, safe)
- GET  /users/{id}     → authenticated
- PATCH /users/{id}    → authenticated + must be the same user (ownership)
- DELETE /users/{id}   → authenticated + must be the same user (ownership)
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from app.core.dependencies import get_current_user
from app.core.security import hash_password
from app.database import get_db
from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate, UserResponse

router = APIRouter(prefix="/users", tags=["Users"])

# ---------------------------------------------------------------------------
# Private helper
# ---------------------------------------------------------------------------

def _require_same_user(target_user_id: int, current_user: User) -> None:
    """Raise 403 if the authenticated user is trying to modify someone else.

    Args:
        target_user_id: The ID of the user being modified (from the URL).
        current_user:   The authenticated user resolved from the JWT.

    Raises:
        HTTPException 403: If the IDs don't match.
    """
    if target_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only modify your own account",
        )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user (public)",
)
def create_user(user: UserCreate, db: Session = Depends(get_db)):
    """Register a new user account.

    - No authentication required — this is the public sign-up endpoint.
    - Rejects duplicate usernames or emails with 400.

    Returns:
        The created user (without the password hash).
    """
    db_user = db.query(User).filter(
        (User.email == user.email) | (User.username == user.username)
    ).first()
    if db_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username or email already registered",
        )

    db_user = User(
        username=user.username,
        email=user.email,
        hashed_password=hash_password(user.password),
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get your own profile",
)
def get_me(current_user: User = Depends(get_current_user)):
    """Return the profile of the currently authenticated user.

    - No user ID needed in the URL — identity comes from the JWT token.
    - Useful for the frontend to know 'who am I?' after login.

    Returns:
        The authenticated user's profile.
    """
    return current_user


@router.get(
    "/",
    response_model=List[UserResponse],
    summary="List all users (authenticated)",
)
def get_users(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return a paginated list of all registered users.

    - Requires authentication — unauthenticated callers get 401.
    - Read-only, so any logged-in user can view the list.

    Returns:
        A list of user profiles (no password hashes).
    """
    return db.query(User).offset(skip).limit(limit).all()


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    summary="Get a user by ID (authenticated)",
)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetch a single user by their ID.

    - Requires authentication.
    - Any logged-in user can look up any other user's public profile.

    Raises:
        HTTPException 404: If no user with that ID exists.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return user


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    summary="Update your own profile (ownership required)",
)
def update_user(
    user_id: int,
    update: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Partially update a user's profile.

    - Requires authentication.
    - You may ONLY update your own account — updating another user's
      account returns 403 Forbidden.
    - Only fields present in the request body are changed.
    - If ``password`` is included, it is hashed before saving.

    Raises:
        HTTPException 403: Attempting to update another user's account.
        HTTPException 404: User not found.
    """
    _require_same_user(user_id, current_user)

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    update_fields = update.model_dump(exclude_unset=True)

    # Hash the password if the user is changing it
    if "password" in update_fields:
        update_fields["hashed_password"] = hash_password(update_fields.pop("password"))

    for field, value in update_fields.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)
    return user


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete your own account (ownership required)",
)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Permanently delete a user account.

    - Requires authentication.
    - You may ONLY delete your own account — attempting to delete
      another user's account returns 403 Forbidden.

    Raises:
        HTTPException 403: Attempting to delete another user's account.
        HTTPException 404: User not found.
    """
    _require_same_user(user_id, current_user)

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    db.delete(user)
    db.commit()
