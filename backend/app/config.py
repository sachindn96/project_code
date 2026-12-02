from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application configuration settings."""

    app_name: str = "Agentic AI Coding Desktop Backend"
    version: str = "0.1.0"
    db_path: Path = Path.home() / ".agentic-coder" / "app.db"
    command_timeout_seconds: int = 30
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "tauri://localhost",
    ]


settings = Settings()
