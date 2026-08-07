import os
import json
from collections import defaultdict, OrderedDict
from sqlalchemy.orm import Session
from app.db.models import Training, TrainingRecord
from app.utils.exercicios import extrair_grupo_muscular, normalizar

EXERCICIOS_PATH = os.path.join(os.path.dirname(__file__), "../../data/exercicios.json")
CATALOGO_POR_GRUPO_MAX = 8

def carregar_treinos(db: Session, owner_id: int, treino_ids: list):
    treinos = db.query(Training).filter(
        Training.id.in_(treino_ids),
        Training.owner_id == owner_id
    ).all()
    if not treinos:
        raise Exception("Treinos não encontrados.")
    return treinos

def carregar_historico(db: Session, owner_id: int, nomes_treinos: list):
    registros = db.query(TrainingRecord).filter(
        TrainingRecord.owner_id == owner_id,
        TrainingRecord.nome.in_(nomes_treinos)
    ).order_by(TrainingRecord.data.asc()).limit(10).all()
    return registros

def calcular_carga_historica(registros: list) -> dict:
    carga = {}
    for r in registros:
        for ex in r.exercicios:
            nome = ex.nome_exercicio
            peso = float(ex.peso) if ex.peso else 0.0
            if nome not in carga:
                carga[nome] = {"max": peso, "min": peso}
            else:
                if peso > carga[nome]["max"]:
                    carga[nome]["max"] = peso
                if peso < carga[nome]["min"]:
                    carga[nome]["min"] = peso
    return carga

def serializar_treinos(treinos, carga_historica, catalogo):
    treinos_serializados = []
    for t in treinos:
        exercicios_list = []
        for ex in t.exercicios:
            serie = int(ex.serie) if ex.serie else 0
            rep = int(ex.repeticoes) if ex.repeticoes else 0
            peso = float(ex.peso) if ex.peso else 0.0
            grupo_info = extrair_grupo_muscular(ex.nome_exercicio, catalogo)
            hist = carga_historica.get(ex.nome_exercicio, {"max": 0, "min": 0})

            exercicios_list.append({
                "nome": ex.nome_exercicio,
                "series": serie,
                "repeticoes": rep,
                "peso_atual": peso,
                "maior_carga_historica": hist["max"],
                "menor_carga_historica": hist["min"],
                "grupo_muscular": grupo_info.get("grupo_principal"),
                "musculos_alvo": grupo_info.get("musculos_alvo"),
            })
        treinos_serializados.append({
            "id": t.id,
            "nome": t.nome,
            "exercicios": exercicios_list
        })
    return treinos_serializados

def processar_evolucao(registros: list) -> dict:
    evolucao = defaultdict(lambda: {
        "primeira_sessao": None,
        "ultima_sessao": None,
        "peso_inicial": None,
        "peso_final": None,
        "sessoes": 0,
        "pesos": [],
        "todas_cargas": []
    })
    for r in registros:
        for ex in r.exercicios:
            nome = ex.nome_exercicio
            if not nome:
                continue
            peso = float(ex.peso) if ex.peso else 0.0
            data = r.data

            entry = evolucao[nome]
            if entry["primeira_sessao"] is None:
                entry["primeira_sessao"] = data
            entry["ultima_sessao"] = data
            if entry["peso_inicial"] is None and peso > 0:
                entry["peso_inicial"] = peso
            if peso > 0:
                entry["peso_final"] = peso
                entry["pesos"].append(peso)
                entry["todas_cargas"].append((data, peso))
            entry["sessoes"] += 1

    resumo = {}
    for nome, dados in evolucao.items():
        if dados["peso_inicial"] is not None and dados["peso_final"] is not None:
            variacao_abs = dados["peso_final"] - dados["peso_inicial"]
            variacao_pct = (variacao_abs / dados["peso_inicial"]) * 100 if dados["peso_inicial"] != 0 else 0
        else:
            variacao_abs = 0
            variacao_pct = 0

        valores = dados["todas_cargas"]
        tendencia = "estável"
        if len(valores) >= 3:
            pesos = [v[1] for v in valores]
            if all(pesos[i] <= pesos[i + 1] for i in range(len(pesos) - 1)):
                tendencia = "crescente"
            elif all(pesos[i] >= pesos[i + 1] for i in range(len(pesos) - 1)):
                tendencia = "decrescente"
            else:
                tendencia = "oscilante"

        resumo[nome] = {
            "primeira_sessao": dados["primeira_sessao"],
            "ultima_sessao": dados["ultima_sessao"],
            "peso_inicial": dados["peso_inicial"],
            "peso_final": dados["peso_final"],
            "variacao_abs_kg": round(variacao_abs, 1),
            "variacao_percentual": round(variacao_pct, 1),
            "sessoes": dados["sessoes"],
            "tendencia": tendencia,
            "numero_registros": len(dados["todas_cargas"])
        }
    return resumo

def extrair_grupos_e_alvos(treinos_serializados):
    grupos_envolvidos = list(OrderedDict.fromkeys(
        ex["grupo_muscular"].lower()
        for t in treinos_serializados
        for ex in t["exercicios"]
        if ex.get("grupo_muscular") and ex["grupo_muscular"] != "não identificado"
    ))
    alvos = set()
    for t in treinos_serializados:
        for ex in t["exercicios"]:
            for musc in ex.get("musculos_alvo", []):
                norm = normalizar(musc)
                if norm:
                    alvos.add(norm)
    return grupos_envolvidos, alvos

def filtrar_catalogo(catalogo, grupos_envolvidos):
    if not grupos_envolvidos:
        return []

    catalogo_filtrado = []
    for grupo_filtro in grupos_envolvidos:
        candidatos = []
        for ex in catalogo:
            partes = [p.lower() for p in ex.get("partesDoCorpo", [])]
            alvos = [a.lower() for a in ex.get("musculoAlvo", [])]
            if any(grupo_filtro in p for p in partes) or any(grupo_filtro in a for a in alvos):
                candidatos.append(ex)
        candidatos.sort(key=lambda e: len(e.get("musculoAlvo", [])), reverse=True)
        catalogo_filtrado.extend(candidatos[:CATALOGO_POR_GRUPO_MAX])

    vistos = set()
    unicos = []
    for ex in catalogo_filtrado:
        nome = ex.get("nome")
        if nome not in vistos:
            vistos.add(nome)
            unicos.append(ex)
    return unicos

def formatar_catalogo_texto(exercicios):
    return [f"EXATO: {ex['nome']} ({ex.get('partesDoCorpo', [None])[0] or ex.get('musculoAlvo', [None])[0] or 'sem grupo'})" for ex in exercicios]