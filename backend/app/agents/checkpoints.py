import difflib
from pathlib import Path
import uuid
from pydantic import BaseModel


class FileChangeProposal(BaseModel):
    change_id: str
    path: str
    new_content: str
    diff: str
    is_new_file: bool
    status: str = "pending"  # "pending" | "approved" | "rejected" | "rolled_back"


class Checkpoint(BaseModel):
    checkpoint_id: str
    path: str
    existed: bool
    previous_content: str | None = None


class CheckpointManager:
    """Manages file change proposals, unified diffs, and rollback checkpoints."""

    def __init__(self) -> None:
        self._proposals: dict[str, FileChangeProposal] = {}
        self._checkpoints: dict[str, Checkpoint] = {}

    def propose_change(self, root: Path, rel_path: str, new_content: str) -> FileChangeProposal:
        target = (root / rel_path).resolve()
        if not target.is_relative_to(root):
            raise PermissionError("Path outside workspace")

        existed = target.exists() and target.is_file()
        old_content = target.read_text(encoding="utf-8") if existed else ""
        diff_lines = difflib.unified_diff(
            old_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
        )
        diff_text = "".join(diff_lines)
        change_id = str(uuid.uuid4())[:8]
        proposal = FileChangeProposal(
            change_id=change_id,
            path=rel_path,
            new_content=new_content,
            diff=diff_text,
            is_new_file=not existed,
        )
        self._proposals[change_id] = proposal
        return proposal

    def apply_proposal(self, root: Path, change_id: str) -> Checkpoint:
        proposal = self._proposals.get(change_id)
        if not proposal:
            raise KeyError(f"Proposal {change_id} not found")
        target = (root / proposal.path).resolve()
        if not target.is_relative_to(root):
            raise PermissionError("Path outside workspace")

        existed = target.exists() and target.is_file()
        prev = target.read_text(encoding="utf-8") if existed else None
        cp_id = str(uuid.uuid4())[:8]
        cp = Checkpoint(
            checkpoint_id=cp_id,
            path=proposal.path,
            existed=existed,
            previous_content=prev,
        )
        self._checkpoints[cp_id] = cp

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(proposal.new_content, encoding="utf-8")
        proposal.status = "approved"
        return cp

    def reject_proposal(self, change_id: str) -> FileChangeProposal:
        proposal = self._proposals.get(change_id)
        if not proposal:
            raise KeyError(f"Proposal {change_id} not found")
        proposal.status = "rejected"
        return proposal

    def rollback(self, root: Path, checkpoint_id: str) -> str:
        cp = self._checkpoints.get(checkpoint_id)
        if not cp:
            raise KeyError(f"Checkpoint {checkpoint_id} not found")
        target = (root / cp.path).resolve()
        if not target.is_relative_to(root):
            raise PermissionError("Path outside workspace")

        if cp.existed and cp.previous_content is not None:
            target.write_text(cp.previous_content, encoding="utf-8")
        elif not cp.existed and target.exists():
            target.unlink()
        return cp.path


checkpoint_manager = CheckpointManager()
