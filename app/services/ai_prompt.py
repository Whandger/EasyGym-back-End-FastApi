import json

def extrair_regras_essenciais(guia: dict, objetivo: str = None) -> str:
    linhas = []
    hier = guia.get("principios_gerais", {}).get("hierarquia_importancia", [])
    if hier:
        linhas.append("Hierarquia de importância: " + " > ".join(hier))

    nunca = guia.get("regras_de_inferencia", {}).get("nunca_assumir", [])
    if nunca:
        linhas.append("NUNCA ASSUMIR:")
        for item in nunca:
            linhas.append(f"- {item}")

    qfd = guia.get("regras_de_inferencia", {}).get("quando_faltarem_dados", {}).get("acoes", [])
    if qfd:
        linhas.append("QUANDO FALTAREM DADOS:")
        for acao in qfd:
            linhas.append(f"- {acao}")

    ling = guia.get("regras_de_inferencia", {}).get("linguagem_recomendada", {})
    if ling.get("utilizar"):
        linhas.append("UTILIZAR linguagem: " + ", ".join(ling["utilizar"]))
    if ling.get("evitar"):
        linhas.append("EVITAR linguagem: " + ", ".join(ling["evitar"]))

    rec_dev = guia.get("regras_de_inferencia", {}).get("recomendacoes", {}).get("devem_ser", [])
    rec_ndev = guia.get("regras_de_inferencia", {}).get("recomendacoes", {}).get("nao_devem", [])
    if rec_dev:
        linhas.append("RECOMENDAÇÕES DEVEM: " + "; ".join(rec_dev))
    if rec_ndev:
        linhas.append("RECOMENDAÇÕES NÃO DEVEM: " + "; ".join(rec_ndev))

    interp = guia.get("interpretacao_dos_dados", {})
    linhas.append("CARGA ABSOLUTA: " + interp.get("carga_absoluta", {}).get("descricao", ""))
    linhas.append("VOLUME KG: " + interp.get("volume_total_kg", {}).get("descricao", ""))
    linhas.append("FREQUÊNCIA: " + interp.get("frequencia", {}).get("descricao", ""))
    linhas.append("HISTÓRICO MÍNIMO: " + str(interp.get("historico", {}).get("minimo_recomendado", 3)) + " sessões.")

    lim = guia.get("limitacoes_de_interpretacao", {})
    for chave in ["nao_assumir_qualidade_do_treino", "nao_assumir_intensidade",
                  "nao_assumir_variedade", "nao_assumir_progressao", "nao_assumir_volume"]:
        item = lim.get(chave, {})
        desc = item.get("descricao", "")
        if desc:
            linhas.append(f"{chave.upper()}: {desc}")

    fluxo = guia.get("motor_de_decisao", {}).get("fluxo", [])
    if fluxo:
        linhas.append("PROCESSO DE ANÁLISE: " + " → ".join(fluxo))

    crit = guia.get("criterios_de_analise", {})
    for tema in ["evolucao", "regressao", "estabilidade", "plateau"]:
        obj_crit = crit.get(tema, {})
        desc = obj_crit.get("descricao", "")
        if desc:
            linhas.append(f"{tema.upper()}: {desc}")
        if tema == "plateau":
            linhas.append("Critérios platô: " + ", ".join(obj_crit.get("criterios", {}).get("necessario", [])))

    if objetivo and objetivo in guia:
        obj_data = guia[objetivo]
        rep = obj_data.get("repeticoes", {})
        if rep:
            linhas.append(f"REPETIÇÕES {objetivo.upper()}: faixa {rep.get('faixa', 'N/A')}, ideal {rep.get('ideal', 'N/A')}")
        intens = obj_data.get("intensidade", {})
        carga = intens.get("carga_percentual_1rm", {})
        if isinstance(carga, dict) and carga.get("ideal"):
            linhas.append(f"INTENSIDADE {objetivo.upper()}: {carga['ideal']}")
        vol = obj_data.get("volume", {}).get("series_semanais", {})
        for nivel in ["iniciante", "intermediario", "avancado"]:
            if nivel in vol and vol[nivel].get("ideal"):
                linhas.append(f"VOLUME {nivel.upper()} ({objetivo}): {vol[nivel]['ideal']}")
    else:
        hiper = guia.get("hipertrofia", {})
        if hiper:
            linhas.append("OBJETIVO PADRÃO (HIPERTROFIA):")
            linhas.append(f"Repetições: {hiper.get('repeticoes', {}).get('faixa_pratica', '6-20')}")
            linhas.append(f"Volume iniciante/intermediário/avançado: {hiper.get('volume', {}).get('series_semanais', {}).get('iniciante', {}).get('ideal', '8-12')}/{hiper.get('volume', {}).get('series_semanais', {}).get('intermediario', {}).get('ideal', '10-16')}/{hiper.get('volume', {}).get('series_semanais', {}).get('avancado', {}).get('ideal', '12-20')}")

    checklist = guia.get("geracao_de_relatorio", {}).get("validacao_final", {}).get("checklist", [])
    if checklist:
        linhas.append("\n**ANTES DE RESPONDER, VERIFIQUE:**")
        for item in checklist:
            linhas.append(f"- {item}")

    return "\n".join(linhas)

SCHEMA_JSON = json.dumps(
    {
        "resumo": [],
        "analise": {
            "pontos_fortes": [],
            "pontos_atencao": [],
            "dados_ausentes": []
        },
        "evolucao": [],
        "recomendacoes": [],
        "sugestoes_exercicios": []
    },
    ensure_ascii=False,
    separators=(",", ":")
)

def construir_prompt(
    treinos_serializados,
    evolucao_resumida,
    catalogo_texto,
    guia_texto,
    objetivo_info,
    intro_treinos
) -> str:
    prompt = f"""
Analise os treinos utilizando exclusivamente as regras do guia.

GUIA:
{guia_texto}

TREINOS:
{json.dumps(treinos_serializados, ensure_ascii=False, separators=(",", ":"))}

EVOLUÇÃO:
{json.dumps(evolucao_resumida, ensure_ascii=False, separators=(",", ":"))}

CATÁLOGO:
{chr(10).join(catalogo_texto)}

Retorne apenas um JSON válido seguindo este schema:

{SCHEMA_JSON}
"""
    return prompt