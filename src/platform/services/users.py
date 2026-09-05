from sqlalchemy.orm import Session

from src.platform.models import User
from src.platform.repositories import users as users_repo
from . import audit
from .errors import ConflictError


def create_user(db: Session, *, email: str, name: str) -> User:
    if users_repo.get_by_email(db, email) is not None:
        raise ConflictError(f"Email {email!r} is already registered.")

    user = users_repo.create(db, email=email, name=name)
    audit.record(db, action="user.created", resource_type="user", resource_id=user.id, user_id=user.id)
    db.commit()
    db.refresh(user)
    return user
