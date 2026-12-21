"""Tests for missing-value detection and the missing-values rule."""

from __future__ import annotations

import pandas as pd

from dqt.models import Severity
from dqt.profiling import missing_mask
from dqt.rules.missing_values import MissingValuesRule


def test_missing_mask_covers_nulls_empty_and_whitespace() -> None:
    frame = pd.DataFrame(
        {
            "a": [None, "", "   ", "0"],
            "b": ["x", "y", "z", "w"],
        }
    )

    mask = missing_mask(frame)

    assert mask["a"].tolist() == [True, True, True, False]
    assert not mask["b"].any()


def test_missing_rule_reports_per_column_and_severity() -> None:
    frame = pd.DataFrame(
        {
            "clean": ["a", "b", "c", "d"],
            "few": ["a", None, "c", "d"],
            "many": [None, None, "c", "d"],
        }
    )

    findings = {finding.finding.column: finding.finding for finding in MissingValuesRule().check(frame)}

    assert set(findings) == {"few", "many"}
    assert findings["few"].affected_count == 1
    assert findings["few"].severity == Severity.MEDIUM  # 25% -> >= 10%
    assert findings["many"].affected_count == 2
    assert findings["many"].severity == Severity.HIGH  # 50% -> >= 50%


def test_missing_rule_ignores_empty_frames() -> None:
    assert MissingValuesRule().check(pd.DataFrame()) == []