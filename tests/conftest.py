"""Shared pytest fixtures and helpers."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from dqt.application.analyze import analyze_dataset
from dqt.models import Dataset


@pytest.fixture
def analyze_frame():
    """Analyze an in-memory dataframe without touching the disk."""

    def _analyze(frame: pd.DataFrame, name: str = "test.csv"):
        return analyze_dataset(
            Dataset(frame=frame, source_type="csv", file_name=name, sheet=None)
        )

    return _analyze


@pytest.fixture
def clean_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": [1, 2, 3, 4],
            "name": ["Ana", "Luis", "Santi", "Iara"],
            "amount": [10.0, 20.0, 30.0, 40.0],
            "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"],
        }
    )


@pytest.fixture
def dirty_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": [1, 2, 3, 1],
            "name": ["Ana", "Luis", "Santi", "Ana"],
            "amount": ["10", "20", "30", "10"],
            "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-01"],
            "notes": [" a ", None, "c", " a "],
            "constant": ["x", "x", "x", "x"],
            "mixed": ["1", "2", "3", "abc"],
        }
    )