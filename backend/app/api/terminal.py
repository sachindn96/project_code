import asyncio
from pathlib import Path
import shlex
import sys
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
import aiosqlite

from app.config import settings
from app.db.database import get_db

router = APIRouter(prefix="/api/terminal", tags=["terminal"])

READONLY_BINARIES = {"ls", "cat", "head", "tail", "pwd", "echo", "which", "git", "pytest", "python", "python3"}
DANGEROUS_BINARIES = {"rm", "rmdir", "dd", "mkfs", "fdisk", "shutdown", "reboot", "kill", "pkill", "sudo", "su", "chmod", "chown"}

_active_processes: dict[str, asyncio.subprocess.Process] = {}


def classify_command_risk(command: str) -> tuple[str, str]:
    """Classify a shell command into safe_readonly, moderate, or destructive."""
    stripped = command.strip()
    if not stripped:
        return "moderate", "Empty command"
    if any(op in stripped for op in ("|", "&&", ";", "`", "$(", ">", ">>")):
        if any(d in stripped.split() for d in DANGEROUS_BINARIES):
            return "destructive", "Chained command contains destructive binary"
        return "moderate", "Command uses shell operators or redirection"
    if ".." in stripped:
        return "destructive", "Command references parent directory (..)"
    try:
        tokens = shlex.split(stripped)
    except ValueError:
        return "destructive", "Unparseable shell syntax"
    binary = Path(tokens[0]).name if tokens else ""
    if binary in DANGEROUS_BINARIES:
        return "destructive", f"'{binary}' is classified as a destructive command"
    if binary in READONLY_BINARIES:
        return "safe_readonly", f"'{binary}' is in the read-only allowlist"
    return "moderate", f"'{binary}' is not in the read-only allowlist"


class TerminalRunRequest(BaseModel):
    project_id: int
    command: str
    timeout_seconds: int | None = None
    approved: bool = False
    policy_mode: str = "ask_dangerous"  # "ask_always" | "ask_dangerous" | "workspace_auto"


class TerminalRunResponse(BaseModel):
    run_id: str
    command: str
    status: str  # "completed" | "approval_required" | "cancelled" | "timed_out"
    risk_level: str
    reason: str
    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


@router.post("/run", response_model=TerminalRunResponse)
async def run_terminal_command(
    payload: TerminalRunRequest,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Execute a shell command inside the project's root directory with risk & approval checks."""
    cursor = await db.execute("SELECT path FROM projects WHERE id = ?", (payload.project_id,))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")

    risk_level, reason = classify_command_risk(payload.command)
    needs_approval = (
        payload.policy_mode == "ask_always"
        or (payload.policy_mode == "ask_dangerous" and risk_level in ("moderate", "destructive"))
        or (payload.policy_mode == "workspace_auto" and risk_level == "destructive")
    )

    run_id = str(uuid.uuid4())[:8]
    if needs_approval and not payload.approved:
        return TerminalRunResponse(
            run_id=run_id,
            command=payload.command,
            status="approval_required",
            risk_level=risk_level,
            reason=reason,
        )

    cwd = Path(row["path"]).resolve()
    timeout = payload.timeout_seconds or settings.command_timeout_seconds

    if sys.platform == "win32":
        proc = await asyncio.create_subprocess_exec(
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            payload.command,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    else:
        proc = await asyncio.create_subprocess_shell(
            payload.command,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    _active_processes[run_id] = proc

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return TerminalRunResponse(
            run_id=run_id,
            command=payload.command,
            status="completed",
            risk_level=risk_level,
            reason=reason,
            exit_code=proc.returncode or 0,
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            timed_out=False,
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return TerminalRunResponse(
            run_id=run_id,
            command=payload.command,
            status="timed_out",
            risk_level=risk_level,
            reason=reason,
            exit_code=-1,
            stderr=f"Command timed out after {timeout} seconds",
            timed_out=True,
        )
    finally:
        _active_processes.pop(run_id, None)


@router.post("/cancel/{run_id}")
async def cancel_terminal_command(run_id: str) -> dict[str, str]:
    """Cancel a running terminal command."""
    proc = _active_processes.get(run_id)
    if not proc:
        raise HTTPException(status_code=404, detail="Running command not found")
    proc.kill()
    await proc.wait()
    _active_processes.pop(run_id, None)
    return {"status": "cancelled", "run_id": run_id}
