from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import User


def create(db: Session, *, email: str, name: str) -> User:
    user = User(email=email, name=name)
    db.add(user)
    db.flush()
    return user


def get_by_id(db: Session, user_id: str) -> Optional[User]:
    return db.get(User, user_id)


def get_by_email(db: Session, email: str) -> Optional[User]:
    return db.execute(select(User).where(User.email == email)).scalar_one_or_none()
