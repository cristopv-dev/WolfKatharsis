"""Focused tests for centralized storage-path resolution.

These tests use temporary directories and isolated env mappings; they do not
touch the real .data/history.db and do not create storage directories.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from dqt.config import (
    DATA_DIR,
    HISTORY_DB,
    PROJECT_ROOT,
    REPORTS_DIR,
    detect_mode,
    resolve_paths,
)


def _expected_user_data(base: Path) -> Path:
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


def test_source_defaults_keep_repo_layout(tmp_path: Path) -> None:
    paths = resolve_paths(mode="source", project_root=tmp_path)

    assert paths.mode == "source"
    assert paths.project_root == tmp_path
    assert paths.data_dir == tmp_path / ".data"
    assert paths.reports_dir == tmp_path / "reports"
    assert paths.history_db == tmp_path / ".data" / "history.db"


def test_conventional_and_portable_defaults_are_user_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = tmp_path / "localappdata"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    base = tmp_path / "base"

    for mode in ("conventional", "portable"):
        paths = resolve_paths(
            mode=mode,
            project_root=tmp_path / "exe",
            base_dir=base,
        )

        expected_data = _expected_user_data(base)
        assert paths.mode == mode
        assert paths.project_root == tmp_path / "exe"
        assert paths.data_dir == expected_data
        assert paths.reports_dir == expected_data / "reports"
        assert paths.history_db == expected_data / "history.db"
        assert paths.data_dir != (tmp_path / "exe" / ".data")


def test_environment_paths_override_defaults(tmp_path: Path) -> None:
    env = {
        "DQT_DATA_DIR": str(tmp_path / "env-data"),
        "DQT_REPORTS_DIR": str(tmp_path / "env-reports"),
    }

    paths = resolve_paths(mode="source", project_root=tmp_path, env=env)

    assert paths.data_dir == tmp_path / "env-data"
    assert paths.reports_dir == tmp_path / "env-reports"
    assert paths.history_db == tmp_path / "env-data" / "history.db"


def test_explicit_arguments_take_precedence_over_environment(
    tmp_path: Path,
) -> None:
    env = {
        "DQT_DATA_DIR": str(tmp_path / "env-data"),
        "DQT_REPORTS_DIR": str(tmp_path / "env-reports"),
    }

    paths = resolve_paths(
        mode="source",
        project_root=tmp_path,
        data_dir=tmp_path / "cli-data",
        reports_dir=tmp_path / "cli-reports",
        env=env,
    )

    assert paths.data_dir == tmp_path / "cli-data"
    assert paths.reports_dir == tmp_path / "cli-reports"


def test_tilde_expansion_uses_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    else:
        monkeypatch.setenv("HOME", str(home))

    paths = resolve_paths(
        mode="source",
        project_root=tmp_path,
        env={"DQT_DATA_DIR": "~/dqt-data"},
    )

    assert paths.data_dir == home / "dqt-data"


def test_relative_paths_use_stable_base_not_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other_cwd = tmp_path / "other-cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    paths = resolve_paths(
        mode="source",
        project_root=tmp_path,
        env={
            "DQT_DATA_DIR": "relative/data",
            "DQT_REPORTS_DIR": "relative/reports",
        },
    )

    assert paths.data_dir == tmp_path / "relative" / "data"
    assert paths.reports_dir == tmp_path / "relative" / "reports"


def test_defaults_do_not_depend_on_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other_cwd = tmp_path / "other-cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    paths = resolve_paths(mode="source", project_root=tmp_path)

    assert paths.data_dir == tmp_path / ".data"
    assert paths.reports_dir == tmp_path / "reports"


def test_resolution_does_not_create_directories(tmp_path: Path) -> None:
    paths = resolve_paths(
        mode="source",
        project_root=tmp_path / "project",
        data_dir=tmp_path / "new" / "data",
        reports_dir=tmp_path / "new" / "reports",
    )

    assert paths.data_dir == tmp_path / "new" / "data"
    assert paths.reports_dir == tmp_path / "new" / "reports"
    assert not (tmp_path / "new").exists()


def test_detect_mode_source_conventional_portable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert detect_mode(tmp_path / "src" / "dqt" / "config.py") == "source"
    assert detect_mode(tmp_path / "site-packages" / "dqt" / "config.py") == "conventional"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert detect_mode(tmp_path / "src" / "dqt" / "config.py") == "portable"


def test_invalid_mode_raises() -> None:
    with pytest.raises(ValueError):
        resolve_paths(mode="bogus")


def test_public_constants_remain_compatible() -> None:
    paths = resolve_paths()

    assert PROJECT_ROOT == paths.project_root
    assert DATA_DIR == paths.data_dir
    assert REPORTS_DIR == paths.reports_dir
    assert HISTORY_DB == paths.history_db
    assert HISTORY_DB == DATA_DIR / "history.db"