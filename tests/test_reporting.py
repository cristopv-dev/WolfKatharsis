"""Tests for HTML/Excel report generation and formula protection."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from dqt.application.analyze import analyze_dataset, analyze_source
from dqt.models import Dataset
from dqt.reporting.excel_exporter import export_excel, to_excel_bytes
from dqt.reporting.html_exporter import build_html, export_html
from dqt.reporting.report_builder import REPORT_MASKED_AGGREGATE
from dqt.ui.profiling import profile_table

ROOT = Path(__file__).resolve().parents[1]
DIRTY_SAMPLE = ROOT / "sample_data" / "dirty_dataset.csv"


def _result(frame: pd.DataFrame):
    return analyze_dataset(
        Dataset(frame=frame, source_type="csv", file_name="test.csv", sheet=None)
    )


def test_html_contains_sections_and_escapes_html() -> None:
    frame = pd.DataFrame(
        {
            "<script>alert(1)</script>": ["a", "b"],
            "value": ["1", "x"],
        }
    )

    report = build_html(_result(frame))

    assert "Informe de calidad" in report
    assert "Resumen" in report
    assert "Perfilado" in report
    assert "Problemas detectados" in report
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in report
    assert "<script>alert(1)</script>" not in report


def test_html_severity_distribution_renders_labels_not_escaped_characters() -> None:
    report = build_html(analyze_source(DIRTY_SAMPLE))

    assert "<strong>Alta</strong>" in report
    assert "<strong>Información</strong>" in report
    assert "< l i >" not in report
    assert "&lt; l i &gt;" not in report


def test_excel_has_expected_sheets() -> None:
    frame = pd.DataFrame({"a": [1, 2, 2], "b": ["x", "y", "y"]})

    workbook = load_workbook(io.BytesIO(to_excel_bytes(_result(frame))))

    assert workbook.sheetnames == ["Resumen", "Perfilado", "Incidencias"]
    assert workbook["Perfilado"].max_row >= 3
    assert workbook["Incidencias"].max_row >= 2


def test_excel_protects_formula_like_text() -> None:
    frame = pd.DataFrame({"=1+1": ["a", "b"], "normal": ["x", "y"]})

    workbook = load_workbook(io.BytesIO(to_excel_bytes(_result(frame))))

    found = False
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value == "'=1+1":
                    assert cell.data_type == "s"
                    found = True
    assert found


def test_html_and_excel_exports_write_files(tmp_path: Path) -> None:
    frame = pd.DataFrame({"a": [1, 2, 2], "b": ["x", "y", "y"]})
    result = _result(frame)

    html_path = export_html(result, tmp_path, "flow.csv")
    excel_path = export_excel(result, tmp_path, "flow.csv")

    assert html_path.exists() and html_path.stat().st_size > 0
    assert excel_path.exists() and excel_path.stat().st_size > 0
    assert html_path.suffix == ".html"
    assert excel_path.suffix == ".xlsx"


def _profile_row(result, workbook):
    sheet = workbook["Perfilado"]
    header = [cell.value for cell in sheet[1]]
    row = [cell.value for cell in sheet[2]]
    return dict(zip(header, row))


@pytest.mark.parametrize(("rows", "masked"), [(9, True), (10, False)])
def test_min_max_protection_threshold(rows: int, masked: bool) -> None:
    frame = pd.DataFrame({"value": list(range(rows))})
    result = _result(frame)

    html = build_html(result)
    workbook = load_workbook(io.BytesIO(to_excel_bytes(result)))
    profile = _profile_row(result, workbook)

    if masked:
        assert "Oculto (dataset pequeño)" in html
        assert "menos de 10 filas" in html
        assert profile["minimo"] == "Oculto (dataset pequeño)"
        assert profile["maximo"] == "Oculto (dataset pequeño)"
    else:
        assert "Oculto (dataset pequeño)" not in html
        assert profile["minimo"] == "0"
        assert profile["maximo"] == str(rows - 1)


def test_small_dataset_report_does_not_render_nan() -> None:
    frame = pd.DataFrame({"value": [1, 2, 3], "name": ["a", "b", "c"]})
    report = build_html(_result(frame))

    assert ">nan<" not in report
    assert "Oculto (dataset pequeño)" in report


@pytest.mark.parametrize(("rows", "masked"), [(9, True), (10, False)])
def test_data_profiling_matches_report_threshold(rows: int, masked: bool) -> None:
    frame = pd.DataFrame({"value": list(range(rows))})
    before = frame.copy(deep=True)
    result = _result(frame)

    table = profile_table(result.column_details, result)
    row = table.iloc[0]
    if masked:
        assert row["minimo"] == REPORT_MASKED_AGGREGATE
        assert row["maximo"] == REPORT_MASKED_AGGREGATE
    else:
        assert str(row["minimo"]) == "0"
        assert str(row["maximo"]) == str(rows - 1)
    assert pd.notna(row["media"])
    assert pd.notna(row["mediana"])

    html = build_html(result)
    workbook = load_workbook(io.BytesIO(to_excel_bytes(result)))
    excel_row = _profile_row(result, workbook)
    if masked:
        assert REPORT_MASKED_AGGREGATE in html
        assert excel_row["minimo"] == REPORT_MASKED_AGGREGATE
        assert excel_row["maximo"] == REPORT_MASKED_AGGREGATE
    else:
        assert REPORT_MASKED_AGGREGATE not in html
        assert excel_row["minimo"] == "0"
        assert excel_row["maximo"] == str(rows - 1)

    pd.testing.assert_frame_equal(frame, before)