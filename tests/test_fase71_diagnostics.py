"""Tests for Fase 7.1: extended diagnostics and declarative contracts."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

from dqt.application.analyze import analyze_source
from dqt.contracts import (
    contract_from_mapping,
    contract_template,
    validate_contract,
    violations_to_dataframe,
)
from dqt.ingestion.excel_reader import read_excel


def analyze(frame: pd.DataFrame):
    return analyze_source(
        frame.to_csv(index=False).encode("utf-8"),
        file_name="fase71_test.csv",
        source_type="csv",
    )


def test_mad_is_reported_separately_from_iqr() -> None:
    result = analyze(pd.DataFrame({"value": [1, 2, 3, 4, 100]}))
    profile = next(item for item in result.column_profiles if item.name == "value")

    assert profile.mad == 1.0
    assert profile.mad_outlier_count >= 1
    assert profile.outlier_count >= 1
    # MAD and IQR are independent exploratory signals; neither feeds the score.
    assert result.components.score == 100.0


def test_missing_patterns_and_unicode_counts_are_aggregate() -> None:
    frame = pd.DataFrame(
        {
            "text": [
                " café ",
                "a  b",
                "café\u00a0",
                "x\u200by",
                "ｈello",
                None,
            ],
            "empty": [None] * 6,
        }
    )
    result = analyze(frame)
    diagnostics = result.diagnostics
    assert diagnostics is not None

    assert diagnostics.missing.rows == 6
    assert diagnostics.missing.rows_any_missing == 6
    assert diagnostics.missing.rows_all_missing == 1
    assert diagnostics.missing.columns_all_missing == 1
    assert diagnostics.missing.top_combinations

    text = next(
        profile for profile in diagnostics.unicode if profile.name == "text"
    )
    assert text.leading_trailing_whitespace >= 1
    assert text.repeated_whitespace >= 1
    assert text.non_breaking_spaces >= 1
    assert text.invisible_or_format_chars >= 1
    assert text.needs_nfkc >= 1
    assert text.cells_with_issues >= 4


def test_correlations_and_functional_dependencies_are_candidates() -> None:
    frame = pd.DataFrame(
        {
            "x": list(range(1, 21)),
            "y": [value * 2 + 1 for value in range(1, 21)],
            "group": [index % 2 for index in range(20)],
            "derived": [0 if index % 2 == 0 else 10 for index in range(20)],
        }
    )
    result = analyze(frame)
    diagnostics = result.diagnostics
    assert diagnostics is not None

    assert any(
        pair.column_a == "x"
        and pair.column_b == "y"
        and abs(pair.coefficient) > 0.99
        for pair in diagnostics.dependencies.correlations
    )
    assert any(
        item.determinant == "group"
        and item.dependent == "derived"
        and item.violations == 0
        for item in diagnostics.dependencies.functional_dependencies
    )
    # Correlations/FDs are diagnostic only; a clean frame remains at 100.
    assert result.components.score == 100.0


def test_excel_structure_detects_merges_title_and_separator() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Datos"
    sheet.merge_cells("A1:C1")
    sheet["A1"] = "Título"
    sheet.append(["id", "nombre", "nombre"])
    sheet.append([1, "Ana", "Ana"])
    sheet.append([2, "Luis", "Luis"])
    sheet.append([None, None, None])
    sheet.append(["id", "valor", "nota"])
    sheet.append([3, 10, "x"])

    buffer = io.BytesIO()
    workbook.save(buffer)
    raw = buffer.getvalue()

    dataset = read_excel(raw, file_name="estructura.xlsx", sheet_name="Datos")
    structure = dataset.excel_structure
    assert structure is not None
    assert structure.merged_range_count == 1
    assert structure.possible_title_rows == 1
    assert structure.blank_headers == (2, 3)
    assert structure.separator_rows == (5,)
    assert structure.possible_multiple_tables is True
    assert any("Celdas combinadas" in note for note in structure.notes)


def test_contracts_valid_invalid_and_missing_column() -> None:
    clean = pd.DataFrame(
        {
            "id": [1, 2, 3],
            "value": [1.0, 2.0, 3.0],
            "status": ["A", "B", "A"],
        }
    )
    valid = contract_from_mapping(
        {
            "name": "Clean",
            "rules": [
                {"column": "id", "rule": "not_null"},
                {"column": "id", "rule": "unique"},
                {"column": "value", "rule": "min", "value": 0},
                {"column": "status", "rule": "allowed_values", "value": ["A", "B"]},
            ],
        }
    )
    result = validate_contract(clean, valid)
    assert result.passed
    assert result.violations == ()

    dirty = clean.iloc[[0, 0, 1]].copy()
    dirty.loc[2, "id"] = None
    dirty.loc[1, "value"] = -1
    dirty.loc[2, "status"] = "Z"
    failed = validate_contract(dirty, valid)
    assert not failed.passed
    assert failed.errors >= 3
    assert any(violation.code == "NOT_NULL" for violation in failed.violations)
    assert any(violation.code == "UNIQUE" for violation in failed.violations)
    assert any(violation.code == "RANGE" for violation in failed.violations)
    assert any(violation.code == "ALLOWED_VALUES" for violation in failed.violations)

    missing_column = contract_from_mapping(
        {"name": "Missing", "rules": [{"column": "nope", "rule": "not_null"}]}
    )
    missing_result = validate_contract(clean, missing_column)
    assert not missing_result.passed
    assert missing_result.violations[0].code == "COLUMN_MISSING"

    unknown_rule = contract_from_mapping(
        {"name": "Unknown", "rules": [{"column": "id", "rule": "fuzzy"}]}
    )
    unknown_result = validate_contract(clean, unknown_rule)
    assert not unknown_result.passed
    assert unknown_result.violations[0].code == "UNKNOWN_RULE"


def test_contract_validation_does_not_mutate_frame_or_score() -> None:
    frame = pd.DataFrame({"id": [1, 2, 2], "value": [1.0, 2.0, 3.0]})
    before = frame.copy(deep=True)
    contract = contract_from_mapping(
        {"name": "Check", "rules": [{"column": "id", "rule": "unique"}]}
    )
    result = validate_contract(frame, contract)
    assert not result.passed
    pd.testing.assert_frame_equal(frame, before)

    analysis = analyze(frame)
    assert analysis.components.score == 100.0


def test_contract_template_is_illustrative_json() -> None:
    template = contract_template()
    parsed = contract_from_mapping(template)
    assert parsed.name
    assert parsed.rules
    assert json.loads(json.dumps(template)) == template


def test_contract_rules_regex_max_type_and_warning_severity() -> None:
    frame = pd.DataFrame(
        {
            "code": ["A-1", "B2", "A-1"],
            "value": [1.0, 5.0, 2.0],
            "flag": [True, False, True],
        }
    )
    contract = contract_from_mapping(
        {
            "name": "Rules",
            "rules": [
                {"column": "code", "rule": "regex", "value": "^[A-Z]-[0-9]$"},
                {"column": "value", "rule": "max", "value": 4},
                {"column": "flag", "rule": "type", "value": "boolean"},
                {"column": "code", "rule": "unique", "severity": "warning"},
            ],
        }
    )
    result = validate_contract(frame, contract)
    assert not result.passed
    assert any(violation.code == "REGEX" for violation in result.violations)
    assert any(violation.code == "RANGE" for violation in result.violations)
    assert any(violation.severity == "warning" for violation in result.violations)

    clean = pd.DataFrame({"code": ["A-1"], "value": [1.0], "flag": [True]})
    clean_result = validate_contract(
        clean,
        contract_from_mapping(
            {
                "name": "Clean rules",
                "rules": [
                    {"column": "code", "rule": "regex", "value": "^[A-Z]-[0-9]$"},
                    {"column": "value", "rule": "max", "value": 4},
                    {"column": "flag", "rule": "type", "value": "boolean"},
                ],
            }
        ),
    )
    assert clean_result.passed


def test_violations_dataframe_has_counts_not_values() -> None:
    frame = pd.DataFrame({"id": [1, 1, None]})
    contract = contract_from_mapping(
        {"name": "Check", "rules": [{"column": "id", "rule": "unique"}]}
    )
    result = validate_contract(frame, contract)
    frame_out = violations_to_dataframe(result)
    assert "celdas_afectadas" in frame_out.columns
    assert "valor" not in frame_out.columns
    assert int(frame_out.loc[0, "celdas_afectadas"]) == 1


def test_app_extended_diagnostics_and_contracts_page(tmp_path, monkeypatch) -> None:
    from tests.test_app import _app, _click_demo, _go_to, _text

    at = _app(tmp_path, monkeypatch)
    _click_demo(at, "dirty")
    _go_to(at, "Data Profiling")
    text = _text(at)
    assert "Diagnóstico extendido" in text
    assert "Patrones de nulos" in text
    assert "Unicode y espacios" in text
    assert "Dispersión robusta (MAD)" in text
    assert not at.exception

    _go_to(at, "Contratos")
    text = _text(at)
    assert any(area.label == "JSON del contrato" for area in at.text_area)
    assert any(
        button.label == "Cargar plantilla de ejemplo"
        for button in at.button
    )
    assert "Contrato" in text or "contrato" in text.lower()
    assert not at.exception


def test_app_contract_validation_uses_current_frame(tmp_path, monkeypatch) -> None:
    from tests.test_app import _app, _go_to, _text

    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")
    clean = Path(__file__).resolve().parents[1] / "sample_data" / "clean_dataset.csv"
    at.file_uploader[0].set_value(
        [("clean_dataset.csv", clean.read_bytes(), "text/csv")]
    )
    at.run()
    next(
        button for button in at.button if button.label == "Ejecutar análisis"
    ).click().run()
    assert not at.exception

    _go_to(at, "Contratos")
    area = next(widget for widget in at.text_area if widget.label == "JSON del contrato")
    area.set_value(
        json.dumps(
            {
                "name": "Clean check",
                "rules": [
                    {"column": "id", "rule": "not_null"},
                    {"column": "id", "rule": "unique"},
                    {"column": "amount", "rule": "min", "value": 0},
                ],
            }
        )
    )
    at.run()
    next(
        button for button in at.button if button.label == "Validar contrato"
    ).click().run()
    text = _text(at)
    assert "pasó" in text.lower() or "No hay violaciones" in text
    assert not at.exception