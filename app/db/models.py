from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, ForeignKey, Text, DateTime
from sqlalchemy.orm import relationship

from app.db.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    photo_url = Column(Text, nullable=True)
    theme = Column(String, default="light")
    token_version = Column(Integer, nullable=False, default=1)

    trainings = relationship("Training", back_populates="owner", cascade="all, delete-orphan")
    history = relationship("TrainingRecord", back_populates="owner", cascade="all, delete-orphan")


class RevokedToken(Base):
    """Blocklist de JWTs revogados via claim jti (logout e exclusão de conta)."""
    __tablename__ = "revoked_tokens"

    id = Column(Integer, primary_key=True, index=True)
    jti = Column(String(64), unique=True, index=True, nullable=False)
    user_id = Column(Integer, index=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), index=True, nullable=False)
    revoked_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class Training(Base):
    __tablename__ = "trainings"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)

    owner = relationship("User", back_populates="trainings")
    exercicios = relationship("Exercise", back_populates="training", cascade="all, delete-orphan")


class Exercise(Base):
    """Exercício dentro de um treino (ExerciseFormData no frontend)."""
    __tablename__ = "exercises"

    id = Column(Integer, primary_key=True, index=True)
    nome_exercicio = Column(String, nullable=False)
    serie = Column(String, nullable=False)
    repeticoes = Column(String, nullable=False)
    peso = Column(String, nullable=True)
    json_id = Column(String, nullable=True)  # referência ao exerciseId do catálogo
    training_id = Column(Integer, ForeignKey("trainings.id", ondelete="CASCADE"), index=True, nullable=False)

    training = relationship("Training", back_populates="exercicios")


class TrainingRecord(Base):
    """Registro de treino realizado (histórico)."""
    __tablename__ = "training_records"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    data = Column(String, nullable=False)   # data no formato usado pelo frontend
    hora = Column(String, nullable=False)
    duracao = Column(String, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)

    owner = relationship("User", back_populates="history")
    exercicios = relationship("TrainingRecordExercise", back_populates="record", cascade="all, delete-orphan")


class TrainingRecordExercise(Base):
    """Exercício dentro de um registro do histórico."""
    __tablename__ = "training_record_exercises"

    id = Column(Integer, primary_key=True, index=True)
    nome_exercicio = Column(String, nullable=False)
    serie = Column(String, nullable=False)
    repeticoes = Column(String, nullable=False)
    peso = Column(String, nullable=True)
    json_id = Column(String, nullable=True)
    record_id = Column(Integer, ForeignKey("training_records.id", ondelete="CASCADE"), index=True, nullable=False)

    record = relationship("TrainingRecord", back_populates="exercicios")
