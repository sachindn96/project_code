import ast
from pathlib import Path
from pydantic import BaseModel


class CodeChunk(BaseModel):
    chunk_id: str
    file_path: str
    start_line: int
    end_line: int
    symbol: str | None = None
    content: str


def chunk_python_file(rel_path: str, text: str) -> list[CodeChunk]:
    """Extract top-level classes and functions from Python source using AST."""
    lines = text.splitlines()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return chunk_by_lines(rel_path, text)

    chunks: list[CodeChunk] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            end = node.end_lineno or start
            snippet = "\n".join(lines[start - 1 : end])
            chunks.append(
                CodeChunk(
                    chunk_id=f"{rel_path}:{start}-{end}",
                    file_path=rel_path,
                    start_line=start,
                    end_line=end,
                    symbol=node.name,
                    content=snippet,
                )
            )
    return chunks or chunk_by_lines(rel_path, text)


def chunk_by_lines(rel_path: str, text: str, max_lines: int = 60, overlap: int = 10) -> list[CodeChunk]:
    """Fallback line-based chunker with overlap."""
    lines = text.splitlines()
    if not lines:
        return []
    chunks: list[CodeChunk] = []
    i = 0
    while i < len(lines):
        end = min(i + max_lines, len(lines))
        chunks.append(
            CodeChunk(
                chunk_id=f"{rel_path}:{i + 1}-{end}",
                file_path=rel_path,
                start_line=i + 1,
                end_line=end,
                content="\n".join(lines[i:end]),
            )
        )
        if end == len(lines):
            break
        i += max_lines - overlap
    return chunks


def chunk_file(root: Path, file_path: Path) -> list[CodeChunk]:
    """Chunk a source file into syntax-aware or line-bounded chunks."""
    rel = str(file_path.relative_to(root))
    try:
        text = file_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    if file_path.suffix == ".py":
        return chunk_python_file(rel, text)
    return chunk_by_lines(rel, text)
