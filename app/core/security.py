from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

import bcrypt
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.config import settings

MAX_PASSWORD_LENGTH = 128

# Argon2id com parâmetros recomendados pela OWASP (sem truncamento de 72 bytes do bcrypt)
_argon2_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # 64 MiB
    parallelism=4,
    hash_len=32,
    salt_len=16,
)

# Hash dummy usado no login quando o usuário não existe, para mitigar enumeração por timing attack
_DUMMY_PASSWORD_HASH: str = _argon2_hasher.hash("easygym-timing-defense-dummy-secret")


def hash_password(password: str) -> str:
    """Gera hash seguro com Argon2id."""
    if not password or not isinstance(password, str):
        raise ValueError("A senha não pode estar vazia.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"A senha deve ter no máximo {MAX_PASSWORD_LENGTH} caracteres.")
    return _argon2_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifica senha com suporte principal a Argon2id e retrocompatibilidade com hashes bcrypt legados."""
    if not plain_password or not hashed_password:
        return False
    if len(plain_password) > MAX_PASSWORD_LENGTH:
        return False

    # Argon2id (padrão atual)
    if hashed_password.startswith("$argon2"):
        try:
            return _argon2_hasher.verify(hashed_password, plain_password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    # Compatibilidade transparente com hashes bcrypt já salvos no banco
    if hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            pw_bytes = plain_password.encode("utf-8")
            # bcrypt limita a 72 bytes; evita exceção em bcrypt >= 4.1
            if len(pw_bytes) > 72:
                return False
            return bcrypt.checkpw(pw_bytes, hashed_password.encode("utf-8"))
        except (ValueError, TypeError):
            return False

    return False


def verify_dummy_password(plain_password: str) -> None:
    """Executa verificação constante contra hash dummy para igualar o tempo de resposta no login."""
    verify_password(plain_password or "dummy", _DUMMY_PASSWORD_HASH)


def needs_rehash(hashed_password: str) -> bool:
    """Indica se um hash legado (ex.: bcrypt) ou com parâmetros antigos deve ser atualizado para Argon2id."""
    if not hashed_password.startswith("$argon2"):
        return True
    try:
        return _argon2_hasher.check_needs_rehash(hashed_password)
    except InvalidHashError:
        return True


def create_access_token(
    subject: str,
    token_version: int = 1,
    expires_delta: timedelta | None = None,
) -> str:
    """Cria JWT assinado contendo jti (UUID único), iat, nbf, exp, iss, aud, type e token_version."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or settings.ACCESS_TOKEN_EXPIRE)
    jti = str(uuid.uuid4())

    payload: dict[str, Any] = {
        "sub": str(subject),
        "jti": jti,
        "iat": now,
        "nbf": now,
        "exp": expire,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "type": "access",
        "tv": token_version,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decodifica e valida estritamente assinatura, algoritmo, exp, nbf, iss, aud, sub, jti e type."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            issuer=settings.JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            options={
                "require": ["sub", "jti", "exp", "iat", "nbf", "type"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except InvalidTokenError:
        return None

    if payload.get("type") != "access":
        return None

    sub = payload.get("sub")
    jti = payload.get("jti")
    if not isinstance(sub, str) or not sub.strip() or not isinstance(jti, str) or not jti.strip():
        return None

    return payload


def is_token_revoked(db: Session, jti: str) -> bool:
    """Verifica se o jti informado consta na blocklist de tokens revogados."""
    from app.db import models

    return (
        db.query(models.RevokedToken.id)
        .filter(models.RevokedToken.jti == jti)
        .first()
        is not None
    )


def revoke_token(db: Session, jti: str, user_id: int, exp: int | float | datetime) -> None:
    """Adiciona um jti à blocklist persistida e limpa registros já expirados."""
    from app.db import models

    now = datetime.now(timezone.utc)
    if isinstance(exp, (int, float)):
        expires_at = datetime.fromtimestamp(exp, tz=timezone.utc)
    else:
        expires_at = exp

    # Limpa entradas antigas já expiradas para manter a tabela enxuta
    db.query(models.RevokedToken).filter(models.RevokedToken.expires_at < now).delete(
        synchronize_session=False
    )

    if not is_token_revoked(db, jti):
        db.add(
            models.RevokedToken(
                jti=jti,
                user_id=user_id,
                expires_at=expires_at,
                revoked_at=now,
            )
        )
    db.commit()
