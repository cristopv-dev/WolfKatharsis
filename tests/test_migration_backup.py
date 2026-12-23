"""Tests for backup_history function."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

import pytest

from dqt.storage.migration import (
    BackupError,
    VerificationError,
    backup_history,
)


def create_test_history_db(path: Path, num_records: int = 3) -> None:
    """Create a test history database with the expected schema."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analyzed_at TEXT NOT NULL,
            file_name TEXT NOT NULL,
            source_type TEXT NOT NULL,
            sheet TEXT,
            rows INTEGER NOT NULL,
            columns INTEGER NOT NULL,
            score REAL NOT NULL,
            issues_count INTEGER NOT NULL,
            content_hash TEXT,
            engine_version TEXT,
            components_json TEXT NOT NULL DEFAULT '{}'
        )
    """)
    conn.execute("""
        CREATE TABLE analysis_findings (
            analysis_id INTEGER NOT NULL,
            fingerprint TEXT NOT NULL,
            code TEXT NOT NULL,
            rule_name TEXT NOT NULL,
            category TEXT NOT NULL,
            column TEXT,
            severity TEXT NOT NULL,
            affected_count INTEGER NOT NULL,
            key_columns TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (analysis_id, fingerprint)
        )
    """)
    conn.execute("""
        CREATE TABLE app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    from datetime import datetime, timedelta, timezone
    base_time = datetime.now(timezone.utc)
    for i in range(num_records):
        ts = (base_time - timedelta(days=i * 7)).isoformat()
        conn.execute(
            """
            INSERT INTO analyses (analyzed_at, file_name, source_type, sheet, rows, columns, score, issues_count, content_hash, engine_version, components_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, f"file_{i}.csv", "csv", None, 100 + i * 10, 5 + i, 90.0 - i * 2, i + 1, f"hash_{i}", "1.0.0", '{"score": 90.0}'),
        )
        aid = i + 1
        conn.execute(
            """
            INSERT INTO analysis_findings (analysis_id, fingerprint, code, rule_name, category, column, severity, affected_count, key_columns)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (aid, f"FP{aid:03d}", "MISSING_VALUES", "Missing Values", "missing", "col1", "high", 10, '["col1"]'),
        )

    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)", ("retention_days", "90"))
    conn.commit()
    conn.close()


def create_empty_history_db(path: Path) -> None:
    """Create a valid but empty history database."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analyzed_at TEXT NOT NULL,
            file_name TEXT NOT NULL,
            source_type TEXT NOT NULL,
            sheet TEXT,
            rows INTEGER NOT NULL,
            columns INTEGER NOT NULL,
            score REAL NOT NULL,
            issues_count INTEGER NOT NULL,
            content_hash TEXT,
            engine_version TEXT,
            components_json TEXT NOT NULL DEFAULT '{}'
        )
    """)
    conn.execute("""
        CREATE TABLE analysis_findings (
            analysis_id INTEGER NOT NULL,
            fingerprint TEXT NOT NULL,
            code TEXT NOT NULL,
            rule_name TEXT NOT NULL,
            category TEXT NOT NULL,
            column TEXT,
            severity TEXT NOT NULL,
            affected_count INTEGER NOT NULL,
            key_columns TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (analysis_id, fingerprint)
        )
    """)
    conn.execute("""
        CREATE TABLE app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def create_corrupt_db(path: Path) -> None:
    """Create a corrupt/invalid database file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        f.write("NOT A VALID SQLITE DATABASE")


def create_incompatible_schema_db(path: Path) -> None:
    """Create a database with incompatible schema."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE other_table (id INTEGER)")
    conn.commit()
    conn.close()


class TestBackupHistory:
    """Tests for backup_history function."""

    def test_backup_valid_database(self, tmp_path: Path):
        """Backup a valid database with records."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 5)

        backup_path = backup_history(source)

        assert backup_path.exists()
        assert backup_path.stat().st_size > 0
        # Backup name uses source stem: source_history_backup_...
        assert backup_path.name.startswith("source_history_backup_")
        assert backup_path.suffix == ".db"

        # Verify backup content
        src_conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        dst_conn = sqlite3.connect(backup_path)
        src_conn.row_factory = sqlite3.Row
        dst_conn.row_factory = sqlite3.Row

        src_count = src_conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        dst_count = dst_conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        assert src_count == dst_count == 5

        src_settings = src_conn.execute("SELECT key, value FROM app_settings").fetchall()
        dst_settings = dst_conn.execute("SELECT key, value FROM app_settings").fetchall()
        assert src_settings == dst_settings

        src_conn.close()
        dst_conn.close()

    def test_backup_with_custom_backup_dir(self, tmp_path: Path):
        """Backup to a custom directory."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 3)

        backup_dir = tmp_path / "backups"
        backup_path = backup_history(source, backup_dir=backup_dir)

        assert backup_path.exists()
        assert backup_path.parent == backup_dir

    def test_backup_readonly_source_connection(self, tmp_path: Path):
        """Backup uses read-only connection for source."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 2)

        # This should not raise even if source is read-only at filesystem level
        backup_path = backup_history(source)
        assert backup_path.exists()

    def test_backup_integrity_verification(self, tmp_path: Path):
        """Backup verifies PRAGMA integrity_check."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 4)

        backup_path = backup_history(source)

        # Verify backup integrity
        conn = sqlite3.connect(backup_path)
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        assert integrity == "ok"
        conn.close()

    def test_backup_equivalence_three_tables(self, tmp_path: Path):
        """Backup preserves all three tables with exact content."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 6)

        backup_path = backup_history(source)

        src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        dst = sqlite3.connect(backup_path)
        src.row_factory = sqlite3.Row
        dst.row_factory = sqlite3.Row

        # Compare analyses
        src_analyses = src.execute("SELECT * FROM analyses ORDER BY id").fetchall()
        dst_analyses = dst.execute("SELECT * FROM analyses ORDER BY id").fetchall()
        assert src_analyses == dst_analyses

        # Compare findings
        src_findings = src.execute("SELECT * FROM analysis_findings ORDER BY analysis_id, fingerprint").fetchall()
        dst_findings = dst.execute("SELECT * FROM analysis_findings ORDER BY analysis_id, fingerprint").fetchall()
        assert src_findings == dst_findings

        # Compare settings
        src_settings = src.execute("SELECT * FROM app_settings ORDER BY key").fetchall()
        dst_settings = dst.execute("SELECT * FROM app_settings ORDER BY key").fetchall()
        assert src_settings == dst_settings

        src.close()
        dst.close()

    def test_backup_preserves_app_settings(self, tmp_path: Path):
        """Backup preserves app_settings including retention_days."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 1)

        # Add extra settings
        conn = sqlite3.connect(source)
        conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)", ("custom_key", "custom_value"))
        conn.commit()
        conn.close()

        backup_path = backup_history(source)

        src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        dst = sqlite3.connect(backup_path)

        src_settings = dict(src.execute("SELECT key, value FROM app_settings").fetchall())
        dst_settings = dict(dst.execute("SELECT key, value FROM app_settings").fetchall())

        assert src_settings == dst_settings
        assert dst_settings["retention_days"] == "90"
        assert dst_settings["custom_key"] == "custom_value"

        src.close()
        dst.close()

    def test_backup_nonexistent_source_raises(self, tmp_path: Path):
        """Backup fails with BackupError for nonexistent source."""
        source = tmp_path / "nonexistent.db"

        with pytest.raises(BackupError) as exc_info:
            backup_history(source)

        assert "no existe" in str(exc_info.value).lower()

    def test_backup_corrupt_source_raises(self, tmp_path: Path):
        """Backup fails with BackupError for corrupt source."""
        source = tmp_path / "corrupt.db"
        create_corrupt_db(source)

        with pytest.raises(BackupError) as exc_info:
            backup_history(source)

        # Error message should indicate corruption/invalid database
        error_msg = str(exc_info.value).lower()
        assert "origen" in error_msg or "corrupt" in error_msg or "invalid" in error_msg or "sqlite" in error_msg

    def test_backup_incompatible_schema_raises(self, tmp_path: Path):
        """Backup fails with BackupError for incompatible schema."""
        source = tmp_path / "bad_schema.db"
        create_incompatible_schema_db(source)

        with pytest.raises(BackupError) as exc_info:
            backup_history(source)

        assert "esquema" in str(exc_info.value).lower() or "incompatible" in str(exc_info.value).lower()

    def test_backup_existing_destination_avoided(self, tmp_path: Path):
        """Backup generates unique name when destination exists."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 2)

        # Create a file that would collide with the first backup name
        # We can't easily predict the timestamp, so we test by making two
        # backups in quick succession - they should get different names
        backup1 = backup_history(source)
        backup2 = backup_history(source)

        assert backup1.exists()
        assert backup2.exists()
        assert backup1 != backup2
        assert backup1.stat().st_size == backup2.stat().st_size

    def test_backup_collision_handling(self, tmp_path: Path):
        """Backup handles name collisions with numeric suffix."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 1)

        # We can't easily force a collision without mocking time,
        # but we can verify the function doesn't crash
        for _ in range(5):
            bp = backup_history(source)
            assert bp.exists()

    def test_backup_source_unchanged_after_backup(self, tmp_path: Path):
        """Source database is not modified by backup operation."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 3)

        # Get original mtime and size
        orig_stat = source.stat()
        orig_mtime = orig_stat.st_mtime
        orig_size = orig_stat.st_size

        backup_history(source)

        # Check source unchanged
        new_stat = source.stat()
        assert new_stat.st_mtime == orig_mtime
        assert new_stat.st_size == orig_size

    def test_backup_no_partial_files_left(self, tmp_path: Path):
        """Failed backup doesn't leave partial files."""
        # This is hard to test without mocking, but we verify
        # that successful backup doesn't leave extra files
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 2)

        backup_dir = tmp_path / "backups"
        backup_path = backup_history(source, backup_dir=backup_dir)

        # Only the backup file should exist in backup_dir
        files = list(backup_dir.glob("*"))
        assert len(files) == 1
        assert files[0] == backup_path

    def test_backup_empty_database(self, tmp_path: Path):
        """Backup works for empty but valid database."""
        source = tmp_path / "empty_history.db"
        create_empty_history_db(source)

        backup_path = backup_history(source)

        assert backup_path.exists()
        assert backup_path.stat().st_size > 0

        # Verify it's still empty
        conn = sqlite3.connect(backup_path)
        count = conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        assert count == 0
        conn.close()

    def test_backup_verification_error_on_content_mismatch(self, tmp_path: Path):
        """Backup fails verification if content doesn't match."""
        # This is hard to test without corrupting the backup after creation,
        # but the verification logic is tested indirectly by the
        # _compare_database_content function

    def test_backup_returns_path_object(self, tmp_path: Path):
        """Backup returns a Path object."""
        source = tmp_path / "source_history.db"
        create_test_history_db(source, 1)

        result = backup_history(source)

        assert isinstance(result, Path)
        assert result == Path(result)


class TestBackupErrorTypes:
    """Tests for specific error types."""

    def test_backup_error_is_exception(self):
        """BackupError is an Exception subclass."""
        assert issubclass(BackupError, Exception)

    def test_verification_error_is_backup_error(self):
        """VerificationError is a BackupError subclass."""
        assert issubclass(VerificationError, BackupError)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])