# EasyGym API (FastAPI)

Backend para o **EasyGym** (MVP da disciplina de Desenvolvimento Web da PUC-Rio), pensado para substituir o `localStorage` do frontend por uma API real, mantendo o mesmo formato de dados já usado no front (`nomeExercicio`, `jsonId`, `serie`, `repeticoes`, etc.).

## Stack

- FastAPI + Uvicorn
- SQLAlchemy + SQLite (troque para Postgres/MySQL via `DATABASE_URL`)
- JWT (python-jose) + bcrypt (passlib) para autenticação

## Como rodar

```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # ajuste SECRET_KEY antes de ir pra produção

uvicorn app.main:app --reload --port 8000
```

A API sobe em `http://localhost:8000`. Documentação interativa (Swagger) em `http://localhost:8000/docs`.

O banco (`easygym.db`, SQLite) é criado automaticamente na primeira execução.

## Endpoints

### Autenticação (`/auth`)
| Método | Rota | Descrição |
|---|---|---|
| POST | `/auth/register` | Cria conta, retorna token + usuário |
| POST | `/auth/login` | Login, retorna token + usuário |
| POST | `/auth/forgot-password` | Simula recuperação de senha |
| GET | `/auth/me` | Dados do usuário logado |

### Conta (`/account`) — requer token
| Método | Rota | Descrição |
|---|---|---|
| PUT | `/account/profile` | Atualiza username, senha e/ou foto (`photoUrl`) |
| DELETE | `/account` | Exclui a conta e todos os dados (treinos, histórico) |

### Treinos (`/trainings`) — requer token
| Método | Rota | Descrição |
|---|---|---|
| GET | `/trainings` | Lista treinos do usuário |
| POST | `/trainings` | Cria treino |
| PUT | `/trainings/{id}` | Atualiza treino (nome + exercícios) |
| DELETE | `/trainings/{id}` | Exclui treino |
| PUT | `/trainings/{id}/exercises/{exercise_id}` | Atualiza um exercício específico |

### Histórico (`/history`) — requer token
| Método | Rota | Descrição |
|---|---|---|
| GET | `/history` | Lista histórico do usuário |
| POST | `/history` | Salva um registro de treino realizado |
| PUT | `/history/{id}` | Atualiza um registro |
| DELETE | `/history/{id}` | Exclui um registro |

### Catálogo de exercícios (`/exercicios`) — público
| Método | Rota | Descrição |
|---|---|---|
| GET | `/exercicios?search=&musculo=` | Lista/filtra o catálogo |
| GET | `/exercicios/{exerciseId}` | Detalhe de um exercício |

## Autenticação

Todas as rotas protegidas esperam o header:

```
Authorization: Bearer <token>
```

O token é obtido em `/auth/register` ou `/auth/login` e expira em 24h (configurável via `ACCESS_TOKEN_EXPIRE_HOURS`).

## Deploy

Para produção, troque:
- `SECRET_KEY` por um valor aleatório forte
- `DATABASE_URL` para Postgres (ex: Railway, Render, Supabase)
- adicione a URL do seu frontend em produção em `CORS_ORIGINS` (`app/core/config.py`)

markdown
## 🐳 Rodando com Docker (backend)

### Pré‑requisitos
- Docker e Docker Compose instalados.

### 1. Apenas o backend
Na pasta `EasyGym-back-End-FastApi/`, execute:

```bash
docker-compose up -d
A API estará em http://localhost:8000/docs. O banco SQLite será persistido em um volume.

Para parar:

bash
docker-compose down
