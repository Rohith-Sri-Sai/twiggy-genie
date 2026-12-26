import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.core.database import engine
from app.core.rate_limit import DemoRateLimitMiddleware
from app.api.chat import router as chat_router
from app.api.routes import router as commerce_router
from app.simulator.orders import run_simulator, stop_simulator


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(run_simulator())
    try:
        yield
    finally:
        await stop_simulator(task)

app = FastAPI(
    title="Twiggy Genie API",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(DemoRateLimitMiddleware,
    chat_rpm=int(os.getenv('DEMO_CHAT_RPM', '20')),
    auth_rpm=int(os.getenv('DEMO_AUTH_RPM', '60')))

app.include_router(commerce_router)
app.include_router(chat_router)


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
