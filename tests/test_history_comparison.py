"""Tests for history persistence, comparisons and evolution."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pandas as pd

from dqt.application.analyze import analyze_source
from dqt.history import compare_analyses, evolution_series
from dqt.storage.history import HistoryStore

ROOT = Path(__file__).resolve().parents[1]
DIRTY = ROOT / "sample_data" / "dirty_dataset.csv"
CLEAN = ROOT / "sample_data" / "clean_dataset.csv"
XLSX = ROOT / "sample_data" / "mixed_dataset.xlsx"


def analyze_dirty(name: str = "dirty.csv", data: bytes | None = None):
    return analyze_source(
        DIRTY.read_bytes() if data is None else data,
        file_name=name,
        source_type="csv",
    )


def test_history_records_hash_components_and_findings(tmp_path: Path) -> None:
    result = analyze_dirty()
    assert result.content_hash == hashlib.sha256(DIRTY.read_bytes()).hexdigest()

    store = HistoryStore(tmp_path / "history.db")
    analysis_id = store.record(result)
    analysis = store.get(analysis_id)

    assert analysis is not None
    assert analysis.record.content_hash == result.content_hash
    assert analysis.record.engine_version == result.engine_version
    assert analysis.components["score"] == result.components.score
    assert len(analysis.findings) == len(result.findings)
    assert all(finding.fingerprint for finding in analysis.findings)

    with sqlite3.connect(tmp_path / "history.db") as connection:
        analyses_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(analyses)")
        }
        findings_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(analysis_findings)")
        }

    assert "content_hash" in analyses_columns
    assert "components_json" in analyses_columns
    assert not any(
        "value" in column.lower() or "sample" in column.lower()
        for column in analyses_columns | findings_columns
    )
    assert not any("row" in column.lower() for column in findings_columns)


def test_history_migrates_legacy_schema(tmp_path: Path) -> None:
    database = tmp_path / "history.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE analyses (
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
        connection.execute(
            """
            INSERT INTO analyses
                (analyzed_at, file_name, source_type, sheet, rows, columns,
                 score, issues_count)
            VALUES ('2026-01-01T00:00:00', 'old.csv', 'csv', NULL, 2, 2, 80, 1)
            """
        )

    store = HistoryStore(database)
    result = analyze_dirty()
    new_id = store.record(result)

    assert store.count() == 2
    assert store.get(1) is not None
    assert store.get(1).components == {}
    assert store.get(1).findings == ()
    assert store.get(new_id) is not None
    assert len(store.get(new_id).findings) == len(result.findings)


def test_delete_removes_findings_and_analysis(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    analysis_id = store.record(analyze_dirty())

    assert store.get(analysis_id) is not None
    assert store.delete(analysis_id) is True
    assert store.get(analysis_id) is None
    assert store.count() == 0


def test_compare_same_content_and_reject_different_datasets(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    same_one = store.record(analyze_dirty("dirty.csv"))
    same_two = store.record(analyze_dirty("dirty.csv"))
    other = store.record(analyze_source(CLEAN.read_bytes(), file_name="clean.csv", source_type="csv"))

    left = store.get(same_one)
    right = store.get(same_two)
    assert left is not None and right is not None
    same = compare_analyses(left, right)
    assert same.scope.allowed
    assert same.scope.same_content is True
    assert same.score_delta == 0
    assert same.counts["new"] == 0
    assert same.counts["resolved"] == 0
    assert same.counts["persistent"] == len(left.findings)

    left_other = store.get(same_one)
    right_other = store.get(other)
    assert left_other is not None and right_other is not None
    different = compare_analyses(left_other, right_other)
    assert not different.scope.allowed
    assert "distintos" in different.scope.reason


def test_compare_modified_version_counts_new_resolved_persistent(tmp_path: Path) -> None:
    frame = pd.read_csv(DIRTY)
    # Change a value so the second version is guaranteed to differ.
    frame.loc[frame.index[0], "city"] = "ZZZ Test"
    frame.to_csv(tmp_path / "dirty-v2.csv", index=False)

    store = HistoryStore(tmp_path / "history.db")
    first = store.record(analyze_dirty("dirty.csv", DIRTY.read_bytes()))
    second = store.record(
        analyze_source(
            (tmp_path / "dirty-v2.csv").read_bytes(),
            file_name="dirty.csv",
            source_type="csv",
        )
    )
    left = store.get(first)
    right = store.get(second)
    assert left is not None and right is not None

    result = compare_analyses(left, right)
    assert result.scope.allowed
    assert result.scope.same_content is False
    assert result.counts["new"] + result.counts["resolved"] + (
        2 * result.counts["persistent"]
    ) == len(left.findings) + len(right.findings)
    assert result.score_delta == right.record.score - left.record.score
    assert any(
        change.direction in {"mejoró", "empeoró"}
        for change in result.components
    )


def test_evolution_groups_by_file_and_sheet(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    store.record(analyze_dirty("dirty.csv"))
    store.record(analyze_dirty("dirty.csv"))
    store.record(analyze_source(CLEAN.read_bytes(), file_name="clean.csv", source_type="csv"))

    series = evolution_series(store.recent(limit=100))
    assert len(series) == 1
    assert series[0].family == "dirty.csv|"
    assert len(series[0].records) == 2


def test_history_accepts_xlsx(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    result = analyze_source(
        XLSX.read_bytes(),
        file_name=XLSX.name,
        source_type="xlsx",
        sheet_name="Clientes",
    )
    analysis_id = store.record(result)
    analysis = store.get(analysis_id)

    assert analysis is not None
    assert analysis.record.source_type == "xlsx"
    assert analysis.record.sheet == "Clientes"
    assert analysis.components["score"] == result.components.score
    assert len(analysis.findings) == len(result.findings)