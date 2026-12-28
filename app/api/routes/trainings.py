from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db import models
from app.schemas.training import TrainingCreate, TrainingUpdate, Training, ExerciseFormData
from app.api.deps import get_current_user

router = APIRouter(prefix="/trainings", tags=["trainings"])


def _get_owned_training(db: Session, training_id: int, user: models.User) -> models.Training:
    training = db.query(models.Training).filter(
        models.Training.id == training_id, models.Training.owner_id == user.id
    ).first()
    if not training:
        raise HTTPException(status_code=404, detail="Treino não encontrado")
    return training


@router.get("", response_model=list[Training])
def list_trainings(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    trainings = db.query(models.Training).filter(models.Training.owner_id == current_user.id).all()
    return [Training.from_orm_training(t) for t in trainings]


@router.post("", response_model=Training, status_code=201)
def create_training(
    data: TrainingCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    exists = db.query(models.Training).filter(
        models.Training.owner_id == current_user.id,
        func.lower(models.Training.nome) == data.nome.lower(),
    ).first()
    if exists:
        raise HTTPException(status_code=400, detail="Já existe um treino com esse nome")

    training = models.Training(nome=data.nome, owner_id=current_user.id)
    training.exercicios = [
        models.Exercise(
            nome_exercicio=ex.nomeExercicio,
            serie=ex.serie,
            repeticoes=ex.repeticoes,
            peso=ex.peso,
            json_id=ex.jsonId,
        )
        for ex in data.exercicios
    ]
    db.add(training)
    db.commit()
    db.refresh(training)
    return Training.from_orm_training(training)


@router.put("/{training_id}", response_model=Training)
def update_training(
    training_id: int,
    data: TrainingUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    training = _get_owned_training(db, training_id, current_user)

    duplicate = db.query(models.Training).filter(
        models.Training.owner_id == current_user.id,
        models.Training.id != training_id,
        func.lower(models.Training.nome) == data.nome.lower(),
    ).first()
    if duplicate:
        raise HTTPException(status_code=400, detail="Já existe um treino com esse nome")

    training.nome = data.nome

    # substitui a lista de exercícios
    training.exercicios = [
        models.Exercise(
            nome_exercicio=ex.nomeExercicio,
            serie=ex.serie,
            repeticoes=ex.repeticoes,
            peso=ex.peso,
            json_id=ex.jsonId,
        )
        for ex in data.exercicios
    ]
    db.commit()
    db.refresh(training)
    return Training.from_orm_training(training)


@router.delete("/{training_id}", status_code=204)
def delete_training(
    training_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    training = _get_owned_training(db, training_id, current_user)
    db.delete(training)
    db.commit()
    return None


@router.put("/{training_id}/exercises/{exercise_id}", response_model=Training)
def update_exercise(
    training_id: int,
    exercise_id: int,
    data: ExerciseFormData,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    training = _get_owned_training(db, training_id, current_user)
    exercise = next((e for e in training.exercicios if e.id == exercise_id), None)
    if not exercise:
        raise HTTPException(status_code=404, detail="Exercício não encontrado")

    exercise.nome_exercicio = data.nomeExercicio
    exercise.serie = data.serie
    exercise.repeticoes = data.repeticoes
    exercise.peso = data.peso
    exercise.json_id = data.jsonId

    db.commit()
    db.refresh(training)
    return Training.from_orm_training(training)
