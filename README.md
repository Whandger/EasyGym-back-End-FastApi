# EasyGym API (FastAPI)

Backend para o **EasyGym** (MVP da disciplina de Desenvolvimento Web da PUC-Rio), pensado para substituir o `localStorage` do frontend por uma API real, mantendo o mesmo formato de dados já usado no front (`nomeExercicio`, `jsonId`, `serie`, `repeticoes`, etc.).

## 🏗️ Arquitetura da Aplicação

```mermaid
graph LR
    A[Usuário] --> B[Frontend - React/Vite]
    B -->|HTTP + JWT| C[API - FastAPI]
    C --> D[(PostgreSQL/SQLite)]
    C -->|HTTP| E[Groq API - LLM externo]
    E -->|JSON| C
    C -->|JSON| B
    B -->|renderiza| A
```

## Stack

- FastAPI + Uvicorn
- SQLAlchemy + SQLite (troque para Postgres/MySQL via `DATABASE_URL`)
- JWT (python-jose) + bcrypt (passlib) para autenticação
- Groq API (LLM) para geração de dicas de treino personalizadas

## Como rodar

```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # ajuste SECRET_KEY e GROQ_API_KEY antes de ir pra produção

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

### IA — Dicas de treino (`/ai`) — requer token
| Método | Rota | Descrição |
|---|---|---|
| POST | `/ai/dicas` | Gera uma análise dos treinos selecionados (pontos fortes, pontos de atenção, evolução de carga e sugestões de exercícios do catálogo) usando um LLM externo |

## 🌐 API Externa: Groq

Esta API consome o serviço de inferência de LLM da **[Groq](https://groq.com/)** na rota `POST /ai/dicas` para transformar os treinos, o histórico de cargas e um guia de musculação internos em uma análise em linguagem natural.

- **O que faz**: recebe uma lista de `treino_ids` do usuário autenticado, monta um prompt com o histórico de cargas e o catálogo de exercícios, e envia para a Groq. A resposta (JSON estruturado) é validada e devolvida ao frontend.
- **Modelos usados**: com fallback automático entre `llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `openai/gpt-oss-120b` e `openai/gpt-oss-20b`, tentando o próximo caso um modelo esteja indisponível ou com limite de taxa excedido.
- **Licença/custo**: a Groq oferece uma camada gratuita (free tier) para desenvolvimento, sujeita a limites de requisições por minuto/dia.
- **Cadastro**: é necessário criar uma conta em [console.groq.com](https://console.groq.com/) e gerar uma API key.
- **Configuração**: defina a variável `GROQ_API_KEY` no `.env` (veja `.env.example`). Sem essa variável, `POST /ai/dicas` retorna erro 500.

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
- `GROQ_API_KEY` por uma chave válida da sua conta Groq
- adicione a URL do seu frontend em produção em `CORS_ORIGINS` (`app/core/config.py`)

## 🐳 Executando com Docker Compose

O `docker-compose.yml` deste repositório sobe **Postgres + backend** (e opcionalmente o frontend) já configurados juntos.

### Pré-requisitos

- Docker e Docker Compose, com o Docker Desktop **rodando**
- Para subir o frontend junto, clone os dois repositórios lado a lado:

```
Projetos/
├── EasyGym-back-End-FastApi/   ← rode os comandos daqui de dentro
└── EasyGym-front-End-Vite/
```

### 1. Configurar variáveis de ambiente

Dentro da pasta `EasyGym-back-End-FastApi/`:

```bash
cp .env.example .env
```

Edite o `.env` e defina pelo menos `SECRET_KEY`, `POSTGRES_PASSWORD` e `GROQ_API_KEY` com valores reais.

### 2. Iniciar a aplicação

Ainda de dentro de `EasyGym-back-End-FastApi/`:

```bash
docker compose up -d --build
```

> **Observação:** Em versões mais antigas do Docker, utilize `docker-compose up -d --build`.

Isso sobe três serviços: `db` (Postgres), `backend` (a API) e `frontend` (se o repo do frontend estiver clonado em `../EasyGym-front-End-Vite`, conforme a estrutura acima). Se você não tiver o frontend clonado ainda, comente o serviço `frontend` no `docker-compose.yml` ou rode só `docker compose up -d db backend`.

### 3. Acessar a aplicação

| Serviço | URL |
|---------|-----|
| 🌐 Frontend | http://localhost |
| ⚙️ API | http://localhost:8000 |
| 📚 Swagger | http://localhost:8000/docs |
| 🐘 Postgres | localhost:5432 |

### 4. Encerrar os containers

```bash
docker compose down
```

Para apagar também os dados do Postgres: `docker compose down -v`.