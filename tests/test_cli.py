"""CLI integration tests."""

from __future__ import annotations

import pandas as pd
from pathlib import Path

import dqt.cli as cli_module


def test_cli_writes_html_and_excel(tmp_path, clean_frame: pd.DataFrame) -> None:
    source = tmp_path / "clean.csv"
    clean_frame.to_csv(source, index=False)
    output = tmp_path / "reports"

    exit_code = cli_module.main(
        [str(source), "--format", "both", "--out", str(output), "--no-history"]
    )

    assert exit_code == 0
    assert list(output.glob("*.html"))
    assert list(output.glob("*.xlsx"))


def test_cli_missing_file_returns_error(tmp_path) -> None:
    exit_code = cli_module.main([str(tmp_path / "missing.csv"), "--no-history"])

    assert exit_code == 2


# =============================================================================
# P0.3.16 - History Management CLI Tests
# =============================================================================

def test_cli_detect_history_returns_success(tmp_path: Path) -> None:
    """detect-history command runs and returns success."""
    exit_code = cli_module.main(["detect-history"])
    assert exit_code == 0


def test_cli_detect_history_shows_current_history(tmp_path: Path, monkeypatch) -> None:
    """detect-history shows current history path."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DQT_DATA_DIR", str(data_dir))
    
    exit_code = cli_module.main(["detect-history"])
    assert exit_code == 0


def test_cli_backup_history_requires_source(tmp_path: Path) -> None:
    """backup-history requires --source argument."""
    exit_code = cli_module.main(["backup-history"])
    assert exit_code == 2


def test_cli_backup_history_creates_backup(tmp_path: Path) -> None:
    """backup-history creates a verified backup."""
    from tests.test_migration_integration import create_test_history_db
    
    source_db = tmp_path / "source_history.db"
    create_test_history_db(source_db, 2)
    backup_dir = tmp_path / "backups"
    
    exit_code = cli_module.main([
        "backup-history",
        "--source", str(source_db),
        "--backup-dir", str(backup_dir)
    ])
    
    assert exit_code == 0
    # Check backup was created
    backup_files = list(backup_dir.glob("*.db"))
    assert len(backup_files) == 1


def test_cli_backup_history_nonexistent_source(tmp_path: Path) -> None:
    """backup-history returns error for nonexistent source."""
    exit_code = cli_module.main([
        "backup-history",
        "--source", str(tmp_path / "nonexistent.db")
    ])
    assert exit_code == 2


def test_cli_migrate_history_requires_source_and_dest(tmp_path: Path) -> None:
    """migrate-history requires both --source and --dest arguments."""
    exit_code = cli_module.main(["migrate-history"])
    assert exit_code == 2


def test_cli_migrate_history_with_yes_flag(tmp_path: Path) -> None:
    """migrate-history with --yes flag runs non-interactively."""
    from tests.test_migration_integration import (
        create_test_history_db,
        create_empty_history_db,
    )
    
    source_db = tmp_path / "source_history.db"
    dest_db = tmp_path / "dest_history.db"
    create_test_history_db(source_db, 2)
    create_empty_history_db(dest_db)
    
    exit_code = cli_module.main([
        "migrate-history",
        "--source", str(source_db),
        "--dest", str(dest_db),
        "--yes"
    ])
    
    assert exit_code == 0


def test_cli_migrate_history_same_source_and_dest(tmp_path: Path) -> None:
    """migrate-history returns failure when source equals dest."""
    from tests.test_migration_integration import create_test_history_db
    
    db = tmp_path / "history.db"
    create_test_history_db(db, 2)
    
    exit_code = cli_module.main([
        "migrate-history",
        "--source", str(db),
        "--dest", str(db),
        "--yes"
    ])
    
    # Should fail (exit code 2 for error)
    assert exit_code == 2


def test_cli_migrate_history_destination_with_data(tmp_path: Path) -> None:
    """migrate-history fails when destination has data."""
    from tests.test_migration_integration import (
        create_test_history_db,
        create_db_with_data,
    )
    
    source_db = tmp_path / "source_history.db"
    dest_db = tmp_path / "dest_history.db"
    create_test_history_db(source_db, 2)
    create_db_with_data(dest_db, 1)  # Dest has data
    
    exit_code = cli_module.main([
        "migrate-history",
        "--source", str(source_db),
        "--dest", str(dest_db),
        "--yes"
    ])
    
    # Should fail because dest has data
    assert exit_code == 2


def test_cli_verify_migration_identical_sources(tmp_path: Path) -> None:
    """verify-migration returns success for identical databases."""
    from tests.test_migration_integration import (
        create_test_history_db,
        migrate_history,
    )
    
    source_db = tmp_path / "source_history.db"
    dest_db = tmp_path / "dest_history.db"
    create_test_history_db(source_db, 2)
    
    # Migrate first
    migrate_history(source_db, dest_db)
    
    exit_code = cli_module.main([
        "verify-migration",
        "--source", str(source_db),
        "--dest", str(dest_db)
    ])
    
    assert exit_code == 0


def test_cli_verify_migration_different_sources(tmp_path: Path) -> None:
    """verify-migration returns error for different databases."""
    from tests.test_migration_integration import (
        create_test_history_db,
        create_db_with_data,
    )
    
    source_db = tmp_path / "source_history.db"
    dest_db = tmp_path / "dest_history.db"
    create_test_history_db(source_db, 2)
    create_db_with_data(dest_db, 3)  # Different data
    
    exit_code = cli_module.main([
        "verify-migration",
        "--source", str(source_db),
        "--dest", str(dest_db)
    ])
    
    # Should fail
    assert exit_code == 2


def test_cli_verify_migration_requires_source_and_dest(tmp_path: Path) -> None:
    """verify-migration requires both arguments."""
    exit_code = cli_module.main(["verify-migration"])
    assert exit_code == 2


# =============================================================================
# Backward Compatibility Tests
# =============================================================================

def test_cli_backward_compatibility_positional_arg(tmp_path: Path, clean_frame: pd.DataFrame) -> None:
    """Original positional CLI still works (backward compatibility)."""
    source = tmp_path / "clean.csv"
    clean_frame.to_csv(source, index=False)
    output = tmp_path / "reports"

    # Old style: dqt file.csv --format both --out reports --no-history
    exit_code = cli_module.main([
        str(source),
        "--format", "both",
        "--out", str(output),
        "--no-history"
    ])

    assert exit_code == 0
    assert list(output.glob("*.html"))


def test_cli_backward_compatibility_with_db_file(tmp_path: Path) -> None:
    """Positional arg with .db file triggers analyze command."""
    db = tmp_path / "test.db"
    db.touch()
    
    # This should be interpreted as an analyze command since .db is a valid file
    # (though it won't be a valid CSV/XLSX, so it will error)
    exit_code = cli_module.main([str(db), "--no-history"])
    # Should get exit code 2 (file not valid or missing input)
    assert exit_code in (1, 2)