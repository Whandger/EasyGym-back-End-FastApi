from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

ObjetivoValido = Literal[
    "hipertrofia",
    "forca",
    "forca_maxima",
    "potencia",
    "resistencia",
    "resistencia_muscular",
]


class DicasRequest(BaseModel):
    treino_ids: list[int] = Field(..., min_length=1, max_length=20)
    objetivo: Optional[ObjetivoValido] = None

    @field_validator("treino_ids")
    @classmethod
    def dedupe_positive_ids(cls, v: list[int]) -> list[int]:
        if any(tid <= 0 for tid in v):
            raise ValueError("Os IDs de treino devem ser números inteiros positivos.")
        return list(dict.fromkeys(v))