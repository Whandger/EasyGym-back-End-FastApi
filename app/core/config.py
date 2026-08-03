import os
from datetime import timedelta

class Settings:
    PROJECT_NAME: str = "EasyGym API"

    # Banco de dados (SQLite por padrão, troque via env DATABASE_URL para Postgres/MySQL etc.)
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./data/easygym.db")

    # JWT
    SECRET_KEY: str = os.getenv("SECRET_KEY", "CHANGE_ME_EM_PRODUCAO_super_secreto")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE: timedelta = timedelta(hours=int(os.getenv("ACCESS_TOKEN_EXPIRE_HOURS", "24")))

    # CORS - adicione aqui a URL do seu frontend em produção (ex: GitHub Pages)
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://whandger.github.io",
    ]

settings = Settings()
