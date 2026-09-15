"""Rota de geração de dicas de treino via LLM (Groq).

Fluxo: carrega os treinos/histórico do usuário no banco, monta um prompt
com o catálogo de exercícios e o guia de musculação, envia para a Groq
(com fallback entre modelos) e devolve uma análise estruturada em JSON.
"""

import json
import logging
import os
import time
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from groq import Groq
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.database import get_db
from app.db.models import User
from app.schemas.dicas import DicasRequest
from app.services.ai_data import (
    alvos_sinergistas,
    calcular_carga_historica,
    carregar_historico,
    carregar_treinos,
    extrair_grupos_e_alvos,
    filtrar_catalogo,
    formatar_catalogo_texto,
    grupos_guia_do_treino,
    processar_evolucao,
    serializar_treinos,
)
from app.services.ai_prompt import construir_prompt, extrair_regras_essenciais
from app.utils.exercicios import construir_catalogo_map, validar_sugestoes

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["IA"])

# ========== CAMINHOS DOS ARQUIVOS ==========
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXERCICIOS_PATH = os.path.join(BASE_DIR, "data", "exercicios.json")
GUIA_PATH = os.path.join(BASE_DIR, "data", "guia_musculacao.json")

# ========== MODELOS GROQ OFICIAIS (PRODUÇÃO) ==========
# Baseado na documentação oficial: https://console.groq.com/docs/models
# Ordem = ordem de tentativa no fallback (mais capaz -> mais rápido/barato)
MODELS: list[str] = [
    "llama-3.3-70b-versatile",   # Meta Llama 3.3 70B
    "llama-3.1-8b-instant",      # Meta Llama 3.1 8B (mais rápido)
    "openai/gpt-oss-120b",       # OpenAI GPT-OSS 120B
    "openai/gpt-oss-20b",        # OpenAI GPT-OSS 20B (mais rápido que o 120B)
]

GROQ_TEMPERATURE = 0.1
GROQ_MAX_TOKENS = 3000
RATE_LIMIT_BACKOFF_SECONDS = 2
PRIORIDADES_VALIDAS = {"alta", "media", "baixa"}


# ========== ARQUIVOS ESTÁTICOS (CACHEADOS) ==========
# Catálogo e guia não mudam em runtime - ler do disco a cada request é
# desperdício de I/O. lru_cache mantém em memória após a primeira leitura.

@lru_cache(maxsize=1)
def _carregar_catalogo() -> list[dict]:
    if not os.path.exists(EXERCICIOS_PATH):
        raise FileNotFoundError(f"Arquivo não encontrado: {EXERCICIOS_PATH}")
    with open(EXERCICIOS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _carregar_guia() -> dict:
    if not os.path.exists(GUIA_PATH):
        raise FileNotFoundError(f"Arquivo não encontrado: {GUIA_PATH}")
    with open(GUIA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# ========== FUNÇÕES DE NORMALIZAÇÃO ==========

def normalizar_sugestoes(sugestoes: list) -> list[dict]:
    """Garante que cada sugestão seja um dict no formato esperado pelo front."""
    if not sugestoes:
        return []
    normais = []
    for item in sugestoes:
        if isinstance(item, dict):
            normais.append(item)
        elif isinstance(item, str):
            normais.append({
                "exercicio": item,
                "grupo_muscular": "não identificado",
                "justificativa": "Sugestão do catálogo disponível.",
            })
    return normais


def normalizar_evolucao(evolucao_list: list) -> list[dict]:
    """Converte evolução para o formato esperado pelo frontend."""
    if not evolucao_list:
        return []
    normais = []
    for item in evolucao_list:
        if "peso_inicial" in item and "peso_final" in item:
            normais.append({
                "exercicio": item.get("exercicio", ""),
                "peso_inicial": item.get("peso_inicial", 0.0),
                "peso_final": item.get("peso_final", 0.0),
                "variacao_percentual": item.get("variacao_percentual", 0.0),
                "historico_suficiente": item.get("historico_suficiente", False),
                "descricao": item.get("descricao", ""),
            })
            continue

        exercicio = item.get("exercicio", "")
        variacao_abs = item.get("variacao_abs_kg", 0.0)
        variacao_percentual = item.get("variacao_percentual", 0.0)
        tendencia = item.get("tendencia", "")

        peso_inicial = 0.0
        peso_final = 0.0
        historico_suficiente = False
        descricao = "Dados insuficientes para calcular evolução."

        if variacao_abs != 0 or variacao_percentual != 0:
            historico_suficiente = True
            peso_atual = item.get("peso_atual", 0.0) or 0.0
            peso_final = peso_atual
            peso_inicial = peso_final - variacao_abs if variacao_abs else 0.0
            descricao = f"Variação de {variacao_percentual:.1f}% ({tendencia})"

        normais.append({
            "exercicio": exercicio,
            "peso_inicial": peso_inicial,
            "peso_final": peso_final,
            "variacao_percentual": variacao_percentual,
            "historico_suficiente": historico_suficiente,
            "descricao": descricao,
        })
    return normais


def normalizar_recomendacoes(recomendacoes: list) -> list[dict]:
    """Garante que cada recomendação tenha o formato esperado, com uma
    prioridade válida (default 'media' quando ausente ou inválida)."""
    if not recomendacoes:
        return []
    normais = []
    for item in recomendacoes:
        if not isinstance(item, dict):
            continue
        prioridade = str(item.get("prioridade", "media")).strip().lower()
        if prioridade not in PRIORIDADES_VALIDAS:
            prioridade = "media"
        normais.append({
            "problema": item.get("problema", ""),
            "recomendacao": item.get("recomendacao", ""),
            "justificativa": item.get("justificativa", ""),
            "prioridade": prioridade,
        })
    return normais


# ========== CHAMADA À GROQ (COM FALLBACK ENTRE MODELOS) ==========

def _chamar_groq_com_fallback(prompt: str) -> dict[str, Any]:
    """Tenta gerar a dica percorrendo MODELS em ordem até um funcionar.

    Levanta RuntimeError se nenhum modelo retornar um JSON utilizável,
    e PermissionError se a API key não estiver configurada.
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise PermissionError("Chave da Groq não configurada (variável de ambiente GROQ_API_KEY).")

    client = Groq(api_key=api_key)
    ultimo_erro: Exception | None = None

    for model in MODELS:
        try:
            logger.info("Tentando modelo Groq: %s", model)
            completion = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=GROQ_TEMPERATURE,
                max_tokens=GROQ_MAX_TOKENS,
                response_format={"type": "json_object"},
            )
            conteudo = completion.choices[0].message.content
            if not conteudo or not conteudo.strip():
                logger.warning("Modelo %s retornou conteúdo vazio.", model)
                continue

            dica_json = json.loads(conteudo)
            logger.info("Modelo %s respondeu com sucesso.", model)
            return dica_json

        except json.JSONDecodeError as e:
            ultimo_erro = e
            logger.warning("Modelo %s retornou JSON inválido, tentando próximo.", model)
            continue
        except Exception as e:  # noqa: BLE001 - fallback deliberado entre modelos
            ultimo_erro = e
            error_msg = str(e)
            if "429" in error_msg or "rate_limit" in error_msg.lower():
                logger.warning("Modelo %s com limite de taxa excedido, aguardando e tentando próximo.", model)
                time.sleep(RATE_LIMIT_BACKOFF_SECONDS)
            else:
                logger.warning("Modelo %s falhou (%s: %s), tentando próximo.", model, type(e).__name__, error_msg)
            continue

    raise RuntimeError(f"Não foi possível gerar dica. Último erro: {ultimo_erro}")


# ========== ENDPOINT PRINCIPAL ==========
#
# Importante: esta função é `def` (síncrona), não `async def`. Todo o
# trabalho dentro dela é bloqueante - SQLAlchemy Session síncrona, leitura
# de arquivo, e o cliente `Groq` síncrono. Declarar como `async def` faria
# o FastAPI rodar essas chamadas direto no event loop, travando TODAS as
# outras requisições da aplicação enquanto a Groq responde (pode levar
# vários segundos). Como `def`, o FastAPI executa a função automaticamente
# num threadpool, sem bloquear o resto da API.

@router.post("/dicas")
def gerar_dicas(
    request: DicasRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gera uma análise (pontos fortes, evolução de carga, recomendações e
    sugestões) para os treinos informados, usando um LLM externo (Groq)."""

    if not request.treino_ids:
        raise HTTPException(status_code=400, detail="Nenhum treino selecionado.")

    try:
        logger.info(
            "Gerando dicas para usuário %s, treinos %s, objetivo=%s",
            current_user.id, request.treino_ids, request.objetivo,
        )

        # 1. Carregar dados do banco
        treinos = carregar_treinos(db, current_user.id, request.treino_ids)
        if not treinos:
            raise ValueError("Nenhum treino encontrado para os IDs fornecidos.")
        nomes_treinos = [t.nome for t in treinos]

        historico = carregar_historico(db, current_user.id, nomes_treinos)
        logger.debug("Histórico carregado: %d registros", len(historico))

        # 2. Carregar catálogo e guia (cacheados em memória)
        catalogo = _carregar_catalogo()
        catalogo_map = construir_catalogo_map(catalogo)
        guia = _carregar_guia()
        guia_texto = extrair_regras_essenciais(guia, objetivo=request.objetivo)

        # 3. Processar dados
        carga_historica = calcular_carga_historica(historico)
        treinos_serializados = serializar_treinos(treinos, carga_historica, catalogo)
        evolucao_resumida = processar_evolucao(historico)

        grupos_envolvidos, alvos_do_treino = extrair_grupos_e_alvos(treinos_serializados)

        # Amplia a busca de sugestões para músculos sinérgicos ao treino
        # (ex.: treino de bíceps também considera exercícios de costas),
        # conforme definido em guia_musculacao.json:grupos_musculares.
        grupos_guia = grupos_guia_do_treino(alvos_do_treino)
        alvos_extra = alvos_sinergistas(grupos_guia, guia.get("grupos_musculares", {}))
        alvos_permitidos = alvos_do_treino | alvos_extra

        catalogo_filtrado = filtrar_catalogo(catalogo, grupos_envolvidos, alvos_extra=alvos_extra)
        catalogo_texto = formatar_catalogo_texto(catalogo_filtrado)

        # 4. Preparar introdução
        if len(treinos_serializados) == 1:
            intro_treinos = f"O usuário tem o seguinte treino: **{treinos_serializados[0]['nome']}**"
        else:
            nomes = [t["nome"] for t in treinos_serializados]
            intro_treinos = f"O usuário selecionou **{len(treinos_serializados)} treinos diferentes**: {', '.join(nomes)}"

        # 5. Construir prompt
        prompt = construir_prompt(
            treinos_serializados,
            evolucao_resumida,
            catalogo_texto,
            guia_texto,
            "",
            intro_treinos,
        )
        logger.debug("Prompt construído (%d caracteres)", len(prompt))

        # 6. Chamar Groq com fallback entre modelos
        dica_json = _chamar_groq_com_fallback(prompt)

        if not dica_json.get("resumo"):
            dica_json["resumo"] = treinos_serializados

        sugestoes = normalizar_sugestoes(dica_json.get("sugestoes_exercicios", []))
        if sugestoes:
            # alvos_permitidos inclui o grupo do treino + sinergistas, para
            # não rejeitar sugestões de músculos sinérgicos válidas.
            sugestoes = validar_sugestoes(sugestoes, catalogo_map, alvos_permitidos)
        dica_json["sugestoes_exercicios"] = sugestoes

        dica_json["evolucao"] = normalizar_evolucao(dica_json.get("evolucao", []))
        dica_json["recomendacoes"] = normalizar_recomendacoes(dica_json.get("recomendacoes", []))

        logger.info("Dica gerada com sucesso para usuário %s", current_user.id)
        return {"dica": dica_json}

    except FileNotFoundError as e:
        logger.error("Arquivo não encontrado: %s", e)
        raise HTTPException(status_code=500, detail=f"Arquivo não encontrado: {e}")
    except PermissionError as e:
        # Chave da Groq ausente é um erro de configuração do servidor, não do cliente.
        logger.error("Configuração da IA ausente: %s", e)
        raise HTTPException(status_code=500, detail=str(e))
    except ValueError as e:
        logger.warning("Requisição inválida: %s", e)
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        # Todos os modelos falharam (rate limit, indisponibilidade, etc.) -
        # é um problema temporário do provedor externo, não do nosso servidor.
        logger.error("Falha ao gerar dica via Groq: %s", e)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))
    except Exception as e:
        logger.exception("Erro inesperado ao gerar dicas")
        raise HTTPException(status_code=500, detail=f"Erro interno: {type(e).__name__} - {e}")