import os
from datetime import timedelta


def _build_database_url() -> str:
    # Se DATABASE_URL foi passada diretamente, ela sempre vence (útil para
    # serviços gerenciados como Railway/Render/Supabase, que fornecem a URL pronta).
    explicit = os.getenv("DATABASE_URL")
    if explicit:
        return explicit

    # Caso contrário, monta a partir das variáveis padrão do Postgres
    # (as mesmas usadas pelo serviço postgres do docker-compose).
    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD")
    host = os.getenv("POSTGRES_HOST")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB")

    if user and password and host and db:
        return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"

    # Fallback para desenvolvimento local sem Docker/Postgres.
    return "sqlite:///./easygym.db"


class Settings:
    PROJECT_NAME: str = "EasyGym API"

    DATABASE_URL: str = _build_database_url()

    # JWT
    SECRET_KEY: str = os.getenv("SECRET_KEY", "CHANGE_ME_EM_PRODUCAO_super_secreto")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE: timedelta = timedelta(hours=int(os.getenv("ACCESS_TOKEN_EXPIRE_HOURS", "24")))

    # CORS - adicione aqui a URL do seu frontend em produção (ex: GitHub Pages)
    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,https://whandger.github.io",
        ).split(",")
        if origin.strip()
    ]


settings = Settings()
