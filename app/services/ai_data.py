from collections import defaultdict, OrderedDict
from datetime import datetime
import re

from sqlalchemy.orm import Session

from app.db.models import Training, TrainingRecord
from app.utils.exercicios import extrair_grupo_muscular, normalizar

CATALOGO_POR_GRUPO_MAX = 8
MAX_HISTORICO_SESSOES = 30

_FIRST_INT_RE = re.compile(r"\d+")

# ==========================================================================
# MAPEAMENTO DE SINERGISTAS (catálogo <-> guia_musculacao.json)
# ==========================================================================
# app/data/exercicios.json e app/data/guia_musculacao.json usam vocabulários
# de músculo diferentes (ex.: catálogo usa "bíceps", "peitorais", "deltoides";
# o guia usa as chaves "biceps", "peitoral", "ombros" em `grupos_musculares`).
# As tabelas abaixo foram cruzadas manualmente entre os dois arquivos e
# servem só para permitir que, ao sugerir exercícios, o catálogo também
# considere músculos sinérgicos ao treino (ex.: treino de bíceps -> também
# considera exercícios de costas, porque o guia lista "Costas" como
# sinergista de "biceps"). Sem isso, treinos de um único grupo muscular
# pequeno (bíceps, panturrilha, etc.) frequentemente não tinham nenhum
# exercício "novo" para sugerir.

# musculoAlvo normalizado (catálogo) -> chave de grupos_musculares (guia)
_ALVO_CATALOGO_PARA_GRUPO_GUIA = {
    "biceps": "biceps",
    "triceps": "triceps",
    "peitorais": "peitoral",
    "deltoides": "ombros",
    "gluteos": "gluteos",
    "quadriceps": "quadriceps",
    "isquiotibiais": "posteriores",
    "panturrilhas": "panturrilhas",
    "latissimo do dorso": "costas",
    "parte superior das costas": "costas",
    "trapezio": "costas",
    "coluna vertebral": "costas",
    "abdomen": "core",
    "abdutores": "core",
    "adutores": "core",
    # "antebraços" e "sistema cardiovascular" não têm grupo correspondente
    # no guia e são ignorados de propósito.
}

# Termo de sinergista, como aparece (normalizado) em
# guia_musculacao.json:grupos_musculares.<grupo>.sinergistas
# -> conjunto de termos de "musculoAlvo" do catálogo que o representam.
# "lombar" não tem correspondente no catálogo atual e é ignorado de propósito.
_SINERGISTA_PARA_ALVOS_CATALOGO = {
    "biceps": {"biceps"},
    "triceps": {"triceps"},
    "peitoral": {"peitorais"},
    "ombros": {"deltoides"},
    "deltoide anterior": {"deltoides"},
    "deltoide posterior": {"deltoides"},
    "trapezio": {"trapezio"},
    "gluteos": {"gluteos"},
    "quadriceps": {"quadriceps"},
    "posteriores": {"isquiotibiais"},
    "costas": {"latissimo do dorso", "parte superior das costas", "coluna vertebral", "trapezio"},
    "lombar": set(),
}


def _parse_float(value: str | float | int | None) -> float:
    """Converte string numérica (aceitando vírgula decimal BR) com fallback seguro para 0.0."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = str(value).strip().replace(",", ".")
    if not cleaned:
        return 0.0
    try:
        parsed = float(cleaned)
        return parsed if parsed >= 0 else 0.0
    except ValueError:
        return 0.0


def _parse_int(value: str | int | None) -> int:
    """Converte string de séries/repetições (ex.: '4', '8-12') com fallback seguro para 0."""
    if value is None:
        return 0
    if isinstance(value, int):
        return max(0, value)
    cleaned = str(value).strip()
    if not cleaned:
        return 0
    try:
        return max(0, int(cleaned))
    except ValueError:
        match = _FIRST_INT_RE.search(cleaned)
        return int(match.group(0)) if match else 0


def _parse_record_datetime(data_str: str, hora_str: str | None = None) -> datetime:
    """Interpreta datas no formato DD/MM/YYYY (ou YYYY-MM-DD) + HH:MM para ordenação cronológica real."""
    hora = (hora_str or "00:00").strip()
    for fmt in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M", "%d/%m/%Y", "%Y-%m-%d"):
        candidate = f"{data_str.strip()} {hora}" if "%H" in fmt else data_str.strip()
        try:
            return datetime.strptime(candidate, fmt)
        except ValueError:
            continue
    return datetime.min


def grupos_guia_do_treino(alvos_do_treino: set) -> set:
    """Mapeia os músculos-alvo do treino (vocabulário do catálogo) para as
    chaves de grupos musculares usadas em guia_musculacao.json."""
    return {
        _ALVO_CATALOGO_PARA_GRUPO_GUIA[alvo]
        for alvo in alvos_do_treino
        if alvo in _ALVO_CATALOGO_PARA_GRUPO_GUIA
    }


def alvos_sinergistas(grupos_guia: set, guia_grupos_musculares: dict) -> set:
    """Consulta os sinergistas de cada grupo (definidos no guia) e devolve
    o conjunto de termos de 'musculoAlvo' do catálogo que os representam,
    para ampliar a busca de sugestões além do grupo já treinado."""
    extra = set()
    for grupo in grupos_guia:
        sinergistas = guia_grupos_musculares.get(grupo, {}).get("sinergistas", [])
        for sinergista in sinergistas:
            termo = normalizar(sinergista)
            extra |= _SINERGISTA_PARA_ALVOS_CATALOGO.get(termo, set())
    return extra


# ==========================================================================
# CARREGAMENTO E PROCESSAMENTO DE DADOS DO USUÁRIO
# ==========================================================================

class TreinosNaoEncontradosError(Exception):
    """Levantada quando nenhum dos treino_ids informados pertence ao usuário."""


def carregar_treinos(db: Session, owner_id: int, treino_ids: list[int]):
    treinos = (
        db.query(Training)
        .filter(Training.id.in_(treino_ids), Training.owner_id == owner_id)
        .all()
    )
    if not treinos:
        raise TreinosNaoEncontradosError("Nenhum treino encontrado para os IDs fornecidos.")
    return treinos


def carregar_historico(db: Session, owner_id: int, nomes_treinos: list[str]):
    registros = (
        db.query(TrainingRecord)
        .filter(
            TrainingRecord.owner_id == owner_id,
            TrainingRecord.nome.in_(nomes_treinos),
        )
        .all()
    )
    # Ordena cronologicamente de forma real (DD/MM/YYYY não ordena corretamente como texto no SQL)
    # e mantém as sessões mais recentes em ordem ascendente (mais antiga -> mais recente).
    registros.sort(key=lambda r: (_parse_record_datetime(r.data, r.hora), r.id))
    return registros[-MAX_HISTORICO_SESSOES:]


def calcular_carga_historica(registros: list) -> dict:
    carga: dict[str, dict[str, float]] = {}
    for r in registros:
        for ex in r.exercicios:
            nome = ex.nome_exercicio
            peso = _parse_float(ex.peso)
            if peso <= 0:
                continue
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
            serie = _parse_int(ex.serie)
            rep = _parse_int(ex.repeticoes)
            peso = _parse_float(ex.peso)
            grupo_info = extrair_grupo_muscular(ex.nome_exercicio, catalogo)
            hist = carga_historica.get(ex.nome_exercicio, {"max": 0.0, "min": 0.0})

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
            "exercicios": exercicios_list,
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
        "todas_cargas": [],
    })
    for r in registros:
        for ex in r.exercicios:
            nome = ex.nome_exercicio
            if not nome:
                continue
            peso = _parse_float(ex.peso)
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
            variacao_pct = (
                (variacao_abs / dados["peso_inicial"]) * 100
                if dados["peso_inicial"] != 0
                else 0.0
            )
        else:
            variacao_abs = 0.0
            variacao_pct = 0.0

        valores = dados["todas_cargas"]
        tendencia = "estável"
        if len(valores) >= 3:
            pesos = [v[1] for v in valores]
            if all(pesos[i] <= pesos[i + 1] for i in range(len(pesos) - 1)) and pesos[0] < pesos[-1]:
                tendencia = "crescente"
            elif all(pesos[i] >= pesos[i + 1] for i in range(len(pesos) - 1)) and pesos[0] > pesos[-1]:
                tendencia = "decrescente"
            elif pesos[0] == pesos[-1] and len(set(pesos)) == 1:
                tendencia = "estável"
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
            "numero_registros": len(dados["todas_cargas"]),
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


def filtrar_catalogo(catalogo, grupos_envolvidos, alvos_extra: set | None = None):
    """Filtra o catálogo pelos grupos musculares já treinados.

    `alvos_extra` (opcional) é um conjunto adicional de termos de
    "musculoAlvo" (ex.: músculos sinérgicos, vindos de `alvos_sinergistas`)
    que também entram na busca, mesmo fora de `grupos_envolvidos` - isso
    evita que treinos de um único grupo muscular pequeno fiquem sem
    nenhuma sugestão nova.
    """
    grupos_busca = list(OrderedDict.fromkeys(list(grupos_envolvidos) + list(alvos_extra or [])))
    if not grupos_busca:
        return []

    catalogo_filtrado = []
    for grupo_filtro in grupos_busca:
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
    return [
        f"EXATO: {ex['nome']} ({ex.get('partesDoCorpo', [None])[0] or ex.get('musculoAlvo', [None])[0] or 'sem grupo'})"
        for ex in exercicios
    ]