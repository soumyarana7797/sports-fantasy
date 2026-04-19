from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.redis_client import close_redis, init_redis
from app.database import create_db_and_tables

# Import all models so SQLModel.metadata is populated before create_all
import app.models  # noqa: F401


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await create_db_and_tables()
    await init_redis()
    yield
    # Shutdown
    await close_redis()


app = FastAPI(
    title="Fantasy Cricket Engine",
    description="Mini Dream11-like system — real-time leaderboard, wallet, contests, scoring.",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(api_router)


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok"}
