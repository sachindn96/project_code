import asyncio
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
import aiosqlite

from app.db.database import get_db

router = APIRouter(prefix="/api/git", tags=["git"])


async def _get_root(project_id: int, db: aiosqlite.Connection) -> Path:
    cursor = await db.execute("SELECT path FROM projects WHERE id = ?", (project_id,))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return Path(row["path"]).resolve()


async def _run_git(cwd: Path, *args: str) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "git", *args, cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await asyncio.wait_for(proc.communicate(), timeout=15.0)
    return proc.returncode or 0, out.decode("utf-8", errors="replace"), err.decode("utf-8", errors="replace")


class GitBranchRequest(BaseModel):
    project_id: int
    branch_name: str
    approved: bool = False


class GitCommitRequest(BaseModel):
    project_id: int
    message: str
    approved: bool = False


@router.get("/status")
async def git_status(project_id: int = Query(...), db: aiosqlite.Connection = Depends(get_db)):
    root = await _get_root(project_id, db)
    code, out, err = await _run_git(root, "status", "--short")
    return {"exit_code": code, "status": out, "error": err}


@router.get("/diff")
async def git_diff(project_id: int = Query(...), db: aiosqlite.Connection = Depends(get_db)):
    root = await _get_root(project_id, db)
    code, out, err = await _run_git(root, "diff")
    return {"exit_code": code, "diff": out, "error": err}


@router.post("/branch")
async def git_create_branch(payload: GitBranchRequest, db: aiosqlite.Connection = Depends(get_db)):
    if not payload.approved:
        return {"status": "approval_required", "action": "git checkout -b", "branch": payload.branch_name}
    root = await _get_root(payload.project_id, db)
    code, out, err = await _run_git(root, "checkout", "-b", payload.branch_name)
    if code != 0:
        raise HTTPException(status_code=400, detail=err or out)
    return {"status": "ok", "branch": payload.branch_name}


@router.post("/commit")
async def git_commit(payload: GitCommitRequest, db: aiosqlite.Connection = Depends(get_db)):
    if not payload.approved:
        return {"status": "approval_required", "action": "git commit", "message": payload.message}
    root = await _get_root(payload.project_id, db)
    await _run_git(root, "add", "-A")
    code, out, err = await _run_git(root, "commit", "-m", payload.message)
    if code != 0:
        raise HTTPException(status_code=400, detail=err or out)
    return {"status": "committed", "output": out}
