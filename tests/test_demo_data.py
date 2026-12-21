"""Tests for the synthetic demo datasets and their download formats."""

from __future__ import annotations

import io

import pandas as pd
import pytest

from dqt.application.analyze import analyze_source
from dqt.demo_data import (
    build_demo_dataset,
    demo_csv_bytes,
    demo_excel_bytes,
    demo_filename,
)


def test_demo_dirty_has_expected_shape_and_incidents() -> None:
    frame = build_demo_dataset("dirty")

    assert frame.shape == (12, 9)
    assert frame.duplicated().any()
    assert frame["amount"].isna().any()
    assert frame["promo_date"].dropna().astype(str).str.contains("/").any()
    assert frame["country"].nunique() == 1
    assert frame["id"].duplicated().any()


def test_demo_clean_is_clean() -> None:
    frame = build_demo_dataset("clean")

    assert frame.shape == (12, 8)
    assert not frame.isna().any().any()
    assert not frame.duplicated().any()
    assert frame["country"].nunique() > 1


def test_demo_dirty_analysis_has_expected_findings() -> None:
    result = analyze_source(
        demo_csv_bytes(build_demo_dataset("dirty")),
        file_name=demo_filename("dirty", "csv"),
        source_type="csv",
    )

    assert result.components.score < 100
    assert result.findings
    codes = {finding.code for finding in result.findings}
    assert {
        "MISSING_VALUES",
        "DUPLICATES_EXACT",
        "INVALID_DATA_TYPE",
        "AMBIGUOUS_DATE_FORMAT",
        "FORMAT_INCONSISTENCIES",
        "CONSTANT_COLUMN",
    }.issubset(codes)


def test_demo_clean_analysis_scores_100() -> None:
    result = analyze_source(
        demo_csv_bytes(build_demo_dataset("clean")),
        file_name=demo_filename("clean", "csv"),
        source_type="csv",
    )

    assert result.components.score == pytest.approx(100.0)
    assert len(result.findings) == 0


def test_demo_excel_roundtrip() -> None:
    frame = build_demo_dataset("clean")
    loaded = pd.read_excel(io.BytesIO(demo_excel_bytes(frame)), sheet_name="Datos")

    pd.testing.assert_frame_equal(loaded, frame)


def test_demo_unknown_kind_raises() -> None:
    with pytest.raises(ValueError, match="Tipo de demo desconocido"):
        build_demo_dataset("unknown")  # type: ignore[arg-type]