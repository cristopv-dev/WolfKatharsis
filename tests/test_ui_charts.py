"""Tests for dashboard charts and their data sources."""

from __future__ import annotations

from pathlib import Path

from dqt.application.analyze import analyze_source
from dqt.ui.charts import (
    category_chart,
    category_data,
    components_chart,
    components_data,
    missing_chart,
    missing_data,
    severity_chart,
    severity_data,
    types_chart,
    types_data,
)

ROOT = Path(__file__).resolve().parents[1]
DIRTY = ROOT / "sample_data" / "dirty_dataset.csv"
CLEAN = ROOT / "sample_data" / "clean_dataset.csv"


def test_chart_data_comes_from_the_real_result() -> None:
    result = analyze_source(DIRTY)
    report = result.findings

    severity = severity_data(result)
    assert severity["incidencias"].sum() == len(report)
    assert severity.set_index("severidad")["incidencias"].to_dict() == {
        code: count
        for code, count in (
            ("high", sum(f.severity.value == "high" for f in report)),
            ("medium", sum(f.severity.value == "medium" for f in report)),
            ("low", sum(f.severity.value == "low" for f in report)),
            ("info", sum(f.severity.value == "info" for f in report)),
        )
        if count
    }

    category = category_data(result)
    assert category["incidencias"].sum() == len(report)

    missing = missing_data(result)
    assert missing["faltantes"].sum() == sum(
        profile.missing_count for profile in result.column_profiles
    )

    components = components_data(result)
    assert components["penalizacion"].sum() == (
        result.components.missing_penalty
        + result.components.duplicate_penalty
        + result.components.invalid_type_penalty
        + result.components.consistency_penalty
    )
    assert len(components) == 4

    assert types_data(result)["columnas"].sum() == len(result.column_profiles)


def test_dashboard_charts_are_available_for_findings_and_components() -> None:
    result = analyze_source(DIRTY)

    assert severity_chart(result) is not None
    assert category_chart(result) is not None
    assert missing_chart(result) is not None
    assert types_chart(result) is not None
    assert components_chart(result) is not None


def test_clean_result_has_no_incident_or_missing_charts() -> None:
    result = analyze_source(CLEAN)

    assert severity_chart(result) is None
    assert category_chart(result) is None
    assert missing_chart(result) is None
    assert types_chart(result) is not None
    assert components_chart(result) is not None