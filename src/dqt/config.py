"""Central configuration for the Data Quality Toolkit.

Keeping paths, limits and score weights in one place avoids drift between the
library, the CLI and the Streamlit interface.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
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

# A frozen build keeps a stable project root for compatibility, but data and
# reports default to per-user directories. Source/editable runs keep the
# repository .data/reports layout.
def _source_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _exe_root() -> Path:
    return Path(sys.executable).resolve().parent


def detect_mode(package_file: str | Path | None = None) -> str:
    """Return source, conventional or portable for the current install.

    Detection is based on the frozen flag and the module location, not on cwd.
    """

    if getattr(sys, "frozen", False):
        return "portable"
    path = Path(package_file or __file__).resolve()
    parts = path.parts
    if "site-packages" in parts or "dist-packages" in parts:
        return "conventional"
    return "source"


def _default_user_data_dir(base: Path) -> Path:
    if os.name == "nt":
        local = os.getenv("LOCALAPPDATA")
        root = Path(local).expanduser() if local else base / "AppData" / "Local"
        return root / "DQT"
    if sys.platform == "darwin":
        return base / "Library" / "Application Support" / "DQT"
    xdg_data_home = os.getenv("XDG_DATA_HOME")
    return (
        Path(xdg_data_home).expanduser()
        if xdg_data_home
        else base / ".local" / "share" / "dqt"
    )


def _default_user_reports_dir(base: Path) -> Path:
    return _default_user_data_dir(base) / "reports"


def _resolve_path(value: str | Path, base: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else base / path


def resolve_paths(
    *,
    mode: str | None = None,
    project_root: str | Path | None = None,
    data_dir: str | Path | None = None,
    reports_dir: str | Path | None = None,
    base_dir: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> "StoragePaths":
    """Resolve storage paths without creating directories or writing files.

    Precedence: explicit arguments > environment > mode defaults.
    Relative explicit/environment paths resolve against a stable base: the
    project root for source/editable, or base_dir/home for conventional/portable.
    """

    selected_mode = mode or detect_mode()
    if selected_mode not in {"source", "conventional", "portable"}:
        raise ValueError(f"Modalidad de almacenamiento no válida: {selected_mode}")

    variables = os.environ if env is None else env
    resolved_project_root = (
        Path(project_root).expanduser()
        if project_root is not None
        else (_exe_root() if selected_mode == "portable" else _source_root())
    )

    if base_dir is not None:
        relative_base = Path(base_dir).expanduser()
    else:
        relative_base = resolved_project_root if selected_mode == "source" else Path.home()

    env_data = variables.get("DQT_DATA_DIR")
    env_reports = variables.get("DQT_REPORTS_DIR")
    env_data_path = (
        _resolve_path(env_data, relative_base)
        if env_data not in (None, "")
        else None
    )
    env_reports_path = (
        _resolve_path(env_reports, relative_base)
        if env_reports not in (None, "")
        else None
    )

    if data_dir is not None:
        resolved_data = _resolve_path(data_dir, relative_base)
    elif env_data_path is not None:
        resolved_data = env_data_path
    elif selected_mode == "source":
        resolved_data = resolved_project_root / ".data"
    else:
        resolved_data = _default_user_data_dir(relative_base)

    if reports_dir is not None:
        resolved_reports = _resolve_path(reports_dir, relative_base)
    elif env_reports_path is not None:
        resolved_reports = env_reports_path
    elif selected_mode == "source":
        resolved_reports = resolved_project_root / "reports"
    else:
        resolved_reports = resolved_data / "reports"

    return StoragePaths(
        mode=selected_mode,
        project_root=resolved_project_root,
        data_dir=resolved_data,
        reports_dir=resolved_reports,
        history_db=resolved_data / "history.db",
    )


@dataclass(frozen=True)
class StoragePaths:
    mode: str
    project_root: Path
    data_dir: Path
    reports_dir: Path
    history_db: Path


_PATHS = resolve_paths()

PROJECT_ROOT = _PATHS.project_root
DATA_DIR = _PATHS.data_dir
REPORTS_DIR = _PATHS.reports_dir
HISTORY_DB = _PATHS.history_db

# Q = 100 * (1 - 0.25N - 0.30D - 0.35T - 0.10C)
# Invalid/corrupt values (T) penalize more than honest missing values (N),
# so coercing corrupt text to null improves validity instead of hurting score.
SCORE_WEIGHTS = {
    "missing": 0.25,
    "duplicates": 0.30,
    "invalid_type": 0.35,
    "consistency": 0.10,
}

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


@dataclass(frozen=True)
class AnalysisConfig:
    """Runtime limits for a single analysis."""

    max_file_bytes: int = MAX_FILE_BYTES
    max_rows: int = MAX_ROWS