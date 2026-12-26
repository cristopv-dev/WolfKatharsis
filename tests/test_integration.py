"""Integration tests: ingestion, analysis, exports and immutability."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import pytest

from dqt.application.analyze import analyze_source
from dqt.errors import EmptyDatasetError, ReadFileError
from dqt.reporting.excel_exporter import export_excel
from dqt.reporting.html_exporter import export_html


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_clean(path: Path) -> None:
    pd.DataFrame(
        {
            "id": [1, 2, 3, 4],
            "name": ["Ana", "Luis", "Santi", "Iara"],
            "amount": [10.0, 20.0, 30.0, 40.0],
            "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"],
        }
    ).to_csv(path, index=False)


def _write_dirty(path: Path) -> None:
    path.write_text(
        "id,name,amount,notes,constant,mixed\n"
        "1,Ana,10, a ,x,1\n"
        "2,Luis,20,,x,2\n"
        "3,Santi,30,c,x,abc\n"
        "1,Ana,10, a ,x,1\n",
        encoding="utf-8",
    )


def test_clean_csv_high_score_and_original_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "clean.csv"
    _write_clean(path)
    before = _sha256(path)

    result = analyze_source(path)
    export_html(result, tmp_path, "clean.csv")
    export_excel(result, tmp_path, "clean.csv")

    assert result.components.score >= 95.0
    assert _sha256(path) == before
    assert any(tmp_path.glob("*.html"))
    assert any(tmp_path.glob("*.xlsx"))


def test_dirty_csv_detects_expected_issues(tmp_path: Path) -> None:
    path = tmp_path / "dirty.csv"
    _write_dirty(path)

    result = analyze_source(path)
    codes = {finding.code for finding in result.findings}

    assert "MISSING_VALUES" in codes
    assert "DUPLICATES_EXACT" in codes
    assert "FORMAT_INCONSISTENCIES" in codes
    assert "CONSTANT_COLUMN" in codes
    assert "MIXED_DATA_TYPE" in codes
    assert result.components.score < 100.0


def test_empty_csv_raises_controlled_error(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text("a,b\n", encoding="utf-8")

    with pytest.raises(EmptyDatasetError):
        analyze_source(path)


def test_invalid_excel_raises_controlled_error(tmp_path: Path) -> None:
    path = tmp_path / "not_excel.xlsx"
    path.write_bytes("no es un workbook" .encode("utf-8"))

    with pytest.raises(ReadFileError):
        analyze_source(path)


def test_full_flow_exports_from_memory(analyze_frame, tmp_path: Path) -> None:
    frame = pd.DataFrame(
        {
            "id": [1, 2, 2],
            "name": ["Ana", "Luis", "Luis"],
            "value": ["1", "2", "3"],
        }
    )
    result = analyze_frame(frame)

    html_path = export_html(result, tmp_path, "flow.csv")
    excel_path = export_excel(result, tmp_path, "flow.csv")

    assert html_path.stat().st_size > 0
    assert excel_path.stat().st_size > 0
    assert len(result.findings) >= 1


def test_large_csv_within_limit(tmp_path: Path) -> None:
    path = tmp_path / "large.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("id,name,value\n")
        for index in range(2000):
            handle.write(f"{index},user{index},{index}\n")

    result = analyze_source(path)

    assert result.rows == 2000
    assert result.components.score == 100.0


def test_empty_rows_are_removed_before_analysis(tmp_path: Path) -> None:
    path = tmp_path / "empty_rows.csv"
    path.write_text("a,b\n1,x\n,\n2,y\n", encoding="utf-8")

    result = analyze_source(path)

    assert result.rows == 2
    assert not any(
        finding.code == "MISSING_VALUES" and finding.column == "a"
        for finding in result.findings
    )


def test_excel_source_with_selected_sheet(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "book.xlsx"
    workbook = Workbook()
    clean = workbook.active
    clean.title = "Limpiar"
    clean.append(["id", "name"])
    clean.append([1, "Ana"])
    clean.append([2, "Luis"])

    dirty = workbook.create_sheet("Sucio")
    dirty.append(["id", "name"])
    dirty.append([1, "Ana"])
    dirty.append([1, "Ana"])
    workbook.save(path)

    result = analyze_source(path, sheet_name="Sucio")

    assert result.sheet == "Sucio"
    assert result.rows == 2
    assert any(finding.code == "DUPLICATES_EXACT" for finding in result.findings)