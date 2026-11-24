"""Unit tests for CSV dataset loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from supply_chain_kg.dataset import DatasetLoadError, load_dataset
from supply_chain_kg.validation import validate_dataset


def test_load_synthetic_dataset(data_dir: Path) -> None:
    dataset = load_dataset(data_dir)
    assert len(dataset.suppliers) == 4
    assert len(dataset.items) == 15
    assert len(dataset.orders) == 10
    assert len(dataset.incidents) == 3
    assert len(dataset.incident_facilities) == 4
    assert validate_dataset(dataset).ok


def test_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(DatasetLoadError):
        load_dataset(tmp_path / "missing")
