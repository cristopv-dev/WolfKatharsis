"""Tests for format consistency and constant columns."""

from __future__ import annotations

import pandas as pd

from dqt.rules.constant_columns import ConstantColumnsRule
from dqt.rules.consistency import FormatConsistencyRule


def _codes(frame: pd.DataFrame) -> list[str]:
    return [finding.finding.code for finding in FormatConsistencyRule().check(frame)]


def test_leading_and_trailing_spaces() -> None:
    frame = pd.DataFrame({"value": [" a ", "b", "c"]})

    findings = FormatConsistencyRule().check(frame)

    assert len(findings) == 1
    assert findings[0].finding.code == "FORMAT_INCONSISTENCIES"
    assert findings[0].finding.affected_count == 1


def test_case_inconsistency() -> None:
    frame = pd.DataFrame({"value": ["NY", "ny", "CA", "ca"]})

    findings = FormatConsistencyRule().check(frame)

    assert len(findings) == 1
    assert findings[0].finding.affected_count == 4


def test_numeric_format_heterogeneity() -> None:
    frame = pd.DataFrame({"value": ["1,234", "234", "2,000"]})

    findings = FormatConsistencyRule().check(frame)

    assert len(findings) == 1
    assert findings[0].finding.affected_count == 2


def test_clean_text_has_no_format_findings() -> None:
    frame = pd.DataFrame({"value": ["a", "b", "c"]})

    assert FormatConsistencyRule().check(frame) == []


def test_constant_column() -> None:
    frame = pd.DataFrame({"value": ["x", "x", "x"]})

    findings = ConstantColumnsRule().check(frame)

    assert len(findings) == 1
    finding = findings[0].finding
    assert finding.code == "CONSTANT_COLUMN"
    assert finding.severity.value == "info"
    assert finding.affected_count == 3