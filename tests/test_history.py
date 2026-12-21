"""Tests for the local SQLite history (metadata only)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from dqt.storage.history import HistoryStore


def test_history_record_recent_delete(tmp_path: Path, clean_frame) -> None:
    from dqt.application.analyze import analyze_dataset
    from dqt.models import Dataset

    result = analyze_dataset(
        Dataset(frame=clean_frame, source_type="csv", file_name="clean.csv", sheet=None)
    )
    store = HistoryStore(tmp_path / "history.db")

    record_id = store.record(result)
    records = store.recent()

    assert len(records) == 1
    assert records[0].id == record_id
    assert records[0].file_name == "clean.csv"
    assert records[0].rows == 4
    assert records[0].columns == 4
    assert records[0].issues_count == len(result.findings)

    assert store.delete(record_id) is True
    assert store.recent() == []


def test_history_schema_has_no_data_value_columns(tmp_path: Path, clean_frame) -> None:
    from dqt.application.analyze import analyze_dataset
    from dqt.models import Dataset

    result = analyze_dataset(
        Dataset(frame=clean_frame, source_type="csv", file_name="clean.csv", sheet=None)
    )
    store = HistoryStore(tmp_path / "history.db")
    store.record(result)

    with sqlite3.connect(tmp_path / "history.db") as connection:
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(analyses)").fetchall()
        }

    assert {"id", "analyzed_at", "file_name", "rows", "columns", "score"} <= columns
    assert not any("value" in column.lower() or "sample" in column.lower() for column in columns)