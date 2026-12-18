import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.graph import close_persistent_memory, open_persistent_memory
from app.api import routes_agent, routes_data, routes_memory
from app.config import settings
from app.seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await seed(reset=False)  # creates tables + seed data on first run; keeps existing data
    if settings.memory_db_path:
        await open_persistent_memory(settings.memory_db_path)  # chat sessions survive restarts
    yield
    await close_persistent_memory()


def create_app() -> FastAPI:
    app = FastAPI(title="Text to Farm API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(routes_agent.router, prefix="/api")
    app.include_router(routes_data.router, prefix="/api")
    app.include_router(routes_memory.router, prefix="/api")
    return app


app = create_app()
