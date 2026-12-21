"""Local SQLite history of analysis metadata.

Only metadata is stored: timestamp, file name, dimensions, score and issue
counts. Original data, cell values and samples are never persisted.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ..config import HISTORY_DB
from ..errors import HistoryError
from ..models import QualityResult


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


class HistoryStore:
    """Small SQLite store for analysis metadata."""

    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path is not None else Path(HISTORY_DB)
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as connection:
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
                        issues_count INTEGER NOT NULL
                    )
                    """
                )
        except Exception as exc:
            raise HistoryError(f"No se pudo inicializar el historial: {exc}") from exc

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def record(self, result: QualityResult) -> int:
        """Insert one analysis summary and return its id."""

        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO analyses (
                        analyzed_at, file_name, source_type, sheet, rows,
                        columns, score, issues_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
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
                    ),
                )
                return int(cursor.lastrowid)
        except Exception as exc:
            raise HistoryError(f"No se pudo guardar el historial: {exc}") from exc

    def recent(self, limit: int = 20) -> list[HistoryRecord]:
        """Return the most recent analysis summaries."""

        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT id, analyzed_at, file_name, source_type, sheet,
                           rows, columns, score, issues_count
                    FROM analyses
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                ).fetchall()
            return [
                HistoryRecord(
                    id=int(row["id"]),
                    analyzed_at=str(row["analyzed_at"]),
                    file_name=str(row["file_name"]),
                    source_type=str(row["source_type"]),
                    sheet=None if row["sheet"] is None else str(row["sheet"]),
                    rows=int(row["rows"]),
                    columns=int(row["columns"]),
                    score=float(row["score"]),
                    issues_count=int(row["issues_count"]),
                )
                for row in rows
            ]
        except Exception as exc:
            raise HistoryError(f"No se pudo leer el historial: {exc}") from exc

    def delete(self, analysis_id: int) -> bool:
        """Delete one history record by id."""

        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "DELETE FROM analyses WHERE id = ?", (int(analysis_id),)
                )
                return cursor.rowcount > 0
        except Exception as exc:
            raise HistoryError(f"No se pudo eliminar el historial: {exc}") from exc