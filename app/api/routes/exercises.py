import json
from pathlib import Path
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/exercicios", tags=["exercicios"])

_DATA_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "exercicios.json"

# Carrega o catálogo uma única vez em memória na subida da aplicação.
with open(_DATA_PATH, "r", encoding="utf-8") as f:
    _CATALOGO: list[dict] = json.load(f)

_POR_ID = {item["exerciseId"]: item for item in _CATALOGO}


@router.get("")
def list_exercicios(
    search: str | None = Query(None, description="Busca por nome do exercício"),
    musculo: str | None = Query(None, description="Filtra por grupo muscular"),
):
    resultado = _CATALOGO

    if search:
        termo = search.lower()
        resultado = [ex for ex in resultado if termo in ex.get("nome", "").lower()]

    if musculo:
        alvo = musculo.lower()
        resultado = [
            ex for ex in resultado
            if any(alvo in m.lower() for m in ex.get("musculoAlvo", []))
        ]

    return resultado


@router.get("/{exercise_id}")
def get_exercicio(exercise_id: str):
    exercicio = _POR_ID.get(exercise_id)
    if not exercicio:
        raise HTTPException(status_code=404, detail="Exercício não encontrado no catálogo")
    return exercicio
