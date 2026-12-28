import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import bcrypt
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Configura ambiente de teste antes de importar app
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-super-secret-key-with-more-than-32-characters-123456"
os.environ["DATABASE_URL"] = "sqlite://"

from app.core.config import settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.core.security import (  # noqa: E402
    create_access_token,
    decode_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.db import models  # noqa: E402
from app.db.database import Base, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai_data import (  # noqa: E402
    calcular_carga_historica,
    carregar_historico,
    processar_evolucao,
    serializar_treinos,
)
from app.services.ai_prompt import extrair_regras_essenciais  # noqa: E402


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session):
    rate_limiter.reset()
    settings.RATE_LIMIT_ENABLED = True

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    rate_limiter.reset()


def _register(client: TestClient, username: str, email: str, password: str = "SenhaForte123"):
    return client.post(
        "/auth/register",
        json={"username": username, "email": email, "password": password},
    )


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ==================== 1. PASSWORD HASHING ====================

def test_argon2id_hashing_and_long_password_no_truncation():
    long_pw_a = "A" * 80 + "1"
    long_pw_b = "A" * 80 + "2"

    h1 = hash_password(long_pw_a)
    h2 = hash_password(long_pw_a)

    assert h1.startswith("$argon2id$")
    assert h1 != h2  # salts aleatórios únicos
    assert verify_password(long_pw_a, h1) is True
    assert verify_password(long_pw_b, h1) is False  # sem truncamento de 72 bytes
    assert verify_password("qualquer", "hash-corrompido-sem-formato") is False
    assert needs_rehash(h1) is False


def test_legacy_bcrypt_login_verifies_and_transparently_migrates_to_argon2(client, db_session):
    legacy_hash = bcrypt.hashpw(b"LegacyPass123", bcrypt.gensalt()).decode("utf-8")
    user = models.User(
        username="legado",
        email="legado@easygym.app",
        hashed_password=legacy_hash,
        token_version=1,
    )
    db_session.add(user)
    db_session.commit()

    assert needs_rehash(legacy_hash) is True

    res = client.post(
        "/auth/login",
        json={"username": "legado", "password": "LegacyPass123"},
    )
    assert res.status_code == 200
    assert "access_token" in res.json()

    db_session.refresh(user)
    assert user.hashed_password.startswith("$argon2id$")
    assert verify_password("LegacyPass123", user.hashed_password) is True


# ==================== 2. JWT JTI & REVOCATION ====================

def test_jwt_contains_unique_jti_and_required_claims(client):
    r1 = _register(client, "whandger", "whandger@easygym.app")
    assert r1.status_code == 201
    token1 = r1.json()["access_token"]

    r2 = client.post("/auth/login", json={"username": "whandger", "password": "SenhaForte123"})
    assert r2.status_code == 200
    token2 = r2.json()["access_token"]

    p1 = decode_access_token(token1)
    p2 = decode_access_token(token2)
    assert p1 is not None and p2 is not None
    assert p1["jti"] != p2["jti"]
    uuid.UUID(p1["jti"])  # valida UUID válido
    assert p1["type"] == "access"
    assert p1["iss"] == settings.JWT_ISSUER
    assert p1["aud"] == settings.JWT_AUDIENCE
    assert p1["tv"] == 1
    assert "iat" in p1 and "nbf" in p1 and "exp" in p1


def test_logout_revokes_only_current_jti(client):
    r1 = _register(client, "atleta1", "atleta1@easygym.app")
    token1 = r1.json()["access_token"]

    r2 = client.post("/auth/login", json={"username": "atleta1", "password": "SenhaForte123"})
    token2 = r2.json()["access_token"]

    # Logout da sessão 1 revoga apenas token1
    out = client.post("/auth/logout", headers=_auth_header(token1))
    assert out.status_code == 204

    assert client.get("/auth/me", headers=_auth_header(token1)).status_code == 401
    assert client.get("/auth/me", headers=_auth_header(token2)).status_code == 200


def test_logout_all_revokes_every_session(client):
    r1 = _register(client, "atleta2", "atleta2@easygym.app")
    token1 = r1.json()["access_token"]
    token2 = client.post(
        "/auth/login", json={"username": "atleta2", "password": "SenhaForte123"}
    ).json()["access_token"]

    out = client.post("/auth/logout-all", headers=_auth_header(token1))
    assert out.status_code == 204

    assert client.get("/auth/me", headers=_auth_header(token1)).status_code == 401
    assert client.get("/auth/me", headers=_auth_header(token2)).status_code == 401


def test_password_change_revokes_old_tokens_and_returns_rotated_header(client):
    token1 = _register(client, "atleta3", "atleta3@easygym.app").json()["access_token"]
    token2 = client.post(
        "/auth/login", json={"username": "atleta3", "password": "SenhaForte123"}
    ).json()["access_token"]

    upd = client.put(
        "/account/profile",
        headers=_auth_header(token1),
        json={"password": "NovaSenhaSuperSegura456"},
    )
    assert upd.status_code == 200
    rotated_token = upd.headers.get("X-New-Access-Token")
    assert rotated_token is not None

    # Tokens antigos são imediatamente invalidados
    assert client.get("/auth/me", headers=_auth_header(token1)).status_code == 401
    assert client.get("/auth/me", headers=_auth_header(token2)).status_code == 401
    # Novo token rotacionado funciona
    assert client.get("/auth/me", headers=_auth_header(rotated_token)).status_code == 200


def test_malformed_and_tampered_jwts_rejected_cleanly(client):
    # Token sem jti
    now = datetime.now(timezone.utc)
    no_jti = jwt.encode(
        {
            "sub": "1",
            "iat": now,
            "nbf": now,
            "exp": now + timedelta(hours=1),
            "iss": settings.JWT_ISSUER,
            "aud": settings.JWT_AUDIENCE,
            "type": "access",
            "tv": 1,
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    assert client.get("/auth/me", headers=_auth_header(no_jti)).status_code == 401

    # Token com sub não numérico (antes causava HTTP 500 ValueError)
    non_int_sub = create_access_token(subject="nao-e-numero", token_version=1)
    assert client.get("/auth/me", headers=_auth_header(non_int_sub)).status_code == 401

    # Token expirado
    expired = create_access_token(subject="1", token_version=1, expires_delta=timedelta(seconds=-10))
    assert client.get("/auth/me", headers=_auth_header(expired)).status_code == 401


def test_delete_account_without_trailing_slash_revokes_token_and_cascades(client):
    token = _register(client, "deletavel", "del@easygym.app").json()["access_token"]
    client.post(
        "/trainings",
        headers=_auth_header(token),
        json={
            "nome": "Treino A",
            "exercicios": [{"nomeExercicio": "Supino", "serie": "4", "repeticoes": "10", "peso": "60"}],
        },
    )

    # Sem barra final (como o frontend chama) — não deve dar redirect 307
    res = client.delete("/account", headers=_auth_header(token), follow_redirects=False)
    assert res.status_code == 204
    assert client.get("/auth/me", headers=_auth_header(token)).status_code == 401


# ==================== 3. AUTH VALIDATION, SECURITY HEADERS & RATE LIMIT ====================

def test_auth_validation_case_insensitivity_and_malformed_login_json(client):
    # Senha muito curta
    assert _register(client, "curta", "curta@easygym.app", password="123").status_code == 422

    # Cadastro case-insensitive
    assert _register(client, "Whandger", "User@EasyGym.app").status_code == 201
    assert _register(client, "whandger", "outro@easygym.app").status_code == 400
    assert _register(client, "outro", "user@easygym.app").status_code == 400

    # Login via Swagger form-urlencoded
    form_res = client.post(
        "/auth/login",
        data={"username": "WHANDGER", "password": "SenhaForte123"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert form_res.status_code == 200

    # JSON malformado / lista não deve causar 500
    bad_json = client.post(
        "/auth/login",
        content=b"{malformed",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400

    list_json = client.post("/auth/login", json=["not", "an", "object"])
    assert list_json.status_code == 422


def test_photo_url_xss_blocked_and_valid_accepted(client):
    token = _register(client, "foto_user", "foto@easygym.app").json()["access_token"]

    xss = client.put(
        "/account/profile",
        headers=_auth_header(token),
        json={"photoUrl": "javascript:alert(1)"},
    )
    assert xss.status_code == 422

    svg_xss = client.put(
        "/account/profile",
        headers=_auth_header(token),
        json={"photoUrl": "data:image/svg+xml;base64,PHN2Zz4="},
    )
    assert svg_xss.status_code == 422

    valid = client.put(
        "/account/profile",
        headers=_auth_header(token),
        json={"photoUrl": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"},
    )
    assert valid.status_code == 200
    assert valid.json()["photoUrl"].startswith("data:image/png;base64,")


def test_security_headers_and_rate_limit(client):
    health = client.get("/")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert health.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    # /auth/* deve ter Cache-Control: no-store
    forgot = client.post("/auth/forgot-password", json={"email": "a@b.com"})
    assert forgot.status_code == 200
    assert forgot.headers.get("Cache-Control") == "no-store"

    # Dispara rate limit em /auth/forgot-password (limite = 5 em 300s)
    for _ in range(4):
        assert client.post("/auth/forgot-password", json={"email": "a@b.com"}).status_code == 200
    blocked = client.post("/auth/forgot-password", json={"email": "a@b.com"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


# ==================== 4. IDOR ISOLATION & WORKOUT BUG FIXES ====================

def test_trainings_duplicate_check_wildcard_safety_and_idor(client):
    t_a = _register(client, "userA", "a@easygym.app").json()["access_token"]
    t_b = _register(client, "userB", "b@easygym.app").json()["access_token"]

    # Cria dois treinos para User A
    c1 = client.post(
        "/trainings",
        headers=_auth_header(t_a),
        json={
            "nome": "Treino A",
            "exercicios": [{"nomeExercicio": "Supino", "serie": "4", "repeticoes": "10", "peso": "70"}],
        },
    )
    assert c1.status_code == 201
    id1 = c1.json()["id"]

    # Wildcard '%' não deve colidir com 'Treino A'
    c_wild = client.post(
        "/trainings",
        headers=_auth_header(t_a),
        json={
            "nome": "%",
            "exercicios": [{"nomeExercicio": "Remada", "serie": "3", "repeticoes": "12", "peso": "50"}],
        },
    )
    assert c_wild.status_code == 201
    id2 = c_wild.json()["id"]

    # PUT não deve permitir renomear para um nome já existente (case-insensitive)
    dup_put = client.put(
        f"/trainings/{id2}",
        headers=_auth_header(t_a),
        json={
            "nome": "treino a",
            "exercicios": [{"nomeExercicio": "Remada", "serie": "3", "repeticoes": "12", "peso": "50"}],
        },
    )
    assert dup_put.status_code == 400

    # IDOR: User B não pode alterar, excluir nem analisar treino de User A
    assert (
        client.put(
            f"/trainings/{id1}",
            headers=_auth_header(t_b),
            json={"nome": "Hack", "exercicios": []},
        ).status_code
        == 404
    )
    assert client.delete(f"/trainings/{id1}", headers=_auth_header(t_b)).status_code == 404
    assert (
        client.post("/ai/dicas", headers=_auth_header(t_b), json={"treino_ids": [id1]}).status_code
        == 404
    )


# ==================== 5. AI SERVICES & SCHEMA MIGRATION BUG FIXES ====================

def test_ai_prompt_maps_forca_and_resistencia_objectives():
    with open("app/data/guia_musculacao.json", "r", encoding="utf-8") as f:
        guia = json.load(f)

    regras_forca = extrair_regras_essenciais(guia, objetivo="forca")
    assert "OBJETIVO SELECIONADO: FORCA_MAXIMA" in regras_forca
    assert "OBJETIVO PADRÃO (HIPERTROFIA)" not in regras_forca

    regras_res = extrair_regras_essenciais(guia, objetivo="resistencia")
    assert "OBJETIVO SELECIONADO: RESISTENCIA_MUSCULAR" in regras_res
    assert "VOLUME INICIANTE (resistencia_muscular): 8-12" in regras_res
    assert "OBJETIVO PADRÃO (HIPERTROFIA)" not in regras_res

    regras_pot = extrair_regras_essenciais(guia, objetivo="potencia")
    assert "OBJETIVO SELECIONADO: POTENCIA" in regras_pot

    regras_hip = extrair_regras_essenciais(guia, objetivo="hipertrofia")
    assert "OBJETIVO SELECIONADO: HIPERTROFIA" in regras_hip


def test_ai_data_chronological_br_dates_and_resilient_numeric_parsing(db_session):
    user = models.User(
        username="aiuser",
        email="ai@easygym.app",
        hashed_password=hash_password("Senha123"),
        token_version=1,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    # Datas fora de ordem alfabética ("05/03/2026" < "20/01/2026" como string!)
    r_jan = models.TrainingRecord(
        nome="Treino A", data="20/01/2026", hora="18:00", duracao="1h0m", owner_id=user.id
    )
    r_jan.exercicios = [
        models.TrainingRecordExercise(
            nome_exercicio="Supino", serie="4", repeticoes="8-12", peso="60,5"
        )
    ]
    r_mar = models.TrainingRecord(
        nome="Treino A", data="05/03/2026", hora="18:00", duracao="1h0m", owner_id=user.id
    )
    r_mar.exercicios = [
        models.TrainingRecordExercise(
            nome_exercicio="Supino", serie="4", repeticoes="10", peso="70"
        )
    ]
    r_vazio = models.TrainingRecord(
        nome="Treino A", data="10/02/2026", hora="18:00", duracao="1h0m", owner_id=user.id
    )
    r_vazio.exercicios = [
        models.TrainingRecordExercise(
            nome_exercicio="Supino", serie="4", repeticoes="falha", peso=""
        )
    ]
    db_session.add_all([r_mar, r_vazio, r_jan])
    db_session.commit()

    registros = carregar_historico(db_session, user.id, ["Treino A"])
    assert [r.data for r in registros] == ["20/01/2026", "10/02/2026", "05/03/2026"]

    carga = calcular_carga_historica(registros)
    assert carga["Supino"]["min"] == 60.5  # peso vazio não zera o mínimo
    assert carga["Supino"]["max"] == 70.0

    evo = processar_evolucao(registros)
    assert evo["Supino"]["peso_inicial"] == 60.5
    assert evo["Supino"]["peso_final"] == 70.0
    assert evo["Supino"]["variacao_abs_kg"] == 9.5

    treino = models.Training(nome="Treino A", owner_id=user.id)
    treino.exercicios = [
        models.Exercise(nome_exercicio="Supino", serie="4", repeticoes="8-12", peso="70,5")
    ]
    serializado = serializar_treinos([treino], carga, [])
    assert serializado[0]["exercicios"][0]["repeticoes"] == 8
    assert serializado[0]["exercicios"][0]["peso_atual"] == 70.5


def test_ai_dicas_sanitizes_internal_errors_and_handles_missing_ids(client):
    token = _register(client, "ai_route", "ai_route@easygym.app").json()["access_token"]

    # ID inexistente -> 404 limpo (não 500)
    missing = client.post("/ai/dicas", headers=_auth_header(token), json={"treino_ids": [9999]})
    assert missing.status_code == 404

    # Cria treino e simula erro interno inesperado -> não vaza traceback ou nome de exceção
    t_id = client.post(
        "/trainings",
        headers=_auth_header(token),
        json={
            "nome": "Treino A",
            "exercicios": [{"nomeExercicio": "Supino", "serie": "4", "repeticoes": "10", "peso": "60"}],
        },
    ).json()["id"]

    with patch("app.api.routes.ai._chamar_groq_com_fallback", side_effect=KeyError("segredo_interno")):
        err = client.post("/ai/dicas", headers=_auth_header(token), json={"treino_ids": [t_id]})
        assert err.status_code == 500
        assert "segredo_interno" not in err.json()["detail"]
        assert "KeyError" not in err.json()["detail"]


def test_init_db_adds_token_version_to_legacy_sqlite_table():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE users ("
                "id INTEGER PRIMARY KEY, "
                "username VARCHAR NOT NULL, "
                "email VARCHAR NOT NULL, "
                "hashed_password VARCHAR NOT NULL)"
            )
        )
    init_db(target_engine=engine)
    with engine.connect() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()]
    assert "token_version" in cols
