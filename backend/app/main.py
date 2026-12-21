
from fastapi import FastAPI
from sqlalchemy import text

from app.core.database import engine
from app.api.routes import router as commerce_router

app = FastAPI(
    title="Twiggy Genie API",
    version="0.2.0",
)

app.include_router(commerce_router)


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/health/db")
def database_health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception:
        return {"status": "unhealthy", "database": "disconnected"}
