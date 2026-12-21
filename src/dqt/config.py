"""Central configuration for the Data Quality Toolkit.

Keeping paths, limits and score weights in one place avoids drift between the
library, the CLI and the Streamlit interface.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Data Quality Toolkit"
APP_VERSION = "1.0.0"
ENGINE_VERSION = "1.0.0"

SUPPORTED_EXTENSIONS = frozenset({".csv", ".xlsx"})

# Default 50 MiB per input file. Override with DQT_MAX_FILE_MB before starting
# the application or the CLI.
DEFAULT_MAX_FILE_MB = 50
MAX_FILE_MB = int(os.getenv("DQT_MAX_FILE_MB", str(DEFAULT_MAX_FILE_MB)))
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
MAX_ROWS = 1_000_000

# A frozen build writes reports/history next to the .exe so the portable
# copy keeps its own data. Source runs keep using the project root.
if getattr(sys, "frozen", False):
    PROJECT_ROOT = Path(sys.executable).resolve().parent
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / ".data"
REPORTS_DIR = PROJECT_ROOT / "reports"
HISTORY_DB = DATA_DIR / "history.db"

# Q = 100 * (1 - 0.4N - 0.3D - 0.2T - 0.1C)
SCORE_WEIGHTS = {
    "missing": 0.40,
    "duplicates": 0.30,
    "invalid_type": 0.20,
    "consistency": 0.10,
}

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


@dataclass(frozen=True)
class AnalysisConfig:
    """Runtime limits for a single analysis."""

    max_file_bytes: int = MAX_FILE_BYTES
    max_rows: int = MAX_ROWS