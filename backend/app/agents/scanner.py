from pathlib import Path
from pydantic import BaseModel

IGNORED_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache", "dist", "build"}

EXT_TO_LANG: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".java": "Java",
    ".cpp": "C++",
    ".c": "C",
    ".md": "Markdown",
    ".json": "JSON",
    ".toml": "TOML",
    ".yaml": "YAML",
    ".yml": "YAML",
}

CONFIG_FILES = {
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "Cargo.toml",
    "go.mod",
    "tsconfig.json",
    "Dockerfile",
    "docker-compose.yml",
}


class ProjectSummary(BaseModel):
    root: str
    total_files: int
    languages: dict[str, int]
    config_files: list[str]
    sample_files: list[str]


def scan_project(root_path: Path, max_sample_files: int = 50) -> ProjectSummary:
    """Scan a project directory and return languages, config files, and file list."""
    languages: dict[str, int] = {}
    config_files: list[str] = []
    sample_files: list[str] = []
    total_files = 0

    def _walk(directory: Path) -> None:
        nonlocal total_files
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
        except PermissionError:
            return
        for entry in entries:
            if entry.name in IGNORED_DIRS:
                continue
            if entry.is_dir():
                _walk(entry)
            elif entry.is_file():
                total_files += 1
                rel = str(entry.relative_to(root_path))
                if len(sample_files) < max_sample_files:
                    sample_files.append(rel)
                if entry.name in CONFIG_FILES:
                    config_files.append(rel)
                lang = EXT_TO_LANG.get(entry.suffix.lower())
                if lang:
                    languages[lang] = languages.get(lang, 0) + 1

    _walk(root_path)
    return ProjectSummary(
        root=str(root_path),
        total_files=total_files,
        languages=languages,
        config_files=config_files,
        sample_files=sample_files,
    )
