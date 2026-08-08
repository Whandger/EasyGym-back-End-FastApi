import os
import json
import time
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.api.deps import get_current_user
from app.db.models import User
from app.schemas.dicas import DicasRequest
from groq import Groq

from app.services.ai_data import (
    carregar_treinos,
    carregar_historico,
    calcular_carga_historica,
    serializar_treinos,
    processar_evolucao,
    extrair_grupos_e_alvos,
    filtrar_catalogo,
    formatar_catalogo_texto
)
from app.services.ai_prompt import extrair_regras_essenciais, construir_prompt
from app.utils.exercicios import construir_catalogo_map, validar_sugestoes

router = APIRouter(prefix="/ai", tags=["IA"])

EXERCICIOS_PATH = os.path.join(os.path.dirname(__file__), "../../data/exercicios.json")
GUIA_PATH = os.path.join(os.path.dirname(__file__), "../../data/guia_musculacao.json")

MODELS = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
]

# ========== FUNÇÕES DE NORMALIZAÇÃO ==========

def normalizar_sugestoes(sugestoes: list) -> list:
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
                "justificativa": "Sugestão do catálogo disponível."
            })
    return normais


def normalizar_evolucao(evolucao_list: list) -> list:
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
                "descricao": item.get("descricao", "")
            })
        else:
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
                "descricao": descricao
            })
    return normais

# ========== ENDPOINT ==========

@router.post("/dicas")
async def gerar_dicas(
    request: DicasRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    treino_ids = request.treino_ids

    if not treino_ids:
        raise HTTPException(status_code=400, detail="Nenhum treino selecionado.")

    # 1. Carregar dados
    treinos = carregar_treinos(db, current_user.id, treino_ids)
    nomes_treinos = [t.nome for t in treinos]
    historico = carregar_historico(db, current_user.id, nomes_treinos)

    # 2. Carregar catálogo e guia
    with open(EXERCICIOS_PATH, "r", encoding="utf-8") as f:
        catalogo = json.load(f)
    catalogo_map = construir_catalogo_map(catalogo)

    with open(GUIA_PATH, "r", encoding="utf-8") as f:
        guia = json.load(f)
    guia_texto = extrair_regras_essenciais(guia, objetivo=None)

    # 3. Processar dados
    carga_historica = calcular_carga_historica(historico)
    treinos_serializados = serializar_treinos(treinos, carga_historica, catalogo)
    evolucao_resumida = processar_evolucao(historico)

    grupos_envolvidos, alvos_do_treino = extrair_grupos_e_alvos(treinos_serializados)
    catalogo_filtrado = filtrar_catalogo(catalogo, grupos_envolvidos)
    catalogo_texto = formatar_catalogo_texto(catalogo_filtrado)

    # 4. Preparar introdução e objetivo
    if len(treinos_serializados) == 1:
        intro_treinos = f"O usuário tem o seguinte treino: **{treinos_serializados[0]['nome']}**"
    else:
        nomes = [t['nome'] for t in treinos_serializados]
        intro_treinos = f"O usuário selecionou **{len(treinos_serializados)} treinos diferentes**: {', '.join(nomes)}"

    # 5. Construir prompt
    prompt = construir_prompt(
        treinos_serializados,
        evolucao_resumida,
        catalogo_texto,
        guia_texto,
        "",
        intro_treinos
    )

    # 6. Chamar Groq
    GROQ_API_KEY = os.getenv("GROQ_API_KEY")
    if not GROQ_API_KEY:
        raise HTTPException(status_code=500, detail="Chave da Groq não configurada.")

    client = Groq(api_key=GROQ_API_KEY)
    dica_json = None
    ultimo_erro = None

    for model in MODELS:
        try:
            print(f"Tentando modelo: {model}")
            completion = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=3000,
                response_format={"type": "json_object"},
            )
            conteudo = completion.choices[0].message.content
            if conteudo and conteudo.strip():
                dica_json = json.loads(conteudo)
                
                if not dica_json.get("resumo"):
                    dica_json["resumo"] = treinos_serializados

                sugestoes = dica_json.get("sugestoes_exercicios", [])
                sugestoes = normalizar_sugestoes(sugestoes)
                if sugestoes:
                    sugestoes = validar_sugestoes(sugestoes, catalogo_map, alvos_do_treino)
                    dica_json["sugestoes_exercicios"] = sugestoes

                evolucao = dica_json.get("evolucao", [])
                evolucao = normalizar_evolucao(evolucao)
                dica_json["evolucao"] = evolucao

                if "recomendacoes" in dica_json:
                    del dica_json["recomendacoes"]

                print(f"Modelo {model} funcionou!")
                break
        except json.JSONDecodeError as e:
            ultimo_erro = e
            print(f"Modelo {model} retornou JSON inválido. Tentando próximo...")
            continue
        except Exception as e:
            ultimo_erro = e
            error_msg = str(e)
            if "429" in error_msg or "rate_limit" in error_msg.lower():
                print(f"Modelo {model} limite excedido. Tentando próximo...")
                time.sleep(2)
                continue
            else:
                print(f"Erro inesperado no modelo {model}: {error_msg}")
                raise e

    if not dica_json:
        raise HTTPException(
            status_code=500,
            detail=f"Não foi possível gerar dica. Último erro: {str(ultimo_erro)}"
        )

    return {"dica": dica_json}