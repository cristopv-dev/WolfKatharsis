"""Tests for HTML/Excel report generation and formula protection."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from dqt.application.analyze import analyze_dataset, analyze_source
from dqt.models import Dataset
from dqt.reporting.excel_exporter import export_excel, to_excel_bytes
from dqt.reporting.html_exporter import build_html, export_html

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