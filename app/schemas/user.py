from pydantic import BaseModel, EmailStr, ConfigDict


class UserRegister(BaseModel):
    email: EmailStr
    username: str
    password: str


class UserLogin(BaseModel):
    username: str
    password: str


class ForgotPassword(BaseModel):
    email: EmailStr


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
