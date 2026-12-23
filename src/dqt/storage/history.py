"""Local SQLite history of analysis metadata and aggregated findings.

Only metadata and aggregates are stored: timestamp, file name, dimensions,
score, issue counts, a content hash and finding fingerprints. Original data,
cell values, row samples and row indices are never persisted.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ..config import HISTORY_DB
from ..errors import HistoryError
from ..models import Finding, QualityResult


@dataclass(frozen=True)
class HistoryFinding:
    """Aggregated finding metadata, without row values or row indices."""

    fingerprint: str
    code: str
    rule_name: str
    category: str
    column: str | None
    severity: str
    affected_count: int
    key_columns: tuple[str, ...]


@dataclass(frozen=True)
class HistoryRecord:
    id: int
    analyzed_at: str
    file_name: str
    source_type: str
    sheet: str | None
    rows: int
    columns: int
    score: float
    issues_count: int
    content_hash: str | None = None
    engine_version: str | None = None


@dataclass(frozen=True)
class HistoryAnalysis:
    """A history record plus its components and aggregated findings."""

    record: HistoryRecord
    components: dict[str, float]
    findings: tuple[HistoryFinding, ...]


DEFAULT_RETENTION_DAYS = 90
RETENTION_30_DAYS = 30
RETENTION_90_DAYS = 90
RETENTION_SETTING = "retention_days"


@dataclass(frozen=True)
class RetentionPruneResult:
    """Outcome of one retention cleanup, without storing data values."""

    retention_days: int | None
    cutoff: datetime | None
    deleted: int
    skipped_invalid: int
    ran_at: datetime

    @property
    def policy_label(self) -> str:
        if self.retention_days is None:
            return "Sin límite"
        return f"{self.retention_days} días"


def retention_days_from_label(label: str) -> int | None:
    """Map the UI retention labels to days; None means no automatic expiry."""

    normalized = label.strip().lower()
    if normalized in {"sin límite", "sin limite", "none", "infinito", "infinita"}:
        return None
    if normalized in {"30 días", "30 dias"}:
        return RETENTION_30_DAYS
    if normalized in {"90 días", "90 dias"}:
        return RETENTION_90_DAYS
    # Accept "30 days" / "30 dias" as a convenience without inventing policy values.
    if normalized.endswith(" days") or normalized.endswith(" dias"):
        try:
            days = int(normalized.split()[0])
        except ValueError as exc:
            raise HistoryError(f"Etiqueta de retención no reconocida: {label}") from exc
        if days <= 0:
            raise HistoryError(f"Etiqueta de retención no válida: {label}")
        return days
    raise HistoryError(f"Etiqueta de retención no reconocida: {label}")


def _parse_timestamp(raw: str | None) -> datetime | None:
    """Parse an ISO timestamp, returning None when it is not usable.

    Naive timestamps are intentionally rejected: guessing a timezone could
    delete records that are not actually expired.
    """

    if not raw:
        return None
    try:
        value = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    if value.tzinfo is None:
        return None
    return value


def finding_fingerprint(finding: Finding) -> str:
    """Return a stable issue key independent of row positions/counts.

    Row indices and affected counts intentionally do not participate: an issue
    that persists with a different number of rows should remain the same issue
    for comparison purposes.
    """

    payload = {
        "code": finding.code,
        "rule_name": finding.rule_name,
        "category": finding.category,
        "column": finding.column,
        "key_columns": list(finding.key_columns),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20].upper()


def _components_dict(result: QualityResult) -> dict[str, float]:
    components = result.components
    return {
        "missing_ratio": float(components.missing_ratio),
        "duplicate_ratio": float(components.duplicate_ratio),
        "invalid_type_ratio": float(components.invalid_type_ratio),
        "consistency_ratio": float(components.consistency_ratio),
        "missing_penalty": float(components.missing_penalty),
        "duplicate_penalty": float(components.duplicate_penalty),
        "invalid_type_penalty": float(components.invalid_type_penalty),
        "consistency_penalty": float(components.consistency_penalty),
        "score": float(components.score),
    }


def _components_from_json(raw: str | None) -> dict[str, float]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    if not isinstance(value, dict):
        return {}
    return {
        str(key): float(item)
        for key, item in value.items()
        if isinstance(item, (int, float))
    }


def _record_from_row(row: sqlite3.Row) -> HistoryRecord:
    return HistoryRecord(
        id=int(row["id"]),
        analyzed_at=str(row["analyzed_at"]),
        file_name=str(row["file_name"]),
        source_type=str(row["source_type"]),
        sheet=None if row["sheet"] is None else str(row["sheet"]),
        rows=int(row["rows"]),
        columns=int(row["columns"]),
        score=float(row["score"]),
        issues_count=int(row["issues_count"]),
        content_hash=None if row["content_hash"] is None else str(row["content_hash"]),
        engine_version=(
            None if row["engine_version"] is None else str(row["engine_version"])
        ),
    )


def _finding_from_row(row: sqlite3.Row) -> HistoryFinding:
    try:
        key_columns = tuple(json.loads(row["key_columns"] or "[]"))
    except (TypeError, json.JSONDecodeError):
        key_columns = ()
    if not isinstance(key_columns, list):
        key_columns = []
    return HistoryFinding(
        fingerprint=str(row["fingerprint"]),
        code=str(row["code"]),
        rule_name=str(row["rule_name"]),
        category=str(row["category"]),
        column=None if row["column"] is None else str(row["column"]),
        severity=str(row["severity"]),
        affected_count=int(row["affected_count"]),
        key_columns=tuple(str(item) for item in key_columns),
    )


class HistoryStore:
    """SQLite store for analysis metadata and aggregated findings."""

    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path is not None else Path(HISTORY_DB)
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with self._connection() as connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS analyses (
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
                    """
                )
                self._ensure_column(
                    connection, "analyses", "content_hash", "TEXT"
                )
                self._ensure_column(
                    connection, "analyses", "engine_version", "TEXT"
                )
                self._ensure_column(
                    connection,
                    "analyses",
                    "components_json",
                    "TEXT NOT NULL DEFAULT '{}'",
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS analysis_findings (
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
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_analysis_findings_analysis
                    ON analysis_findings(analysis_id)
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS app_settings (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_analyses_analyzed_at
                    ON analyses(analyzed_at)
                    """
                )
        except Exception as exc:
            raise HistoryError(f"No se pudo inicializar el historial: {exc}") from exc

    @staticmethod
    def _ensure_column(
        connection: sqlite3.Connection,
        table: str,
        column: str,
        ddl: str,
    ) -> None:
        existing = {
            str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")
        }
        if column not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def _connect(self) -> sqlite3.Connection:
        try:
            connection = sqlite3.connect(self.db_path)
        except sqlite3.Error as exc:
            raise HistoryError(
                f"No se pudo abrir la conexión al historial: {exc}"
            ) from exc
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def record(self, result: QualityResult) -> int:
        """Insert one analysis summary and its aggregated findings."""

        components_json = json.dumps(
            _components_dict(result),
            ensure_ascii=False,
            sort_keys=True,
            default=float,
        )
        try:
            with self._connection() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO analyses (
                        analyzed_at, file_name, source_type, sheet, rows,
                        columns, score, issues_count, content_hash,
                        engine_version, components_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        result.generated_at.isoformat(),
                        result.file_name,
                        result.source_type,
                        result.sheet,
                        result.rows,
                        result.columns,
                        float(result.components.score),
                        len(result.findings),
                        result.content_hash,
                        result.engine_version,
                        components_json,
                    ),
                )
                analysis_id = int(cursor.lastrowid if cursor.lastrowid is not None else 0)
                for finding in result.findings:
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO analysis_findings (
                            analysis_id, fingerprint, code, rule_name,
                            category, column, severity, affected_count,
                            key_columns
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            analysis_id,
                            finding_fingerprint(finding),
                            finding.code,
                            finding.rule_name,
                            finding.category,
                            finding.column,
                            finding.severity.value,
                            int(finding.affected_count),
                            json.dumps(list(finding.key_columns), ensure_ascii=False),
                        ),
                    )
                return analysis_id
        except Exception as exc:
            raise HistoryError(f"No se pudo guardar el historial: {exc}") from exc

    def get_retention_days(self) -> int | None:
        """Return the persisted retention policy, defaulting to 90 days."""

        try:
            connection = self._connect()
            try:
                with connection:
                    row = connection.execute(
                        "SELECT value FROM app_settings WHERE key = ?",
                        (RETENTION_SETTING,),
                    ).fetchone()
            finally:
                connection.close()
            if row is None:
                return DEFAULT_RETENTION_DAYS
            raw = str(row["value"]).strip().lower()
            if raw in {"", "none", "null", "infinito", "infinita"}:
                return None
            days = int(raw)
            if days <= 0:
                raise HistoryError(f"Valor de retención inválido en la base: {raw}")
            return days
        except HistoryError:
            raise
        except Exception as exc:
            raise HistoryError(f"No se pudo leer la retención: {exc}") from exc

    def set_retention_days(self, retention_days: int | None) -> None:
        """Persist the retention policy; None means no automatic expiry."""

        if retention_days is not None and retention_days <= 0:
            raise HistoryError("La retención debe ser un número de días positivo.")
        value = "none" if retention_days is None else str(int(retention_days))
        try:
            connection = self._connect()
            try:
                with connection:
                    connection.execute(
                        """
                        INSERT INTO app_settings (key, value) VALUES (?, ?)
                        ON CONFLICT(key) DO UPDATE SET value = excluded.value
                        """,
                        (RETENTION_SETTING, value),
                    )
            finally:
                connection.close()
        except Exception as exc:
            raise HistoryError(f"No se pudo guardar la retención: {exc}") from exc

    def prune_expired(
        self,
        retention_days: int | None,
        now: datetime | None = None,
    ) -> RetentionPruneResult:
        """Delete analyses with analyzed_at <= cutoff, atomically.

        Records with missing, malformed or timezone-naive timestamps are
        retained rather than guessed. The deletion is transactional, so a
        failure leaves the history unchanged and a repeated run is safe.
        """

        if retention_days is not None and retention_days <= 0:
            raise HistoryError("La retención debe ser un número de días positivo.")
        if now is None:
            now = datetime.now().astimezone()
        elif now.tzinfo is None:
            # The UI always passes aware timestamps; this keeps deterministic
            # callers deterministic without silently dropping timezone data.
            now = now.astimezone()
        cutoff = None if retention_days is None else now - timedelta(days=int(retention_days))
        ran_at = now.astimezone()

        if retention_days is None:
            return RetentionPruneResult(
                retention_days=None,
                cutoff=None,
                deleted=0,
                skipped_invalid=0,
                ran_at=ran_at,
            )

        try:
            connection = self._connect()
        except HistoryError:
            raise
        except Exception as exc:
            raise HistoryError(
                f"No se pudo abrir la conexión al historial: {exc}"
            ) from exc
        try:
            with connection:
                rows = connection.execute(
                    "SELECT id, analyzed_at FROM analyses"
                ).fetchall()
                expired_ids: list[int] = []
                skipped_invalid = 0
                for row in rows:
                    analyzed_at = _parse_timestamp(str(row["analyzed_at"]))
                    if analyzed_at is None:
                        skipped_invalid += 1
                        continue
                    if cutoff is not None and analyzed_at <= cutoff:
                        expired_ids.append(int(row["id"]))

                for analysis_id in expired_ids:
                    connection.execute(
                        "DELETE FROM analysis_findings WHERE analysis_id = ?",
                        (analysis_id,),
                    )
                for analysis_id in expired_ids:
                    connection.execute(
                        "DELETE FROM analyses WHERE id = ?",
                        (analysis_id,),
                    )
                return RetentionPruneResult(
                    retention_days=int(retention_days),
                    cutoff=cutoff,
                    deleted=len(expired_ids),
                    skipped_invalid=skipped_invalid,
                    ran_at=ran_at,
                )
        except Exception as exc:
            raise HistoryError(f"No se pudo limpiar el historial: {exc}") from exc
        finally:
            connection.close()

    def prune_expired_for_policy(self, now: datetime | None = None) -> RetentionPruneResult:
        """Prune using the persisted policy."""

        return self.prune_expired(self.get_retention_days(), now=now)

    def recent(self, limit: int = 20) -> list[HistoryRecord]:
        """Return the most recent analysis summaries."""

        try:
            with self._connection() as connection:
                rows = connection.execute(
                    """
                    SELECT id, analyzed_at, file_name, source_type, sheet,
                           rows, columns, score, issues_count, content_hash,
                           engine_version
                    FROM analyses
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                ).fetchall()
            return [_record_from_row(row) for row in rows]
        except Exception as exc:
            raise HistoryError(f"No se pudo leer el historial: {exc}") from exc

    def count(self) -> int:
        """Return the total number of analyses."""

        try:
            with self._connection() as connection:
                row = connection.execute("SELECT COUNT(*) FROM analyses").fetchone()
            return int(row[0]) if row is not None else 0
        except Exception as exc:
            raise HistoryError(f"No se pudo leer el historial: {exc}") from exc

    def get(self, analysis_id: int) -> HistoryAnalysis | None:
        """Return one analysis with its components and findings, or None."""

        try:
            with self._connection() as connection:
                row = connection.execute(
                    """
                    SELECT id, analyzed_at, file_name, source_type, sheet,
                           rows, columns, score, issues_count, content_hash,
                           engine_version, components_json
                    FROM analyses
                    WHERE id = ?
                    """,
                    (int(analysis_id),),
                ).fetchone()
                if row is None:
                    return None
                findings = connection.execute(
                    """
                    SELECT fingerprint, code, rule_name, category, column,
                           severity, affected_count, key_columns
                    FROM analysis_findings
                    WHERE analysis_id = ?
                    ORDER BY fingerprint
                    """,
                    (int(analysis_id),),
                ).fetchall()
            return HistoryAnalysis(
                record=_record_from_row(row),
                components=_components_from_json(row["components_json"]),
                findings=tuple(_finding_from_row(item) for item in findings),
            )
        except Exception as exc:
            raise HistoryError(f"No se pudo leer el historial: {exc}") from exc

    def delete(self, analysis_id: int) -> bool:
        """Delete one analysis and its aggregated findings."""

        try:
            with self._connection() as connection:
                connection.execute(
                    "DELETE FROM analysis_findings WHERE analysis_id = ?",
                    (int(analysis_id),),
                )
                cursor = connection.execute(
                    "DELETE FROM analyses WHERE id = ?",
                    (int(analysis_id),),
                )
                return cursor.rowcount > 0
        except Exception as exc:
            raise HistoryError(f"No se pudo eliminar el historial: {exc}") from exc