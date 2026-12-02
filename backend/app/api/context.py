from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
import aiosqlite

from app.context.retriever import HybridRetriever, RetrievedContext, retrievers
from app.db.database import get_db

router = APIRouter(prefix="/api/context", tags=["context"])


async def _get_root(project_id: int, db: aiosqlite.Connection) -> Path:
    cursor = await db.execute("SELECT path FROM projects WHERE id = ?", (project_id,))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return Path(row["path"]).resolve()


@router.post("/index")
async def index_project(
    project_id: int = Query(...),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Index a project's source files into the hybrid BM25 + Vector retriever."""
    root = await _get_root(project_id, db)
    retriever = HybridRetriever()
    count = retriever.index_directory(root)
    retrievers[project_id] = retriever
    return {"status": "indexed", "project_id": project_id, "chunks": count}


@router.get("/search", response_model=list[RetrievedContext])
async def search_context(
    project_id: int = Query(...),
    q: str = Query(...),
    top_k: int = Query(8, ge=1, le=50),
):
    """Run hybrid BM25 + Vector search over the indexed project."""
    retriever = retrievers.get(project_id)
    if not retriever:
        raise HTTPException(status_code=400, detail="Project not indexed yet. Call /api/context/index first.")
    return retriever.retrieve(q, top_k=top_k)
