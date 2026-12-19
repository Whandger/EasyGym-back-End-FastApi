import logging
import os
import secrets
from datetime import timedelta
from dotenv import load_dotenv

# Carrega variáveis do arquivo .env em desenvolvimento local (sem sobrescrever env do sistema/Docker)
load_dotenv()

logger = logging.getLogger(__name__)

_INSECURE_SECRET_MARKERS = (
    "CHANGE_ME",
    "troque-esta-chave",
    "secret",
    "default",
)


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


def _resolve_secret_key(environment: str) -> str:
    raw = os.getenv("SECRET_KEY", "").strip()
    is_placeholder = any(marker.lower() in raw.lower() for marker in _INSECURE_SECRET_MARKERS)
    is_weak = len(raw) < 32 or is_placeholder

    if environment == "production":
        if not raw or is_weak:
            raise RuntimeError(
                "SECRET_KEY ausente ou insegura em produção. Defina uma chave aleatória com pelo menos 32 caracteres."
            )
        return raw

    if not raw:
        generated = secrets.token_urlsafe(48)
        logger.warning(
            "SECRET_KEY não definida; usando chave efêmera aleatória para ambiente '%s'. "
            "Defina SECRET_KEY no .env para manter sessões entre reinícios.",
            environment,
        )
        return generated

    if is_weak:
        logger.warning(
            "SECRET_KEY atual parece fraca ou placeholder (tamanho < 32). "
            "Substitua por uma chave forte gerada com secrets.token_urlsafe(48)."
        )
    return raw


def _parse_expire_hours() -> int:
    raw = os.getenv("ACCESS_TOKEN_EXPIRE_HOURS", "24").strip()
    try:
        hours = int(raw)
        return max(1, min(hours, 168))  # entre 1 hora e 7 dias
    except ValueError:
        return 24


class Settings:
    PROJECT_NAME: str = "EasyGym API"
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development").strip().lower()

    DATABASE_URL: str = _build_database_url()

    # JWT
    SECRET_KEY: str = _resolve_secret_key(ENVIRONMENT)
    ALGORITHM: str = "HS256"
    JWT_ISSUER: str = os.getenv("JWT_ISSUER", "easygym-api")
    JWT_AUDIENCE: str = os.getenv("JWT_AUDIENCE", "easygym-client")
    ACCESS_TOKEN_EXPIRE: timedelta = timedelta(hours=_parse_expire_hours())

    # Rate limit
    RATE_LIMIT_ENABLED: bool = os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() not in (
        "0",
        "false",
        "no",
    )

    # CORS - adicione aqui a URL do seu frontend em produção (ex: GitHub Pages)
    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,https://whandger.github.io",
        ).split(",")
        if origin.strip() and origin.strip() != "*"
    ]


settings = Settings()
