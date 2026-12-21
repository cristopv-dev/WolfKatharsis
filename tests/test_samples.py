"""Tests for the synthetic sample datasets."""

from __future__ import annotations

from pathlib import Path

from dqt.application.analyze import analyze_source
from dqt.ingestion.excel_reader import excel_sheet_names

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample_data"


def test_clean_sample_scores_one_hundred() -> None:
    result = analyze_source(SAMPLE / "clean_dataset.csv")

    assert result.rows == 12
    assert result.components.score == 100.0
    assert result.findings == ()


def test_dirty_sample_contains_expected_issue_categories() -> None:
    result = analyze_source(SAMPLE / "dirty_dataset.csv")
    codes = {finding.code for finding in result.findings}

    assert result.rows == 12
    assert result.components.score < 100.0
    assert {
        "MISSING_VALUES",
        "DUPLICATES_EXACT",
        "INVALID_DATA_TYPE",
        "AMBIGUOUS_DATE_FORMAT",
        "FORMAT_INCONSISTENCIES",
        "CONSTANT_COLUMN",
    } <= codes


def test_mixed_workbook_sheets_are_analyzable() -> None:
    book = SAMPLE / "mixed_dataset.xlsx"
    sheets = excel_sheet_names(book, file_name=book.name)

    assert sheets == ["Ventas", "Clientes", "Notas"]

    ventas = analyze_source(book, sheet_name="Ventas")
    clientes = analyze_source(book, sheet_name="Clientes")
    notas = analyze_source(book, sheet_name="Notas")

    assert ventas.components.score == 100.0
    assert any(f.code == "DUPLICATES_EXACT" for f in clientes.findings)
    assert any(f.code == "CONSTANT_COLUMN" for f in notas.findings)