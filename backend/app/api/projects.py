from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
import aiosqlite

from app.db.database import get_db

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    path: str
    name: str | None = None


class ProjectOut(BaseModel):
    id: int
    name: str
    path: str
    created_at: str
    last_opened_at: str


@router.get("", response_model=list[ProjectOut])
async def list_projects(db: aiosqlite.Connection = Depends(get_db)):
    """List all registered local projects ordered by most recently opened."""
    cursor = await db.execute(
        "SELECT id, name, path, created_at, last_opened_at FROM projects ORDER BY last_opened_at DESC"
    )
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


@router.post("", response_model=ProjectOut)
async def open_project(payload: ProjectCreate, db: aiosqlite.Connection = Depends(get_db)):
    """Register or open a local project directory."""
    resolved = Path(payload.path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        raise HTTPException(status_code=400, detail=f"Directory does not exist: {resolved}")

    name = payload.name or resolved.name
    await db.execute(
        """
        INSERT INTO projects (name, path) VALUES (?, ?)
        ON CONFLICT(path) DO UPDATE SET last_opened_at = CURRENT_TIMESTAMP, name = excluded.name
        """,
        (name, str(resolved)),
    )
    await db.commit()

    cursor = await db.execute(
        "SELECT id, name, path, created_at, last_opened_at FROM projects WHERE path = ?",
        (str(resolved),),
    )
    row = await cursor.fetchone()
    return dict(row)
