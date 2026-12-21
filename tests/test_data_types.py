"""Tests for data-type validation and date format issues."""

from __future__ import annotations

import pandas as pd

from dqt.rules.data_types import DataTypeValidationRule


def _codes(frame: pd.DataFrame) -> list[str]:
    return [finding.finding.code for finding in DataTypeValidationRule().check(frame)]


def test_python_mixed_types() -> None:
    frame = pd.DataFrame({"value": [1, 2, "abc"]})

    findings = DataTypeValidationRule().check(frame)

    assert len(findings) == 1
    finding = findings[0].finding
    assert finding.code == "MIXED_DATA_TYPE"
    assert finding.column == "value"
    assert finding.affected_count == 1


def test_numeric_majority_with_invalid_value() -> None:
    frame = pd.DataFrame({"value": ["1", "2", "3", "4", "abc"]})

    findings = DataTypeValidationRule().check(frame)

    assert len(findings) == 1
    finding = findings[0].finding
    assert finding.code == "INVALID_DATA_TYPE"
    assert finding.affected_count == 1


def test_leading_zeros_are_text_not_numeric() -> None:
    frame = pd.DataFrame({"code": ["001", "002", "003"]})

    assert DataTypeValidationRule().check(frame) == []


def test_missing_numeric_values_are_not_invalid_types() -> None:
    frame = pd.DataFrame({"value": [1, 2, None, 4]})

    assert DataTypeValidationRule().check(frame) == []


def test_ambiguous_slash_dates() -> None:
    frame = pd.DataFrame({"date": ["01/02/2024", "03/04/2024"]})

    findings = DataTypeValidationRule().check(frame)

    assert len(findings) == 1
    assert findings[0].finding.code == "AMBIGUOUS_DATE_FORMAT"
    assert findings[0].finding.affected_count == 2


def test_inconsistent_date_formats() -> None:
    frame = pd.DataFrame({"date": ["2024-01-02", "03/04/2024"]})

    findings = DataTypeValidationRule().check(frame)

    assert len(findings) == 1
    assert findings[0].finding.code == "INCONSISTENT_DATE_FORMAT"
    assert findings[0].finding.affected_count == 2


def test_invalid_date_in_mostly_date_column() -> None:
    frame = pd.DataFrame(
        {"date": ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "not-a-date"]}
    )

    findings = DataTypeValidationRule().check(frame)

    assert len(findings) == 1
    assert findings[0].finding.code == "INVALID_DATA_TYPE"
    assert findings[0].finding.affected_count == 1


def test_clean_columns_have_no_data_type_findings() -> None:
    frame = pd.DataFrame(
        {
            "number": [1, 2, 3],
            "text": ["a", "b", "c"],
            "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
        }
    )

    assert DataTypeValidationRule().check(frame) == []