from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db import models
from app.schemas.user import ProfileUpdate, UserOut
from app.core.security import hash_password
from app.api.deps import get_current_user

router = APIRouter(prefix="/account", tags=["account"])


@router.put("/profile", response_model=UserOut)
def update_profile(
    data: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if data.username and data.username != current_user.username:
        exists = db.query(models.User).filter(models.User.username == data.username).first()
        if exists:
            raise HTTPException(status_code=400, detail="Nome de usuário já em uso")
        current_user.username = data.username

    if data.password:
        current_user.hashed_password = hash_password(data.password)

    if data.photoUrl is not None:
        current_user.photo_url = data.photoUrl

    db.commit()
    db.refresh(current_user)
    return UserOut.from_orm_user(current_user)


@router.delete("/", status_code=204)
def delete_account(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    db.delete(current_user)  # cascade remove treinos e histórico
    db.commit()
    return None
