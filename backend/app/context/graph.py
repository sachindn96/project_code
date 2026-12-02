from pathlib import Path
import re
from pydantic import BaseModel, Field

from app.agents.scanner import IGNORED_DIRS

SYMBOL_PATTERNS: dict[str, list[str]] = {
    ".py": [r"^\s*(?:async\s+)?def\s+([a-zA-Z_]\w*)", r"^\s*class\s+([a-zA-Z_]\w*)"],
    ".ts": [r"^\s*(?:export\s+)?(?:async\s+)?function\s+([a-zA-Z_]\w*)", r"^\s*(?:export\s+)?(?:class|interface|type)\s+([a-zA-Z_]\w*)"],
    ".tsx": [r"^\s*(?:export\s+)?(?:async\s+)?function\s+([a-zA-Z_]\w*)", r"^\s*(?:export\s+)?(?:class|interface|type)\s+([a-zA-Z_]\w*)"],
    ".js": [r"^\s*(?:export\s+)?(?:async\s+)?function\s+([a-zA-Z_]\w*)", r"^\s*(?:export\s+)?class\s+([a-zA-Z_]\w*)"],
    ".go": [r"^\s*func\s+(?:\([^)]+\)\s+)?([a-zA-Z_]\w*)", r"^\s*type\s+([a-zA-Z_]\w*)\s+(?:struct|interface)"],
    ".rs": [r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([a-zA-Z_]\w*)", r"^\s*(?:pub\s+)?(?:struct|enum|trait)\s+([a-zA-Z_]\w*)"],
    ".java": [r"^\s*(?:public|private|protected)?\s*(?:static\s+)?(?:class|interface|enum)\s+([a-zA-Z_]\w*)"],
}

IMPORT_PATTERNS: dict[str, list[str]] = {
    ".py": [r"^\s*from\s+([\w.]+)\s+import", r"^\s*import\s+([\w.]+)"],
    ".ts": [r"^\s*import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]"],
    ".tsx": [r"^\s*import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]"],
    ".js": [r"^\s*import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]"],
    ".go": [r"^\s*\"([^\"]+)\""],
    ".rs": [r"^\s*use\s+([\w:]+)"],
    ".java": [r"^\s*import\s+([\w.]+);"],
}


class FileGraphNode(BaseModel):
    path: str
    symbols: list[str] = Field(default_factory=list)
    imports: list[str] = Field(default_factory=list)


class CodebaseGraph(BaseModel):
    files: dict[str, FileGraphNode] = Field(default_factory=dict)


def build_codebase_graph(root: Path) -> CodebaseGraph:
    """Build a multi-language symbol and import dependency graph for a project."""
    graph = CodebaseGraph()
    for path in root.rglob("*"):
        if any(part in IGNORED_DIRS for part in path.parts) or not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext not in SYMBOL_PATTERNS:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        rel = str(path.relative_to(root))
        symbols: list[str] = []
        imports: list[str] = []
        for line in text.splitlines():
            for pat in SYMBOL_PATTERNS[ext]:
                m = re.match(pat, line)
                if m:
                    symbols.append(m.group(1))
            for pat in IMPORT_PATTERNS.get(ext, []):
                m = re.match(pat, line)
                if m:
                    imports.append(m.group(1))

        graph.files[rel] = FileGraphNode(path=rel, symbols=symbols, imports=imports)
    return graph
