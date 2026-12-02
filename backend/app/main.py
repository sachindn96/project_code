from contextlib import asynccontextmanager
import aiosqlite
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db.database import init_db
from app.providers.base import ProviderType
from app.providers.router import registry
from app.api import projects, files, terminal, providers, agent, external, context, git_ops


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with aiosqlite.connect(settings.db_path) as db:
        cursor = await db.execute("SELECT key, value FROM app_settings WHERE key IN ('active_provider', 'active_model')")
        rows = dict(await cursor.fetchall())
        if "active_provider" in rows and "active_model" in rows:
            try:
                registry.set_active_model(ProviderType(rows["active_provider"]), rows["active_model"])
            except ValueError:
                pass
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects.router)
app.include_router(files.router)
app.include_router(terminal.router)
app.include_router(providers.router)
app.include_router(agent.router)
app.include_router(external.router)
app.include_router(context.router)
app.include_router(git_ops.router)


@app.get("/api/health")
async def health_check() -> dict[str, str]:
    """Return backend health status."""
    return {"status": "ok", "version": settings.version}
