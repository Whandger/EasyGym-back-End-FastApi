from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db import models
from app.schemas.training import SaveTrainingRecord, TrainingUpdate, TrainingRecord
from app.api.deps import get_current_user

router = APIRouter(prefix="/history", tags=["history"])


def _get_owned_record(db: Session, record_id: int, user: models.User) -> models.TrainingRecord:
    record = db.query(models.TrainingRecord).filter(
        models.TrainingRecord.id == record_id, models.TrainingRecord.owner_id == user.id
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="Registro de histórico não encontrado")
    return record


@router.get("", response_model=list[TrainingRecord])
def list_history(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    records = db.query(models.TrainingRecord).filter(
        models.TrainingRecord.owner_id == current_user.id
    ).all()
    return [TrainingRecord.from_orm_record(r) for r in records]


@router.post("", response_model=TrainingRecord, status_code=201)
def save_training_record(
    data: SaveTrainingRecord,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    record = models.TrainingRecord(
        nome=data.nome,
        data=data.data,
        hora=data.hora,
        duracao=data.duracao,
        owner_id=current_user.id,
    )
    record.exercicios = [
        models.TrainingRecordExercise(
            nome_exercicio=ex.nomeExercicio,
            serie=ex.serie,
            repeticoes=ex.repeticoes,
            peso=ex.peso or "",
            json_id=ex.jsonId,
        )
        for ex in data.exercicios
    ]
    db.add(record)
    db.commit()
    db.refresh(record)
    return TrainingRecord.from_orm_record(record)


@router.put("/{record_id}", response_model=TrainingRecord)
def update_training_record(
    record_id: int,
    data: TrainingUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    record = _get_owned_record(db, record_id, current_user)
    record.nome = data.nome
    record.exercicios = [
        models.TrainingRecordExercise(
            nome_exercicio=ex.nomeExercicio,
            serie=ex.serie,
            repeticoes=ex.repeticoes,
            peso=ex.peso or "",
            json_id=ex.jsonId,
        )
        for ex in data.exercicios
    ]
    db.commit()
    db.refresh(record)
    return TrainingRecord.from_orm_record(record)


@router.delete("/{record_id}", status_code=204)
def delete_training_record(
    record_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    record = _get_owned_record(db, record_id, current_user)
    db.delete(record)
    db.commit()
    return None
