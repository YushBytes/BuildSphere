from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.platform.schemas.user import UserCreate, UserRead
from src.platform.services import users as users_service
from src.platform.services.auth import get_current_user
from .deps import get_db

router = APIRouter(prefix="/platform/users", tags=["platform-users"])


@router.post("", response_model=UserRead, status_code=201)
def create_user(payload: UserCreate, db: Session = Depends(get_db)):
    return users_service.create_user(db, email=payload.email, name=payload.name)


@router.get("/me", response_model=UserRead)
def get_me(current_user=Depends(get_current_user)):
    return current_user
