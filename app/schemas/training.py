from pydantic import BaseModel, ConfigDict


class ExerciseFormData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    nomeExercicio: str
    serie: str
    repeticoes: str
    peso: str | None = None
    jsonId: str | None = None


class TrainingCreate(BaseModel):
    nome: str
    exercicios: list[ExerciseFormData]


class TrainingUpdate(BaseModel):
    nome: str
    exercicios: list[ExerciseFormData]


class Training(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    exercicios: list[ExerciseFormData]

    @classmethod
    def from_orm_training(cls, training):
        return cls(
            id=training.id,
            nome=training.nome,
            exercicios=[
                ExerciseFormData(
                    id=ex.id,
                    nomeExercicio=ex.nome_exercicio,
                    serie=ex.serie,
                    repeticoes=ex.repeticoes,
                    peso=ex.peso,
                    jsonId=ex.json_id,
                )
                for ex in training.exercicios
            ],
        )


class SaveTrainingRecord(BaseModel):
    nome: str
    data: str
    hora: str
    duracao: str
    exercicios: list[ExerciseFormData]


class TrainingRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    data: str
    hora: str
    duracao: str
    exercicios: list[ExerciseFormData]

    @classmethod
    def from_orm_record(cls, record):
        return cls(
            id=record.id,
            nome=record.nome,
            data=record.data,
            hora=record.hora,
            duracao=record.duracao,
            exercicios=[
                ExerciseFormData(
                    id=ex.id,
                    nomeExercicio=ex.nome_exercicio,
                    serie=ex.serie,
                    repeticoes=ex.repeticoes,
                    peso=ex.peso,
                    jsonId=ex.json_id,
                )
                for ex in record.exercicios
            ],
        )
