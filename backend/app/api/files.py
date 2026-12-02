from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
import aiosqlite

from app.db.database import get_db

router = APIRouter(prefix="/api/files", tags=["files"])

IGNORED_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache", "dist", "build"}


class FileNode(BaseModel):
    name: str
    path: str
    is_dir: bool
    children: list["FileNode"] | None = None


class FileContentResponse(BaseModel):
    path: str
    content: str


class FileWriteRequest(BaseModel):
    project_id: int
    path: str
    content: str


async def _get_project_root(project_id: int, db: aiosqlite.Connection) -> Path:
    cursor = await db.execute("SELECT path FROM projects WHERE id = ?", (project_id,))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return Path(row["path"]).resolve()


def _resolve_scoped_path(root: Path, relative_path: str) -> Path:
    target = (root / relative_path).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(status_code=403, detail="Access denied: path outside workspace")
    return target


def _build_tree(directory: Path, root: Path, depth: int = 0, max_depth: int = 4) -> list[FileNode]:
    if depth > max_depth:
        return []
    nodes: list[FileNode] = []
    try:
        entries = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except PermissionError:
        return []

    for entry in entries:
        if entry.name in IGNORED_DIRS:
            continue
        rel = str(entry.relative_to(root))
        if entry.is_dir():
            nodes.append(
                FileNode(
                    name=entry.name,
                    path=rel,
                    is_dir=True,
                    children=_build_tree(entry, root, depth + 1, max_depth),
                )
            )
        else:
            nodes.append(FileNode(name=entry.name, path=rel, is_dir=False))
    return nodes


@router.get("/tree", response_model=list[FileNode])
async def get_file_tree(
    project_id: int = Query(...),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Return the workspace file tree for a project."""
    root = await _get_project_root(project_id, db)
    return _build_tree(root, root)


@router.get("/content", response_model=FileContentResponse)
async def read_file_content(
    project_id: int = Query(...),
    path: str = Query(...),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Read a file within the project workspace."""
    root = await _get_project_root(project_id, db)
    target = _resolve_scoped_path(root, path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Binary file cannot be displayed as text")
    return FileContentResponse(path=path, content=content)


@router.put("/content")
async def write_file_content(
    payload: FileWriteRequest,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Write content to a file within the project workspace."""
    root = await _get_project_root(payload.project_id, db)
    target = _resolve_scoped_path(root, payload.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload.content, encoding="utf-8")
    return {"status": "ok", "path": payload.path}
