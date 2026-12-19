from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_token_payload, get_current_user
from app.core.security import create_access_token, hash_password, revoke_token
from app.db import models
from app.db.database import get_db
from app.schemas.user import ProfileUpdate, UserOut

router = APIRouter(prefix="/account", tags=["account"])


@router.put("/profile", response_model=UserOut)
def update_profile(
    data: ProfileUpdate,
    response: Response,
    payload: dict[str, Any] = Depends(get_current_token_payload),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if data.username and data.username.lower() != current_user.username.lower():
        exists = (
            db.query(models.User)
            .filter(
                func.lower(models.User.username) == data.username.lower(),
                models.User.id != current_user.id,
            )
            .first()
        )
        if exists:
            raise HTTPException(status_code=400, detail="Nome de usuário já em uso")
        current_user.username = data.username
    elif data.username:
        current_user.username = data.username

    password_changed = False
    if data.password:
        current_user.hashed_password = hash_password(data.password)
        # Invalida todos os tokens emitidos antes da troca de senha
        current_user.token_version += 1
        password_changed = True

    if data.photoUrl is not None:
        current_user.photo_url = data.photoUrl

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Nome de usuário já em uso")
    db.refresh(current_user)

    if password_changed:
        # Revoga o jti atual e envia um novo token opcional no header caso o cliente deseje rotacionar
        revoke_token(db, jti=payload["jti"], user_id=current_user.id, exp=payload["exp"])
        new_token = create_access_token(
            subject=str(current_user.id),
            token_version=current_user.token_version,
        )
        response.headers["X-New-Access-Token"] = new_token

    return UserOut.from_orm_user(current_user)


@router.delete("", status_code=204)
def delete_account(
    payload: dict[str, Any] = Depends(get_current_token_payload),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    user_id = current_user.id
    db.delete(current_user)  # cascade remove treinos e histórico
    revoke_token(db, jti=payload["jti"], user_id=user_id, exp=payload["exp"])
    return None
