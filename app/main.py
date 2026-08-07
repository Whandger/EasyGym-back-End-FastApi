from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.db.database import Base, engine
from app.api.routes import auth, account, trainings, history, exercises
from app.api.routes import ai

# Cria as tabelas no banco caso ainda não existam.
Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.PROJECT_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(account.router)
app.include_router(trainings.router)
app.include_router(history.router)
app.include_router(exercises.router)
app.include_router(ai.router)


@app.get("/")
def health_check():
    return {"status": "ok", "service": settings.PROJECT_NAME}
