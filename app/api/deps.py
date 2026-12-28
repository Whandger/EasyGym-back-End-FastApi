from typing import Any
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db import models
from app.core.security import decode_access_token, is_token_revoked

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Credenciais inválidas ou expiradas",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_token_payload(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    payload = decode_access_token(token)
    if payload is None:
        raise CREDENTIALS_EXCEPTION

    jti = payload["jti"]
    if is_token_revoked(db, jti):
        raise CREDENTIALS_EXCEPTION

    return payload


def get_current_user(
    payload: dict[str, Any] = Depends(get_current_token_payload),
    db: Session = Depends(get_db),
) -> models.User:
    try:
        user_id = int(payload["sub"])
    except (ValueError, TypeError):
        raise CREDENTIALS_EXCEPTION

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise CREDENTIALS_EXCEPTION

    # Valida token_version para garantir revogação global (ex.: troca de senha ou logout-all)
    token_version = payload.get("tv")
    if not isinstance(token_version, int) or token_version != user.token_version:
        raise CREDENTIALS_EXCEPTION

    return user
