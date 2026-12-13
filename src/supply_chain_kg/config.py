"""Application configuration loaded from environment variables."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def portable_repo_path(path: Path | str) -> str:
    """Serialize a filesystem path without machine-specific repository prefixes."""
    candidate = Path(path)
    try:
        resolved = candidate.resolve()
    except OSError:
        resolved = candidate
    try:
        return resolved.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return candidate.as_posix()


class Settings(BaseSettings):
    """Runtime settings for Neo4j connectivity and dataset location."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    neo4j_uri: str = Field(default="bolt://127.0.0.1:7687", alias="NEO4J_URI")
    neo4j_user: str = Field(default="neo4j", alias="NEO4J_USER")
    neo4j_password: str = Field(default="changeme-dev-password", alias="NEO4J_PASSWORD")
    neo4j_database: str = Field(default="neo4j", alias="NEO4J_DATABASE")
    data_dir: Path = Field(default=REPO_ROOT / "data" / "synthetic", alias="DATA_DIR")
    max_traversal_depth: int = Field(default=10, alias="MAX_TRAVERSAL_DEPTH", ge=1, le=50)

    def resolve_data_dir(self) -> Path:
        """Resolve DATA_DIR relative to the repository root when not absolute."""
        if self.data_dir.is_absolute():
            return self.data_dir
        return (REPO_ROOT / self.data_dir).resolve()


def get_settings() -> Settings:
    """Load settings from the environment / .env file."""
    return Settings()
