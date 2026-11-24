"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from supply_chain_kg.config import REPO_ROOT, Settings
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.models import Dataset

SYNTHETIC_DATA_DIR = REPO_ROOT / "data" / "synthetic"


@pytest.fixture
def data_dir() -> Path:
    return SYNTHETIC_DATA_DIR


@pytest.fixture
def dataset(data_dir: Path) -> Dataset:
    return load_dataset(data_dir)


@pytest.fixture(scope="session")
def neo4j_test_settings() -> Settings:
    """Settings for the isolated Neo4j test instance (docker compose profile: test)."""
    return Settings(
        NEO4J_URI="bolt://127.0.0.1:7688",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="changeme-test-password",
        NEO4J_DATABASE="neo4j",
        DATA_DIR=str(SYNTHETIC_DATA_DIR),
    )
