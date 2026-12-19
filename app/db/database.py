from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker, declarative_base

from app.core.config import settings

is_sqlite = settings.DATABASE_URL.startswith("sqlite")
connect_args = {"check_same_thread": False} if is_sqlite else {}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    # pool_pre_ping evita erros de "conexão perdida" quando o Postgres
    # reinicia ou fica ocioso por muito tempo (comum em containers).
    pool_pre_ping=not is_sqlite,
)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def init_db(target_engine=None) -> None:
    """Cria tabelas ausentes e garante compatibilidade de schema com bancos existentes."""
    eng = target_engine or engine
    # Garante registro de todos os modelos na metadata antes de criar tabelas
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=eng)

    inspector = inspect(eng)
    if "users" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("users")}
        if "token_version" not in columns:
            with eng.begin() as conn:
                conn.execute(
                    text("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1")
                )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
