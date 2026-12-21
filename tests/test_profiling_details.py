"""Tests for Data Profiling aggregates and UI helpers."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from dqt.application.analyze import analyze_source
from dqt.profiling import build_column_details, is_constant, is_high_cardinality
from dqt.ui.profiling import filter_profiles, profile_table, sort_profiles

ROOT = Path(__file__).resolve().parents[1]


def analyze(frame: pd.DataFrame):
    return analyze_source(
        frame.to_csv(index=False).encode("utf-8"),
        file_name="profiling_test.csv",
        source_type="csv",
    )


def test_numeric_categorical_date_and_empty_details() -> None:
    frame = pd.DataFrame(
        {
            "numeric": [1.0, 2.0, 3.0, 4.0, 100.0, None],
            "category": ["a", "b", "a", "c", "b", None],
            "date": [
                "2024-01-01",
                "2024-01-15",
                "2024-02-01",
                "2024-02-01",
                "2024-03-01",
                None,
            ],
            "constant": ["x", "x", "x", "x", "x", "x"],
            "empty": [None, None, None, None, None, None],
            "unicode": ["café", "naïve", "café", "😀", "naïve", None],
        }
    )
    result = analyze(frame)
    details = {detail.profile.name: detail for detail in result.column_details}

    numeric = details["numeric"]
    assert numeric.kind == "numeric"
    assert numeric.histogram is not None
    assert sum(numeric.histogram.counts) == 5
    assert numeric.profile.q1 is not None
    assert numeric.profile.q3 is not None
    assert numeric.profile.std is not None
    assert numeric.profile.outlier_count >= 1

    category = details["category"]
    assert category.kind == "categorical"
    assert category.value_total == 5
    assert sum(count for _, count in category.values) + category.other_count == 5
    assert ("a", 2) in category.values

    unicode_detail = details["unicode"]
    assert unicode_detail.kind == "categorical"
    assert any(value == "café" for value, _ in unicode_detail.values)
    assert unicode_detail.value_total == 5

    date_detail = details["date"]
    assert date_detail.kind == "datetime"
    assert sum(count for _, count in date_detail.period_counts) == 5
    assert date_detail.period_counts[0][0] == "2024-01"
    assert date_detail.invalid_count == 0

    assert is_constant(details["constant"].profile)
    empty = details["empty"]
    assert empty.kind == "empty"
    assert empty.histogram is None
    assert empty.values == ()
    assert not is_constant(empty.profile)


def test_high_cardinality_and_table_filters() -> None:
    frame = pd.DataFrame(
        {
            "id": [f"id{i}" for i in range(60)],
            "value": list(range(60)),
        }
    )
    result = analyze(frame)
    detail = next(
        item for item in result.column_details if item.profile.name == "id"
    )
    assert is_high_cardinality(detail.profile)
    assert len(detail.values) == 20
    assert detail.other_count == 40
    assert sum(count for _, count in detail.values) + detail.other_count == 60

    table = profile_table(result.column_details)
    filtered = filter_profiles(
        table,
        tipos=["text"],
        solo_alta_cardinalidad=True,
    )
    assert "id" in set(filtered["columna"])
    assert "value" not in set(filtered["columna"])

    sorted_table = sort_profiles(table, "unicos", ascendente=False)
    assert sorted_table.iloc[0]["columna"] == "id"


def test_build_column_details_accepts_result_inputs() -> None:
    frame = pd.DataFrame({"value": [1, 2, 3, 4, 5]})
    result = analyze(frame)
    details = build_column_details(
        frame,
        result.column_profiles,
        result.findings,
    )
    assert len(details) == len(result.column_profiles)
    assert details[0].kind == "numeric"


def test_ambiguous_dates_are_reported_for_the_column() -> None:
    dirty = ROOT / "sample_data" / "dirty_dataset.csv"
    result = analyze_source(
        dirty.read_bytes(),
        file_name="dirty_dataset.csv",
        source_type="csv",
    )
    promo = next(
        detail for detail in result.column_details if detail.profile.name == "promo_date"
    )
    assert promo.kind == "datetime"
    assert promo.ambiguous_count == 5
    assert "AMBIGUOUS_DATE_FORMAT" in promo.finding_codes


def test_app_data_profiling_uses_session_result(tmp_path, monkeypatch) -> None:
    from streamlit.testing.v1 import AppTest

    from tests.test_app import _app, _go_to, _text

    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")
    dirty = ROOT / "sample_data" / "dirty_dataset.csv"
    at.file_uploader[0].set_value(
        [("dirty_dataset.csv", dirty.read_bytes(), "text/csv")]
    )
    at.run()
    next(
        button for button in at.button if button.label == "Ejecutar análisis"
    ).click().run()
    assert not at.exception

    _go_to(at, "Data Profiling")
    text = _text(at)
    assert "Resumen general" in text
    assert "en preparación" not in text.lower()

    selectbox = next(
        item for item in at.selectbox if item.label == "Selecciona una columna para el detalle"
    )
    selectbox.set_value("promo_date")
    at.run()
    text = _text(at)
    assert "Distribución temporal" in text
    assert "valores ambiguos" in text.lower()


def test_app_data_profiling_without_result(tmp_path, monkeypatch) -> None:
    from tests.test_app import _app, _go_to, _text

    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Data Profiling")

    text = _text(at)
    assert "Todavía no hay un análisis disponible" in text
    assert not at.exception