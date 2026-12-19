import re
from pydantic import BaseModel, EmailStr, ConfigDict, Field, field_validator

from app.core.security import MAX_PASSWORD_LENGTH

_DATA_IMAGE_RE = re.compile(
    r"^data:image/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)
_HTTP_URL_RE = re.compile(r"^https?://[^\s<>\"']+$", re.IGNORECASE)
_MAX_PHOTO_URL_LEN = 2_800_000  # ~2 MiB em base64


def _validate_username(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 50:
        raise ValueError("O nome de usuário deve ter entre 2 e 50 caracteres.")
    if any(ord(ch) < 32 for ch in cleaned):
        raise ValueError("O nome de usuário contém caracteres inválidos.")
    return cleaned


def _validate_password(value: str) -> str:
    if not value or not value.strip():
        raise ValueError("A senha não pode estar vazia.")
    if len(value) < 6:
        raise ValueError("A senha deve ter pelo menos 6 caracteres.")
    if len(value) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"A senha deve ter no máximo {MAX_PASSWORD_LENGTH} caracteres.")
    return value


class UserRegister(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=2, max_length=50)
    password: str = Field(..., min_length=6, max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return _validate_username(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password(v)


class UserLogin(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=MAX_PASSWORD_LENGTH)


class ForgotPassword(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    email: str
    photoUrl: str | None = None

    @classmethod
    def from_orm_user(cls, user):
        return cls(
            id=str(user.id),
            username=user.username,
            email=user.email,
            photoUrl=user.photo_url,
        )


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProfileUpdate(BaseModel):
    username: str | None = None
    password: str | None = None
    photoUrl: str | None = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_username(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_password(v)

    @field_validator("photoUrl")
    @classmethod
    def validate_photo_url(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return v
        if len(v) > _MAX_PHOTO_URL_LEN:
            raise ValueError("A imagem de perfil excede o limite permitido (2 MB).")
        if not (_DATA_IMAGE_RE.match(v) or _HTTP_URL_RE.match(v)):
            raise ValueError(
                "Formato de foto inválido. Envie uma imagem (PNG, JPEG, WEBP, GIF) ou URL http(s)."
            )
        return v
