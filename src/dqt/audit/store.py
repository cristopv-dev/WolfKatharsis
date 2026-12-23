"""Audit records and a metadata-only store.

Audit records contain plan/operation metadata and aggregate counts. They never
contain cell values, row samples or dataset content.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class OperationAudit:
    """Metadata for one executed operation, without cell values."""

    operation_id: str
    name: str
    params: Mapping[str, Any]
    risk: str
    reversible: bool


@dataclass(frozen=True)
class AuditRecord:
    """Metadata for one plan execution attempt or result."""

    audit_id: str
    plan_id: str
    plan_name: str
    created_at: datetime
    applied_at: datetime | None
    status: str
    operations: tuple[OperationAudit, ...]
    columns_affected: tuple[str, ...]
    rows_before: int
    rows_after: int | None
    cells_before: int
    cells_after: int | None
    post_validation: Mapping[str, Any] | None = None
    error: str | None = None


class AuditStore:
    """In-memory or optional SQLite audit store with metadata only.

    When ``path`` is provided, a separate ``dqt_audit_events`` table is created.
    The existing history database/schema is not modified.
    """

    def __init__(self, path: str | Path | None = None):
        self._records: list[AuditRecord] = []
        self._connection: sqlite3.Connection | None = None
        if path is not None:
            self._connection = sqlite3.connect(str(path))
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS dqt_audit_events (
                    audit_id TEXT PRIMARY KEY,
                    plan_id TEXT NOT NULL,
                    plan_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    applied_at TEXT,
                    status TEXT NOT NULL,
                    operations_json TEXT NOT NULL,
                    columns_affected_json TEXT NOT NULL,
                    rows_before INTEGER NOT NULL,
                    rows_after INTEGER,
                    cells_before INTEGER NOT NULL,
                    cells_after INTEGER,
                    post_validation_json TEXT,
                    error TEXT
                )
                """
            )
            self._connection.commit()

    def record(self, record: AuditRecord) -> AuditRecord:
        """Persist an audit record (metadata only) and return it."""

        self._records.append(record)
        if self._connection is not None:
            self._connection.execute(
                """
                INSERT INTO dqt_audit_events (
                    audit_id, plan_id, plan_name, created_at, applied_at, status,
                    operations_json, columns_affected_json, rows_before, rows_after,
                    cells_before, cells_after, post_validation_json, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.audit_id,
                    record.plan_id,
                    record.plan_name,
                    record.created_at.isoformat(),
                    record.applied_at.isoformat() if record.applied_at else None,
                    record.status,
                    json.dumps(
                        [asdict(operation) for operation in record.operations],
                        ensure_ascii=False,
                        default=str,
                    ),
                    json.dumps(list(record.columns_affected), ensure_ascii=False),
                    record.rows_before,
                    record.rows_after,
                    record.cells_before,
                    record.cells_after,
                    json.dumps(record.post_validation, ensure_ascii=False, default=str)
                    if record.post_validation is not None
                    else None,
                    record.error,
                ),
            )
            self._connection.commit()
        return record

    def records(self) -> tuple[AuditRecord, ...]:
        """Return all audit records, newest first for SQLite / insertion order otherwise."""

        if self._connection is None:
            return tuple(self._records)

        rows = self._connection.execute(
            """
            SELECT audit_id, plan_id, plan_name, created_at, applied_at, status,
                   operations_json, columns_affected_json, rows_before, rows_after,
                   cells_before, cells_after, post_validation_json, error
            FROM dqt_audit_events
            ORDER BY rowid DESC
            """
        ).fetchall()
        records: list[AuditRecord] = []
        for row in rows:
            (
                audit_id,
                plan_id,
                plan_name,
                created_at,
                applied_at,
                status,
                operations_json,
                columns_json,
                rows_before,
                rows_after,
                cells_before,
                cells_after,
                post_validation_json,
                error,
            ) = row
            operations = tuple(
                OperationAudit(
                    operation_id=item["operation_id"],
                    name=item["name"],
                    params=item.get("params", {}),
                    risk=item["risk"],
                    reversible=bool(item["reversible"]),
                )
                for item in json.loads(operations_json)
            )
            records.append(
                AuditRecord(
                    audit_id=audit_id,
                    plan_id=plan_id,
                    plan_name=plan_name,
                    created_at=datetime.fromisoformat(created_at),
                    applied_at=datetime.fromisoformat(applied_at) if applied_at else None,
                    status=status,
                    operations=operations,
                    columns_affected=tuple(json.loads(columns_json)),
                    rows_before=int(rows_before),
                    rows_after=None if rows_after is None else int(rows_after),
                    cells_before=int(cells_before),
                    cells_after=None if cells_after is None else int(cells_after),
                    post_validation=json.loads(post_validation_json)
                    if post_validation_json
                    else None,
                    error=error,
                )
            )
        return tuple(records)

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None