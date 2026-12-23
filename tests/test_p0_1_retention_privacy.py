"""Tests for P0.1: retention, history privacy and report aggregation guards."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from dqt.application.analyze import analyze_dataset
from dqt.errors import HistoryError
from dqt.models import Dataset
from dqt.storage.history import HistoryStore, retention_days_from_label


def _result(frame: pd.DataFrame, name: str):
    return analyze_dataset(
        Dataset(frame=frame, source_type="csv", file_name=name, sheet=None)
    )


def _record(store: HistoryStore, frame: pd.DataFrame, timestamp: datetime, name: str):
    return store.record(replace(_result(frame, name), generated_at=timestamp))


@pytest.mark.parametrize("days", [30, 90])
def test_retention_deletes_expired_and_boundary_keeps_valid(
    tmp_path: Path, days: int
) -> None:
    now = datetime(2026, 6, 15, 12, 30, tzinfo=timezone.utc)
    store = HistoryStore(tmp_path / "history.db")
    expired = _record(
        store,
        pd.DataFrame({"value": [1, 2]}),
        now - timedelta(days=days + 1),
        "expired.csv",
    )
    valid = _record(
        store,
        pd.DataFrame({"value": [3, 4]}),
        now - timedelta(days=days - 1),
        "valid.csv",
    )
    boundary = _record(
        store,
        pd.DataFrame({"value": [5, 6]}),
        now - timedelta(days=days),
        "boundary.csv",
    )

    result = store.prune_expired(days, now=now)

    assert result.retention_days == days
    assert result.deleted == 2
    assert result.skipped_invalid == 0
    assert store.count() == 1
    assert store.get(expired) is None
    assert store.get(valid) is not None
    assert store.get(boundary) is None


def test_retention_unlimited_keeps_expired_records(tmp_path: Path) -> None:
    now = datetime(2026, 6, 15, 12, 30, tzinfo=timezone.utc)
    store = HistoryStore(tmp_path / "history.db")
    _record(
        store,
        pd.DataFrame({"value": [1, 2]}),
        now - timedelta(days=365),
        "old.csv",
    )

    result = store.prune_expired(None, now=now)

    assert result.deleted == 0
    assert result.skipped_invalid == 0
    assert store.count() == 1


def test_retention_repeated_runs_are_idempotent(tmp_path: Path) -> None:
    now = datetime(2026, 6, 15, 12, 30, tzinfo=timezone.utc)
    store = HistoryStore(tmp_path / "history.db")
    _record(
        store,
        pd.DataFrame({"value": [1, 2]}),
        now - timedelta(days=31),
        "old.csv",
    )

    first = store.prune_expired(30, now=now)
    second = store.prune_expired(30, now=now)

    assert first.deleted == 1
    assert second.deleted == 0
    assert store.count() == 0


def test_retention_keeps_invalid_or_naive_timestamps(tmp_path: Path) -> None:
    now = datetime(2026, 6, 15, 12, 30, tzinfo=timezone.utc)
    store = HistoryStore(tmp_path / "history.db")
    naive = _record(
        store,
        pd.DataFrame({"value": [1, 2]}),
        now - timedelta(days=400),
        "naive.csv",
    )
    malformed = _record(
        store,
        pd.DataFrame({"value": [3, 4]}),
        now - timedelta(days=10),
        "malformed.csv",
    )
    database = tmp_path / "history.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE analyses SET analyzed_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00", naive),
        )
        connection.execute(
            "UPDATE analyses SET analyzed_at = ? WHERE id = ?",
            ("not-a-date", malformed),
        )

    result = store.prune_expired(30, now=now)

    assert result.deleted == 0
    assert result.skipped_invalid == 2
    assert store.count() == 2
    assert store.get(naive) is not None
    assert store.get(malformed) is not None


def test_retention_failure_is_atomic_and_repeatable(tmp_path: Path) -> None:
    now = datetime(2026, 6, 15, 12, 30, tzinfo=timezone.utc)
    store = HistoryStore(tmp_path / "history.db")
    first = _record(
        store,
        pd.DataFrame({"value": [1, 2]}),
        now - timedelta(days=40),
        "first.csv",
    )
    second = _record(
        store,
        pd.DataFrame({"value": [3, 4]}),
        now - timedelta(days=41),
        "second.csv",
    )
    database = tmp_path / "history.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            f"""
            CREATE TRIGGER fail_delete_second
            BEFORE DELETE ON analyses
            WHEN OLD.id = {second}
            BEGIN
                SELECT RAISE(ABORT, 'simulated failure');
            END
            """
        )

    with pytest.raises(HistoryError):
        store.prune_expired(30, now=now)

    assert store.count() == 2
    assert store.get(first) is not None
    assert store.get(second) is not None

    with sqlite3.connect(database) as connection:
        connection.execute("DROP TRIGGER fail_delete_second")

    result = store.prune_expired(30, now=now)
    assert result.deleted == 2
    assert store.count() == 0


def test_retention_setting_is_persisted_and_validated(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    assert store.get_retention_days() == 90

    store.set_retention_days(30)
    assert HistoryStore(tmp_path / "history.db").get_retention_days() == 30

    store.set_retention_days(None)
    assert HistoryStore(tmp_path / "history.db").get_retention_days() is None

    with pytest.raises(HistoryError):
        store.set_retention_days(0)


@pytest.mark.parametrize("label", ["0 days", "0 dias", "-1 days"])
def test_retention_label_rejects_nonpositive(label: str) -> None:
    with pytest.raises(HistoryError):
        retention_days_from_label(label)


@pytest.mark.parametrize("value", ["0", "-1"])
def test_get_retention_days_rejects_nonpositive_persisted(
    tmp_path: Path, value: str
) -> None:
    store = HistoryStore(tmp_path / "history.db")
    with sqlite3.connect(tmp_path / "history.db") as connection:
        connection.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES('retention_days', ?)",
            (value,),
        )

    with pytest.raises(HistoryError):
        HistoryStore(tmp_path / "history.db").get_retention_days()


def test_prune_connection_error_is_history_error(tmp_path: Path) -> None:
    now = datetime(2026, 6, 15, 12, 30, tzinfo=timezone.utc)
    store = HistoryStore(tmp_path / "history.db")
    # A directory is not a SQLite database; _connect must raise HistoryError,
    # not a raw sqlite3.OperationalError, before any deletion attempt.
    store.db_path = tmp_path

    with pytest.raises(HistoryError):
        store.prune_expired(30, now=now)


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("30 días", 30),
        ("90 días", 90),
        ("Sin límite", None),
        ("30 days", 30),
    ],
)
def test_retention_label_mapping(label: str, expected: int | None) -> None:
    assert retention_days_from_label(label) == expected


def test_history_does_not_store_cell_values(tmp_path: Path) -> None:
    sentinel = "CANARY_SENTINEL_12345"
    store = HistoryStore(tmp_path / "history.db")
    store.record(
        _result(
            pd.DataFrame({"canary": [sentinel], "amount": [42]}),
            "canary.csv",
        )
    )

    with sqlite3.connect(tmp_path / "history.db") as connection:
        for table in ("analyses", "analysis_findings", "app_settings"):
            for row in connection.execute(f"SELECT * FROM {table}"):
                assert sentinel not in repr(row)