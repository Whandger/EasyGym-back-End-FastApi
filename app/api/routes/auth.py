from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db import models
from app.schemas.user import UserRegister, UserLogin, ForgotPassword, TokenResponse, UserOut
from app.core.security import hash_password, verify_password, create_access_token
from app.api.deps import get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(data: UserRegister, db: Session = Depends(get_db)):
    exists = db.query(models.User).filter(
        (models.User.username == data.username) | (models.User.email == data.email)
    ).first()
    if exists:
        raise HTTPException(status_code=400, detail="Usuário ou e-mail já cadastrado")

    user = models.User(
        username=data.username,
        email=data.email,
        hashed_password=hash_password(data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=str(user.id))
    return TokenResponse(access_token=token, user=UserOut.from_orm_user(user))


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "")

    # Swagger envia como form data
    if "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        username = form.get("username")
        password = form.get("password")
    # App envia como JSON
    elif "application/json" in content_type:
        body = await request.json()
        username = body.get("username")
        password = body.get("password")
    else:
        raise HTTPException(status_code=400, detail="Content-Type não suportado")

    if not username or not password:
        raise HTTPException(status_code=422, detail="username e password são obrigatórios")

    user = db.query(models.User).filter(models.User.username == username).first()
    if not user or not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")

    token = create_access_token(subject=str(user.id))
    return TokenResponse(access_token=token, user=UserOut.from_orm_user(user))


@router.post("/forgot-password")
def forgot_password(data: ForgotPassword, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == data.email).first()
    # Resposta genérica sempre, para não revelar se o e-mail existe ou não.
    # Aqui é onde entraria o envio real de e-mail (ex: com um serviço de e-mail transacional).
    if user:
        pass
    return {"message": "Se o e-mail existir em nossa base, um link de recuperação foi enviado."}


@router.get("/me", response_model=UserOut)
def me(current_user: models.User = Depends(get_current_user)):
    return UserOut.from_orm_user(current_user)
