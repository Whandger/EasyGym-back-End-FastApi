import unicodedata

def extrair_grupo_muscular(exercicio_nome: str, catalogo: list) -> dict:
    for ex in catalogo:
        if ex.get("nome", "").lower() == exercicio_nome.lower():
            musculos = ex.get("musculoAlvo", [])
            partes = ex.get("partesDoCorpo", [])
            return {
                "musculos_alvo": musculos,
                "partes_corpo": partes,
                "grupo_principal": partes[0] if partes else (musculos[0] if musculos else "não identificado")
            }
    return {"musculos_alvo": [], "partes_corpo": [], "grupo_principal": "não identificado"}

def normalizar(texto: str) -> str:
    """Remove acentos e converte para minúsculas."""
    return unicodedata.normalize('NFD', texto.lower().strip()).encode('ascii', 'ignore').decode()

def construir_catalogo_map(catalogo: list) -> dict:
    """Mapa nome_normalizado -> (nome_original, conjunto de músculos alvo)."""
    catalogo_map = {}
    for ex in catalogo:
        nome = ex.get("nome", "")
        nome_norm = normalizar(nome)
        alvos = set()
        for a in ex.get("musculoAlvo", []):
            a_norm = normalizar(a)
            if a_norm:
                alvos.add(a_norm)
        catalogo_map[nome_norm] = {
            "nome_original": nome,
            "alvos": alvos
        }
    return catalogo_map

def validar_sugestoes(sugestoes: list, catalogo_map: dict, alvos_do_treino: set) -> list:
    """Filtra sugestões que existem no catálogo e compartilham ao menos um músculo alvo com o treino."""
    sugestoes_validas = []
    for sug in sugestoes:
        nome_sug = sug.get("exercicio", "")
        nome_norm = normalizar(nome_sug)
        if nome_norm in catalogo_map:
            info = catalogo_map[nome_norm]
            if info["alvos"] & alvos_do_treino:
                sug["exercicio"] = info["nome_original"]
                sugestoes_validas.append(sug)
    return sugestoes_validas