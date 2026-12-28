from pydantic import BaseModel, ConfigDict, Field, field_validator


class ExerciseFormData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    nomeExercicio: str = Field(..., min_length=1, max_length=160)
    serie: str = Field(..., max_length=20)
    repeticoes: str = Field(..., max_length=20)
    peso: str | None = Field(default=None, max_length=20)
    jsonId: str | None = Field(default=None, max_length=64)

    @field_validator("nomeExercicio")
    @classmethod
    def strip_nome_exercicio(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("O nome do exercício não pode estar vazio.")
        return cleaned

    @field_validator("serie", "repeticoes")
    @classmethod
    def strip_required_str(cls, v: str) -> str:
        return v.strip()

    @field_validator("peso", "jsonId")
    @classmethod
    def strip_optional_str(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return v.strip()


class TrainingCreate(BaseModel):
    nome: str = Field(..., min_length=1, max_length=120)
    exercicios: list[ExerciseFormData] = Field(..., max_length=60)

    @field_validator("nome")
    @classmethod
    def strip_nome(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("O nome do treino não pode estar vazio.")
        return cleaned


class TrainingUpdate(BaseModel):
    nome: str = Field(..., min_length=1, max_length=120)
    exercicios: list[ExerciseFormData] = Field(..., max_length=60)

    @field_validator("nome")
    @classmethod
    def strip_nome(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("O nome do treino não pode estar vazio.")
        return cleaned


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
    nome: str = Field(..., min_length=1, max_length=120)
    data: str = Field(..., min_length=1, max_length=20)
    hora: str = Field(..., min_length=1, max_length=20)
    duracao: str = Field(..., min_length=1, max_length=30)
    exercicios: list[ExerciseFormData] = Field(..., max_length=60)

    @field_validator("nome", "data", "hora", "duracao")
    @classmethod
    def strip_fields(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Campo obrigatório não pode estar vazio.")
        return cleaned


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
