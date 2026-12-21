"""Tests for exact and partial duplicate detection."""

from __future__ import annotations

import pandas as pd

from dqt.rules.duplicates import DuplicateRecordsRule, PossibleKeyDuplicatesRule


def test_exact_duplicates_count_only_extra_rows() -> None:
    frame = pd.DataFrame(
        {
            "id": [1, 1, 2],
            "name": ["a", "a", "b"],
        }
    )

    findings = DuplicateRecordsRule().check(frame)

    assert len(findings) == 1
    finding = findings[0].finding
    assert finding.code == "DUPLICATES_EXACT"
    assert finding.affected_count == 1
    assert finding.row_indices == (1,)


def test_partial_duplicates_are_reported_as_possible_keys() -> None:
    frame = pd.DataFrame(
        {
            "first": ["J", "J", "K"],
            "last": ["A", "A", "B"],
            "city": ["X", "X", "Y"],
            "code": ["1", "2", "3"],
        }
    )

    assert DuplicateRecordsRule().check(frame) == []

    findings = PossibleKeyDuplicatesRule().check(frame)
    keys = {frozenset(finding.finding.key_columns): finding.finding.affected_count for finding in findings}

    assert keys.get(frozenset({"first", "last"})) == 1
    assert keys.get(frozenset({"first", "city"})) == 1


def test_no_duplicates() -> None:
    frame = pd.DataFrame(
        {
            "id": [1, 2, 3],
            "name": ["a", "b", "c"],
        }
    )

    assert DuplicateRecordsRule().check(frame) == []
    assert PossibleKeyDuplicatesRule().check(frame) == []


def test_three_duplicate_rows_count_two_extras() -> None:
    frame = pd.DataFrame(
        {
            "id": [1, 1, 1],
            "name": ["a", "a", "a"],
        }
    )

    findings = DuplicateRecordsRule().check(frame)

    assert len(findings) == 1
    assert findings[0].finding.affected_count == 2
    assert findings[0].finding.row_indices == (1, 2)