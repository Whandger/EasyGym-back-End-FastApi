from sqlalchemy import Column, Integer, String, ForeignKey, Text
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

    trainings = relationship("Training", back_populates="owner", cascade="all, delete-orphan")
    history = relationship("TrainingRecord", back_populates="owner", cascade="all, delete-orphan")


class Training(Base):
    __tablename__ = "trainings"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)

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
    training_id = Column(Integer, ForeignKey("trainings.id"), nullable=False)

    training = relationship("Training", back_populates="exercicios")


class TrainingRecord(Base):
    """Registro de treino realizado (histórico)."""
    __tablename__ = "training_records"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    data = Column(String, nullable=False)   # data no formato usado pelo frontend
    hora = Column(String, nullable=False)
    duracao = Column(String, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)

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
    record_id = Column(Integer, ForeignKey("training_records.id"), nullable=False)

    record = relationship("TrainingRecord", back_populates="exercicios")
