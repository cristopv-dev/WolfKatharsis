"""Migration utilities for DQT history databases.

This module provides read-only detection of legacy history databases,
safe backup creation, and will be extended with migration functionality.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Mapping

from ..config import DATA_DIR, HISTORY_DB, PROJECT_ROOT, detect_mode


class BackupError(Exception):
    """Raised when backup creation or verification fails."""

    pass


class VerificationError(BackupError):
    """Raised when backup verification fails."""

    pass


class MigrationError(Exception):
    """Raised when migration fails."""

    pass


@dataclass(frozen=True)
class LegacyCandidate:
    """A potential legacy history database candidate."""

    path: Path
    source_type: str  # e.g., "source_legacy", "conventional_windows", etc.
    valid: bool
    reason: str | None = None
    record_count: int = 0
    findings_count: int = 0
    settings_count: int = 0
    last_analyzed_at: str | None = None
    mtime: float = 0.0
    size_bytes: int = 0


@dataclass(frozen=True)
class DetectionResult:
    """Result of legacy history detection."""

    candidates: tuple[LegacyCandidate, ...]
    current_history_path: Path


@dataclass(frozen=True)
class MigrationResult:
    """Result of a history migration operation."""

    success: bool
    source_path: Path
    dest_path: Path
    backup_path: Path | None
    records_migrated: int
    findings_migrated: int
    settings_migrated: int
    error: str | None = None


@dataclass(frozen=True)
class VerificationResult:
    """Result of verifying a migration."""

    success: bool
    source_path: Path
    dest_path: Path
    source_integrity: str
    dest_integrity: str
    schema_compatible: bool
    content_equivalent: bool
    analyses_match: bool
    findings_match: bool
    settings_match: bool
    ids_preserved: bool
    error: str | None = None


def _resolve_path(path: Path) -> Path:
    """Resolve path to its canonical form for deduplication."""
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path.absolute()


def _validate_candidate(
    path: Path,
    source_type: str,
    current_data_dir: Path,
    checked: set[Path],
) -> LegacyCandidate:
    """Validate a single candidate path, returning a LegacyCandidate."""
    real_path = _resolve_path(path)

    # Deduplication: skip if we've already checked this exact filesystem location
    if real_path in checked:
        return LegacyCandidate(
            path=path,
            source_type=source_type,
            valid=False,
            reason=f"duplicado (ya verificado como {real_path})",
        )
    checked.add(real_path)

    # Skip if it's the current active history location
    current_history = current_data_dir / "history.db"
    try:
        if _resolve_path(current_history) == real_path:
            return LegacyCandidate(
                path=path,
                source_type=source_type,
                valid=False,
                reason="es la ubicación actual del historial",
            )
    except (OSError, RuntimeError):
        pass

    # Check existence
    if not path.exists():
        return LegacyCandidate(
            path=path,
            source_type=source_type,
            valid=False,
            reason="no existe",
        )

    # Get file stats
    try:
        stat = path.stat()
        mtime = stat.st_mtime
        size_bytes = stat.st_size
    except OSError as e:
        return LegacyCandidate(
            path=path,
            source_type=source_type,
            valid=False,
            reason=f"error de acceso: {e}",
            mtime=0.0,
            size_bytes=0,
        )

    # Open in read-only mode and validate
    try:
        # Use URI mode for read-only connection
        uri = f"file:{path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row

        # Check integrity
        integrity_row = conn.execute("PRAGMA integrity_check").fetchone()
        integrity = integrity_row[0] if integrity_row else "unknown"
        if integrity != "ok":
            conn.close()
            return LegacyCandidate(
                path=path,
                source_type=source_type,
                valid=False,
                reason=f"integrity_check: {integrity}",
                mtime=mtime,
                size_bytes=size_bytes,
            )

        # Check for expected tables
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        required_tables = {"analyses", "analysis_findings", "app_settings"}
        missing = required_tables - tables
        if missing:
            conn.close()
            return LegacyCandidate(
                path=path,
                source_type=source_type,
                valid=False,
                reason=f"tablas faltantes: {', '.join(sorted(missing))}",
                mtime=mtime,
                size_bytes=size_bytes,
            )

        # Count records
        analyses_count = conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        findings_count = conn.execute(
            "SELECT COUNT(*) FROM analysis_findings"
        ).fetchone()[0]
        settings_count = conn.execute(
            "SELECT COUNT(*) FROM app_settings"
        ).fetchone()[0]

        # Get last analysis timestamp if available
        last_analyzed = None
        if analyses_count > 0:
            row = conn.execute(
                "SELECT analyzed_at FROM analyses ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row:
                last_analyzed = str(row["analyzed_at"])

        conn.close()

        # Valid candidate: has required schema and integrity
        # Note: we don't reject empty databases here - they're valid but not migratable
        return LegacyCandidate(
            path=path,
            source_type=source_type,
            valid=True,
            reason=None,
            record_count=analyses_count,
            findings_count=findings_count,
            settings_count=settings_count,
            last_analyzed_at=last_analyzed,
            mtime=mtime,
            size_bytes=size_bytes,
        )

    except sqlite3.DatabaseError as e:
        return LegacyCandidate(
            path=path,
            source_type=source_type,
            valid=False,
            reason=f"error SQLite: {e}",
            mtime=mtime,
            size_bytes=size_bytes,
        )
    except OSError as e:
        return LegacyCandidate(
            path=path,
            source_type=source_type,
            valid=False,
            reason=f"error de E/S: {e}",
            mtime=mtime,
            size_bytes=size_bytes,
        )
    except Exception as e:
        return LegacyCandidate(
            path=path,
            source_type=source_type,
            valid=False,
            reason=f"error inesperado: {e}",
            mtime=mtime,
            size_bytes=size_bytes,
        )


def detect_legacy_histories(
    current_data_dir: Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> DetectionResult:
    """
    Detect legacy DQT history databases in known historical locations.

    This is a read-only operation that does not modify any storage.

    Args:
        current_data_dir: Current data directory (defaults to DATA_DIR from config).
        env: Optional environment mapping for testing (defaults to os.environ).

    Returns:
        DetectionResult with all candidates and the current history path.
    """
    if current_data_dir is None:
        current_data_dir = DATA_DIR

    # Use provided env or os.environ
    variables = os.environ if env is None else env

    checked: set[Path] = set()
    candidates: list[LegacyCandidate] = []

    # 1. Source/editable legacy: <project_root>/.data/history.db
    # Based on config.py: source mode uses project_root / ".data"
    project_root = PROJECT_ROOT
    legacy_source = project_root / ".data" / "history.db"
    candidates.append(
        _validate_candidate(legacy_source, "source_legacy", current_data_dir, checked)
    )

    # 2. Portable legacy: check if frozen and use exe directory
    # Historical portable behavior: data next to executable
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        legacy_portable = exe_dir / "history.db"
        candidates.append(
            _validate_candidate(
                legacy_portable, "portable_legacy", current_data_dir, checked
            )
        )
        # Also check exe_dir/.data/history.db (some portable builds)
        legacy_portable_data = exe_dir / ".data" / "history.db"
        candidates.append(
            _validate_candidate(
                legacy_portable_data, "portable_legacy", current_data_dir, checked
            )
        )

    # 3. Conventional Windows: %LOCALAPPDATA%\DQT\history.db
    if os.name == "nt":
        local = variables.get("LOCALAPPDATA")
        if local:
            legacy_conv_win = Path(local).expanduser() / "DQT" / "history.db"
            candidates.append(
                _validate_candidate(
                    legacy_conv_win, "conventional_windows", current_data_dir, checked
                )
            )

    # 4. Conventional Linux: ~/.local/share/dqt/history.db or $XDG_DATA_HOME/dqt/history.db
    if sys.platform != "win32":
        xdg = variables.get("XDG_DATA_HOME")
        if xdg:
            legacy_conv_lin = Path(xdg).expanduser() / "dqt" / "history.db"
        else:
            legacy_conv_lin = Path.home() / ".local" / "share" / "dqt" / "history.db"
        candidates.append(
            _validate_candidate(
                legacy_conv_lin, "conventional_linux", current_data_dir, checked
            )
        )

    # 5. Conventional macOS: ~/Library/Application Support/DQT/history.db
    if sys.platform == "darwin":
        legacy_conv_mac = (
            Path.home() / "Library" / "Application Support" / "DQT" / "history.db"
        )
        candidates.append(
            _validate_candidate(
                legacy_conv_mac, "conventional_macos", current_data_dir, checked
            )
        )

    # 6. Previous DQT_DATA_DIR from environment (if different from current)
    # Only check if explicitly set and different from current
    old_data_dir = variables.get("DQT_DATA_DIR")
    if old_data_dir:
        old_path = Path(old_data_dir).expanduser() / "history.db"
        try:
            if _resolve_path(old_path) != _resolve_path(
                current_data_dir / "history.db"
            ):
                candidates.append(
                    _validate_candidate(
                        old_path, "env_legacy", current_data_dir, checked
                    )
                )
        except (OSError, RuntimeError):
            # If resolution fails, still check it
            candidates.append(
                _validate_candidate(
                    old_path, "env_legacy", current_data_dir, checked
                )
            )

    # Sort: valid first, then by record count (desc), then by mtime (desc)
    candidates.sort(
        key=lambda c: (not c.valid, -c.record_count, -c.mtime)
    )

    return DetectionResult(
        candidates=tuple(candidates),
        current_history_path=current_data_dir / "history.db",
    )


def is_migratable(candidate: LegacyCandidate) -> bool:
    """
    Check if a candidate is suitable for migration.

    A candidate is migratable if:
    - It's valid (integrity OK, schema compatible)
    - It has at least one analysis record
    """
    return candidate.valid and candidate.record_count > 0


def _generate_unique_backup_path(source_path: Path, backup_dir: Path | None) -> Path:
    """Generate a unique backup file path, avoiding collisions."""
    target_dir = backup_dir if backup_dir is not None else source_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    base_name = source_path.stem  # e.g., "history"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = 0

    while True:
        if suffix == 0:
            candidate = target_dir / f"{base_name}_backup_{timestamp}.db"
        else:
            candidate = target_dir / f"{base_name}_backup_{timestamp}_{suffix}.db"

        if not candidate.exists():
            return candidate
        suffix += 1

        # Safety limit to prevent infinite loop
        if suffix > 1000:
            raise BackupError("No se pudo generar un nombre único para el backup")


def _verify_database_schema(conn: sqlite3.Connection) -> bool:
    """Verify that the database has the expected DQT history schema."""
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    required_tables = {"analyses", "analysis_findings", "app_settings"}
    return required_tables.issubset(tables)


def _compare_database_content(
    src_conn: sqlite3.Connection,
    dst_conn: sqlite3.Connection,
) -> bool:
    """Compare the logical content of two databases for equivalence."""

    # Compare analyses
    src_analyses = list(
        src_conn.execute(
            "SELECT id, analyzed_at, file_name, source_type, sheet, rows, columns, "
            "score, issues_count, content_hash, engine_version, components_json "
            "FROM analyses ORDER BY id"
        ).fetchall()
    )
    dst_analyses = list(
        dst_conn.execute(
            "SELECT id, analyzed_at, file_name, source_type, sheet, rows, columns, "
            "score, issues_count, content_hash, engine_version, components_json "
            "FROM analyses ORDER BY id"
        ).fetchall()
    )
    if src_analyses != dst_analyses:
        return False

    # Compare analysis_findings
    src_findings = list(
        src_conn.execute(
            "SELECT analysis_id, fingerprint, code, rule_name, category, column, "
            "severity, affected_count, key_columns "
            "FROM analysis_findings ORDER BY analysis_id, fingerprint"
        ).fetchall()
    )
    dst_findings = list(
        dst_conn.execute(
            "SELECT analysis_id, fingerprint, code, rule_name, category, column, "
            "severity, affected_count, key_columns "
            "FROM analysis_findings ORDER BY analysis_id, fingerprint"
        ).fetchall()
    )
    if src_findings != dst_findings:
        return False

    # Compare app_settings
    src_settings = list(
        src_conn.execute(
            "SELECT key, value FROM app_settings ORDER BY key"
        ).fetchall()
    )
    dst_settings = list(
        dst_conn.execute(
            "SELECT key, value FROM app_settings ORDER BY key"
        ).fetchall()
    )
    if src_settings != dst_settings:
        return False

    return True


def backup_history(
    source_path: Path,
    backup_dir: Path | None = None,
) -> Path:
    """
    Create a safe, verified backup of a DQT history database.

    This function:
    - Validates the source exists and has a compatible schema
    - Opens the source in read-only mode
    - Verifies integrity with PRAGMA integrity_check
    - Creates a backup using VACUUM INTO (primary) or Connection.backup() (fallback)
    - Verifies the backup integrity and content equivalence
    - Returns the path to the verified backup

    Args:
        source_path: Path to the history database to back up.
        backup_dir: Optional directory for the backup (defaults to source parent).

    Returns:
        Path to the verified backup file.

    Raises:
        BackupError: If backup creation or verification fails.
    """
    source_path = Path(source_path)

    # Validate source exists
    if not source_path.exists():
        raise BackupError(f"Origen no existe: {source_path}")

    if not source_path.is_file():
        raise BackupError(f"Origen no es un archivo: {source_path}")

    # Open source in read-only mode and validate
    src_uri = f"file:{source_path}?mode=ro"
    src_conn = sqlite3.connect(src_uri, uri=True)
    src_conn.row_factory = sqlite3.Row

    try:
        # Verify source integrity - this will fail for corrupt databases
        try:
            integrity_row = src_conn.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError as e:
            raise BackupError(f"Origen: no se pudo verificar (corrupto o inválido): {e}") from e

        integrity = integrity_row[0] if integrity_row else "unknown"
        if integrity != "ok":
            raise BackupError(f"Origen: integrity_check falló: {integrity}")

        # Verify source schema
        if not _verify_database_schema(src_conn):
            raise BackupError("Origen: esquema incompatible (faltan tablas requeridas)")

        # Generate unique backup path
        backup_path = _generate_unique_backup_path(source_path, backup_dir)

        # Attempt VACUUM INTO (primary mechanism)
        vacuum_succeeded = False
        try:
            # VACUUM INTO requires the destination to not exist
            src_conn.execute(f"VACUUM INTO '{backup_path}'")
            vacuum_succeeded = True
        except sqlite3.OperationalError as e:
            # VACUUM INTO not available (SQLite < 3.31) or other error
            if "VACUUM INTO" in str(e) or "output file already exists" in str(e):
                vacuum_succeeded = False
            else:
                raise BackupError(f"VACUUM INTO falló: {e}") from e

        # Fallback: Connection.backup() if VACUUM INTO failed
        if not vacuum_succeeded:
            # Ensure destination doesn't exist (Connection.backup overwrites)
            if backup_path.exists():
                backup_path.unlink()

            dst_conn = sqlite3.connect(backup_path)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()

        # Verify backup exists and has content
        if not backup_path.exists():
            raise BackupError("Backup no fue creado")

        if backup_path.stat().st_size == 0:
            raise BackupError("Backup creado pero está vacío")

        # Open backup and verify
        dst_conn = sqlite3.connect(backup_path)
        dst_conn.row_factory = sqlite3.Row
        try:
            # Verify backup integrity
            integrity_row = dst_conn.execute("PRAGMA integrity_check").fetchone()
            integrity = integrity_row[0] if integrity_row else "unknown"
            if integrity != "ok":
                raise VerificationError(f"Backup: integrity_check falló: {integrity}")

            # Verify backup schema
            if not _verify_database_schema(dst_conn):
                raise VerificationError("Backup: esquema incompatible")

            # Compare content for equivalence
            if not _compare_database_content(src_conn, dst_conn):
                raise VerificationError("Backup: contenido no coincide con el origen")

        finally:
            dst_conn.close()

        return backup_path

    finally:
        src_conn.close()


def _open_readonly_db(path: Path) -> sqlite3.Connection:
    """Open a database in read-only mode with row factory."""
    if not path.exists():
        raise sqlite3.DatabaseError(f"Database file does not exist: {path}")
    uri = f"file:{path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _validate_source_db(path: Path) -> sqlite3.Connection:
    """
    Open and validate source database.
    Returns read-only connection if valid, raises MigrationError otherwise.
    """
    if not path.exists():
        raise MigrationError(f"Origen no existe: {path}")
    if not path.is_file():
        raise MigrationError(f"Origen no es un archivo: {path}")

    src_conn = _open_readonly_db(path)

    try:
        # Verify source integrity
        try:
            integrity_row = src_conn.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError as e:
            src_conn.close()
            raise MigrationError(f"Origen: no se pudo verificar (corrupto o inválido): {e}") from e

        integrity = integrity_row[0] if integrity_row else "unknown"
        if integrity != "ok":
            src_conn.close()
            raise MigrationError(f"Origen: integrity_check falló: {integrity}")

        # Verify source schema
        if not _verify_database_schema(src_conn):
            src_conn.close()
            raise MigrationError("Origen: esquema incompatible (faltan tablas requeridas)")

        return src_conn

    except MigrationError:
        raise
    except Exception as e:
        src_conn.close()
        raise MigrationError(f"Error validando origen: {e}") from e


def _check_destination_empty(dest_path: Path) -> int:
    """
    Check if destination exists and has data in ANY of the three tables.
    Returns number of records across all tables (0 = empty, >0 = occupied, -1 = invalid).
    """
    if not dest_path.exists():
        return 0

    try:
        dst_conn = sqlite3.connect(dest_path)
        dst_conn.row_factory = sqlite3.Row
        
        # Check all three tables
        analyses_count = dst_conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        findings_count = dst_conn.execute("SELECT COUNT(*) FROM analysis_findings").fetchone()[0]
        settings_count = dst_conn.execute("SELECT COUNT(*) FROM app_settings").fetchone()[0]
        
        dst_conn.close()
        
        total = analyses_count + findings_count + settings_count
        return total
    except sqlite3.DatabaseError:
        # Destination exists but is not a valid SQLite DB or schema mismatch
        return -1


def _create_destination_schema(conn: sqlite3.Connection) -> None:
    """Create the DQT history schema in a new database."""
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
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_analysis_findings_analysis
        ON analysis_findings(analysis_id)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_analyses_analyzed_at
        ON analyses(analyzed_at)
    """)


def _migrate_data_transactional(
    src_conn: sqlite3.Connection,
    dst_conn: sqlite3.Connection,
) -> tuple[int, int, int]:
    """
    Migrate data from source to destination within an EXISTING transaction.
    
    This function assumes a transaction is already started by the caller.
    The caller is responsible for committing or rolling back.
    
    Returns (analyses_count, findings_count, settings_count).
    Raises MigrationError on any conflict or failure.
    """
    # NOTE: Transaction should already be started by caller

    try:
        # Migrate analyses - check for ID conflicts
        src_analyses = list(
            src_conn.execute(
                "SELECT id, analyzed_at, file_name, source_type, sheet, rows, columns, "
                "score, issues_count, content_hash, engine_version, components_json "
                "FROM analyses ORDER BY id"
            ).fetchall()
        )

        for row in src_analyses:
            # Check if ID already exists in destination
            existing = dst_conn.execute(
                "SELECT 1 FROM analyses WHERE id = ?", (row["id"],)
            ).fetchone()
            if existing:
                raise MigrationError(
                    f"Conflicto de ID en analyses: id={row['id']} ya existe en destino"
                )

            dst_conn.execute(
                """INSERT INTO analyses
                (id, analyzed_at, file_name, source_type, sheet, rows, columns,
                 score, issues_count, content_hash, engine_version, components_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                tuple(row),
            )

        analyses_count = len(src_analyses)

        # Migrate analysis_findings - check for PK conflicts
        src_findings = list(
            src_conn.execute(
                "SELECT analysis_id, fingerprint, code, rule_name, category, column, "
                "severity, affected_count, key_columns "
                "FROM analysis_findings ORDER BY analysis_id, fingerprint"
            ).fetchall()
        )

        for row in src_findings:
            existing = dst_conn.execute(
                "SELECT 1 FROM analysis_findings WHERE analysis_id = ? AND fingerprint = ?",
                (row["analysis_id"], row["fingerprint"]),
            ).fetchone()
            if existing:
                raise MigrationError(
                    f"Conflicto de PK en analysis_findings: "
                    f"analysis_id={row['analysis_id']}, fingerprint={row['fingerprint']}"
                )

            dst_conn.execute(
                """INSERT INTO analysis_findings
                (analysis_id, fingerprint, code, rule_name, category, column,
                 severity, affected_count, key_columns)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                tuple(row),
            )

        findings_count = len(src_findings)

        # Migrate app_settings - check for key conflicts
        src_settings = list(
            src_conn.execute(
                "SELECT key, value FROM app_settings ORDER BY key"
            ).fetchall()
        )

        for row in src_settings:
            existing = dst_conn.execute(
                "SELECT 1 FROM app_settings WHERE key = ?", (row["key"],)
            ).fetchone()
            if existing:
                # For settings, we check if value is different
                existing_val = dst_conn.execute(
                    "SELECT value FROM app_settings WHERE key = ?", (row["key"],)
                ).fetchone()
                if existing_val and existing_val["value"] != row["value"]:
                    raise MigrationError(
                        f"Conflicto en app_settings: key={row['key']} "
                        f"tiene valor diferente en destino"
                    )
                # If same value, skip (idempotent for identical settings)
                # We do NOT insert, since it's already there with the same value
            else:
                # Only insert if key doesn't exist
                dst_conn.execute(
                    "INSERT INTO app_settings (key, value) VALUES (?, ?)",
                    tuple(row),
                )

        settings_count = len(src_settings)

        # Note: We do NOT commit here. The caller must verify and commit.
        # If verification fails, the caller will rollback.

        return analyses_count, findings_count, settings_count

    except MigrationError:
        # Don't rollback here - let caller handle it
        raise
    except Exception as e:
        # Don't rollback here - let caller handle it
        raise MigrationError(f"Error durante migración transaccional: {e}") from e


def migrate_history(
    source_path: Path,
    dest_path: Path,
    *,
    backup_dir: Path | None = None,
) -> MigrationResult:
    """
    Migrate a DQT history database from source to destination.

    This function:
    - Validates source and destination
    - Creates a verified backup of the source
    - Migrates data transactionally with conflict detection
    - Verifies the migration result
    - Returns detailed result

    Args:
        source_path: Path to the source history database.
        dest_path: Path to the destination history database.
        backup_dir: Optional directory for the backup (defaults to source parent).

    Returns:
        MigrationResult with migration details.

    Raises:
        MigrationError: If migration fails at any stage.
    """
    source_path = Path(source_path)
    dest_path = Path(dest_path)

    # Check for source/destination equivalence
    try:
        if _resolve_path(source_path) == _resolve_path(dest_path):
            return MigrationResult(
                success=False,
                source_path=source_path,
                dest_path=dest_path,
                backup_path=None,
                records_migrated=0,
                findings_migrated=0,
                settings_migrated=0,
                error="Origen y destino son la misma ubicación",
            )
    except (OSError, RuntimeError):
        pass  # If resolution fails, continue with migration

    # Validate and open source
    src_conn = _validate_source_db(source_path)

    try:
        # Check destination BEFORE creating any connection - check ALL THREE tables
        dest_exists = dest_path.exists()
        dest_total_count = _check_destination_empty(dest_path)
        
        if dest_total_count == -1:
            raise MigrationError("Destino existe pero no es una base SQLite válida o esquema incompatible")
        if dest_total_count > 0:
            raise MigrationError(f"Destino ya contiene {dest_total_count} registros - migración abortada")

        # Create backup of source (mandatory)
        backup_path = backup_history(source_path, backup_dir=backup_dir)

        # Prepare destination - create connection and schema as needed
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dst_conn = sqlite3.connect(dest_path)
        dst_conn.row_factory = sqlite3.Row

        try:
            # Create schema if destination is new
            if not dest_exists:
                _create_destination_schema(dst_conn)
                # Don't commit yet - we're in a transaction that will include migration
            elif dest_exists and dest_total_count == 0:
                # Destination exists but empty - verify schema
                if not _verify_database_schema(dst_conn):
                    raise MigrationError("Destino existe pero tiene esquema incompatible")

            # Start transaction for migration
            dst_conn.execute("BEGIN")
            
            try:
                # Perform transactional migration (no commit inside)
                analyses_count, findings_count, settings_count = _migrate_data_transactional(
                    src_conn, dst_conn
                )

                # Verify migration by comparing content WHILE STILL IN TRANSACTION
                if not _compare_database_content(src_conn, dst_conn):
                    dst_conn.rollback()
                    raise MigrationError("Verificación pre-commit falló: contenido no coincide")

                # Verification passed - NOW commit
                dst_conn.commit()

                return MigrationResult(
                    success=True,
                    source_path=source_path,
                    dest_path=dest_path,
                    backup_path=backup_path,
                    records_migrated=analyses_count,
                    findings_migrated=findings_count,
                    settings_migrated=settings_count,
                    error=None,
                )

            except MigrationError:
                # Rollback on any migration/verification error
                dst_conn.rollback()
                raise
            except Exception as e:
                dst_conn.rollback()
                raise MigrationError(f"Error durante migración: {e}") from e

        finally:
            dst_conn.close()

    finally:
        src_conn.close()


def verify_migration(
    source_path: Path,
    dest_path: Path,
) -> VerificationResult:
    """
    Verify that a migration was successful by comparing source and destination.

    Args:
        source_path: Path to the source history database.
        dest_path: Path to the destination history database.

    Returns:
        VerificationResult with detailed verification status.
    """
    source_path = Path(source_path)
    dest_path = Path(dest_path)

    # Initialize result fields
    src_integrity = "error"
    dst_integrity = "error"
    src_schema = False
    dst_schema = False
    schema_compatible = False
    content_equivalent = False
    analyses_match = False
    findings_match = False
    settings_match = False
    ids_preserved = False
    src_conn = None
    dst_conn = None

    try:
        # Open source database
        try:
            src_conn = _open_readonly_db(source_path)
            src_integrity = src_conn.execute("PRAGMA integrity_check").fetchone()[0]
            src_schema = _verify_database_schema(src_conn)
        except sqlite3.DatabaseError as e:
            src_integrity = f"error: {e}"
            src_schema = False
        except Exception as e:
            src_integrity = f"error: {e}"
            src_schema = False

        # Open destination database
        try:
            dst_conn = _open_readonly_db(dest_path)
            dst_integrity = dst_conn.execute("PRAGMA integrity_check").fetchone()[0]
            dst_schema = _verify_database_schema(dst_conn)
        except sqlite3.DatabaseError as e:
            dst_integrity = f"error: {e}"
            dst_schema = False
        except Exception as e:
            dst_integrity = f"error: {e}"
            dst_schema = False

        schema_compatible = src_schema and dst_schema

        # Compare content if both schemas are compatible
        if schema_compatible and src_conn and dst_conn:
            try:
                content_equivalent = _compare_database_content(src_conn, dst_conn)

                # Additional check: IDs preserved
                src_ids = [r[0] for r in src_conn.execute("SELECT id FROM analyses ORDER BY id").fetchall()]
                dst_ids = [r[0] for r in dst_conn.execute("SELECT id FROM analyses ORDER BY id").fetchall()]
                ids_preserved = src_ids == dst_ids

                # Individual table matches
                src_analyses = list(src_conn.execute(
                    "SELECT * FROM analyses ORDER BY id"
                ).fetchall())
                dst_analyses = list(dst_conn.execute(
                    "SELECT * FROM analyses ORDER BY id"
                ).fetchall())
                analyses_match = src_analyses == dst_analyses

                src_findings = list(src_conn.execute(
                    "SELECT * FROM analysis_findings ORDER BY analysis_id, fingerprint"
                ).fetchall())
                dst_findings = list(dst_conn.execute(
                    "SELECT * FROM analysis_findings ORDER BY analysis_id, fingerprint"
                ).fetchall())
                findings_match = src_findings == dst_findings

                src_settings = list(src_conn.execute(
                    "SELECT * FROM app_settings ORDER BY key"
                ).fetchall())
                dst_settings = list(dst_conn.execute(
                    "SELECT * FROM app_settings ORDER BY key"
                ).fetchall())
                settings_match = src_settings == dst_settings

            except Exception:
                content_equivalent = False

        success = (
            src_integrity == "ok"
            and dst_integrity == "ok"
            and schema_compatible
            and content_equivalent
        )

        return VerificationResult(
            success=success,
            source_path=source_path,
            dest_path=dest_path,
            source_integrity=src_integrity,
            dest_integrity=dst_integrity,
            schema_compatible=schema_compatible,
            content_equivalent=content_equivalent,
            analyses_match=analyses_match,
            findings_match=findings_match,
            settings_match=settings_match,
            ids_preserved=ids_preserved,
            error=None if success else "Verificación falló: ver detalles",
        )

    except Exception as e:
        return VerificationResult(
            success=False,
            source_path=source_path,
            dest_path=dest_path,
            source_integrity=src_integrity if src_integrity != "error" else f"error: {e}",
            dest_integrity=dst_integrity if dst_integrity != "error" else f"error: {e}",
            schema_compatible=False,
            content_equivalent=False,
            analyses_match=False,
            findings_match=False,
            settings_match=False,
            ids_preserved=False,
            error=f"Error en verificación: {e}",
        )
    finally:
        if src_conn:
            src_conn.close()
        if dst_conn:
            dst_conn.close()


__all__ = [
    "LegacyCandidate",
    "DetectionResult",
    "MigrationResult",
    "VerificationResult",
    "BackupError",
    "VerificationError",
    "MigrationError",
    "detect_legacy_histories",
    "is_migratable",
    "backup_history",
    "migrate_history",
    "verify_migration",
]