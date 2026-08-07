from pydantic import BaseModel
from typing import Optional

class DicasRequest(BaseModel):
    treino_ids: list[int]
    objetivo: Optional[str] = None  # "hipertrofia", "forca", "potencia", "resistencia"