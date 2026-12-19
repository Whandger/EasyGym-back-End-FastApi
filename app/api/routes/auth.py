from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_token_payload, get_current_user
from app.core.rate_limit import rate_limit
from app.core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    revoke_token,
    verify_dummy_password,
    verify_password,
)
from app.db import models
from app.db.database import get_db
from app.schemas.user import ForgotPassword, TokenResponse, UserOut, UserRegister

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", max_requests=10, window_seconds=300))],
)
def register(data: UserRegister, db: Session = Depends(get_db)):
    exists = (
        db.query(models.User)
        .filter(
            (func.lower(models.User.username) == data.username.lower())
            | (func.lower(models.User.email) == data.email.lower())
        )
        .first()
    )
    if exists:
        raise HTTPException(status_code=400, detail="Usuário ou e-mail já cadastrado")

    user = models.User(
        username=data.username,
        email=data.email,
        hashed_password=hash_password(data.password),
        token_version=1,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Usuário ou e-mail já cadastrado")
    db.refresh(user)

    token = create_access_token(subject=str(user.id), token_version=user.token_version)
    return TokenResponse(access_token=token, user=UserOut.from_orm_user(user))


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("auth_login", max_requests=15, window_seconds=300))],
)
async def login(
    request: Request,
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "").lower()

    # Swagger envia como form data
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        username = form.get("username")
        password = form.get("password")
    # App envia como JSON
    elif "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="JSON inválido no corpo da requisição")
        if not isinstance(body, dict):
            raise HTTPException(status_code=422, detail="O corpo deve ser um objeto JSON")
        username = body.get("username")
        password = body.get("password")
    else:
        raise HTTPException(status_code=400, detail="Content-Type não suportado")

    if not isinstance(username, str) or not isinstance(password, str):
        raise HTTPException(status_code=422, detail="username e password devem ser textos válidos")

    username = username.strip()
    if not username or not password:
        raise HTTPException(status_code=422, detail="username e password são obrigatórios")

    user = (
        db.query(models.User)
        .filter(func.lower(models.User.username) == username.lower())
        .first()
    )

    if not user:
        # Defesa contra enumeração de usuários por tempo de resposta (timing attack)
        verify_dummy_password(password)
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")

    if not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")

    # Migração transparente de hashes legados (ex.: bcrypt -> Argon2id)
    if needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(password)
        db.commit()
        db.refresh(user)

    token = create_access_token(subject=str(user.id), token_version=user.token_version)
    return TokenResponse(access_token=token, user=UserOut.from_orm_user(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    payload: dict[str, Any] = Depends(get_current_token_payload),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoga o JWT atual adicionando seu jti à blocklist persistida."""
    revoke_token(db, jti=payload["jti"], user_id=current_user.id, exp=payload["exp"])
    return None


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(
    payload: dict[str, Any] = Depends(get_current_token_payload),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoga todas as sessões ativas do usuário incrementando token_version e bloqueando o jti atual."""
    current_user.token_version += 1
    revoke_token(db, jti=payload["jti"], user_id=current_user.id, exp=payload["exp"])
    return None


@router.post(
    "/forgot-password",
    dependencies=[Depends(rate_limit("auth_forgot", max_requests=5, window_seconds=300))],
)
def forgot_password(data: ForgotPassword, db: Session = Depends(get_db)):
    user = (
        db.query(models.User)
        .filter(func.lower(models.User.email) == data.email.lower())
        .first()
    )
    # Resposta genérica sempre, para não revelar se o e-mail existe ou não.
    # Aqui é onde entraria o envio real de e-mail (ex: com um serviço de e-mail transacional).
    if user:
        pass
    return {"message": "Se o e-mail existir em nossa base, um link de recuperação foi enviado."}


@router.get("/me", response_model=UserOut)
def me(current_user: models.User = Depends(get_current_user)):
    return UserOut.from_orm_user(current_user)
