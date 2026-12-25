"""Dependency separation tests for the dqt package.

These tests are deterministic: they inspect pyproject metadata and use an import
blocker in isolated subprocesses, so they do not depend on whether Streamlit or
Altair happen to be installed in the current environment.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "dqt"

CORE_MODULES = (
    "dqt",
    "dqt.application",
    "dqt.audit",
    "dqt.contracts",
    "dqt.history",
    "dqt.incidents",
    "dqt.ingestion",
    "dqt.operations",
    "dqt.pipeline",
    "dqt.preview",
    "dqt.profiling",
    "dqt.reporting",
    "dqt.rules",
    "dqt.storage",
)

BLOCKER = """
import sys

class _BlockStreamlitAltair:
    def find_spec(self, fullname, path=None, target=None):
        if (
            fullname == "streamlit"
            or fullname.startswith("streamlit.")
            or fullname == "altair"
            or fullname.startswith("altair.")
        ):
            raise ImportError(f"blocked optional dependency: {fullname}")
        return None


sys.meta_path.insert(0, _BlockStreamlitAltair())
"""


def _load_pyproject() -> dict:
    import tomllib

    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)


def _run_blocked(code: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def _top_level_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_pyproject_separates_engine_and_app_dependencies() -> None:
    project = _load_pyproject()["project"]
    dependencies = project["dependencies"]

    assert "pandas>=2.2,<4" in dependencies
    assert "openpyxl>=3.1,<4" in dependencies
    assert not any(
        "streamlit" in dependency.lower() or "altair" in dependency.lower()
        for dependency in dependencies
    )

    extras = project["optional-dependencies"]
    assert "pytest>=8,<10" in extras["dev"]
    assert "pyinstaller>=6,<7" in extras["build"]
    assert "fastapi>=0.110,<1" in extras["web"]
    assert "uvicorn>=0.30,<1" in extras["web"]
    # Streamlit/Altair were retired with the legacy UI (P0.4.2); no extra may
    # reintroduce them while the engine must stay free of optional UI deps.
    assert "app" not in extras
    for extra_deps in extras.values():
        assert not any(
            "streamlit" in dependency.lower() or "altair" in dependency.lower()
            for dependency in extra_deps
        )

    # Entry point for CLI (added in P0.3.16, updated in P0.3.18.3)
    scripts = project.get("scripts", {})
    assert "dqt" in scripts
    assert scripts["dqt"] == "dqt.cli:main"

    find_config = _load_pyproject()["tool"]["setuptools"]["packages"]["find"]
    assert find_config.get("where") == ["src"]
    assert "include" not in find_config
    assert "exclude" not in find_config


def test_package_discovery_excludes_retired_ui_layer() -> None:
    from setuptools import find_packages

    packages = find_packages(where=str(ROOT / "src"))
    assert "dqt" in packages
    assert "dqt.ui" not in packages  # retired with the Streamlit app (P0.4.2)


def test_import_dqt_does_not_require_streamlit_or_altair() -> None:
    code = BLOCKER + """
import dqt
assert "streamlit" not in sys.modules
assert "altair" not in sys.modules
print("OK")
"""
    result = _run_blocked(code)
    assert result.returncode == 0, result.stderr


def test_core_modules_do_not_require_streamlit_or_altair() -> None:
    imports = "\n".join(
        f"importlib.import_module({module!r})" for module in CORE_MODULES
    )
    code = BLOCKER + f"""
import importlib, sys
{imports}
assert "streamlit" not in sys.modules
assert "altair" not in sys.modules
print("OK")
"""
    result = _run_blocked(code)
    assert result.returncode == 0, result.stderr


def test_core_modules_do_not_import_streamlit_or_altair_statically() -> None:
    core_files = [
        path
        for path in SRC.rglob("*.py")
        if path.relative_to(SRC).parts[0] != "ui"
    ]
    assert core_files

    for path in core_files:
        imports = _top_level_imports(path)
        assert "streamlit" not in imports, path
        assert "altair" not in imports, path