"""Tests for exact and partial duplicate detection."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from dqt.application.analyze import analyze_source
from dqt.rules.duplicates import (
    DuplicateRecordsRule,
    FuzzyEntityDuplicatesRule,
    PossibleKeyDuplicatesRule,
)

ROOT = Path(__file__).resolve().parents[1]
DIRTY_SAMPLE = ROOT / "sample_data" / "dirty_dataset.csv"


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


def test_fuzzy_entity_duplicates_flag_companies_but_not_homonyms() -> None:
    from dqt.rules.engine import run_rules

    frame = pd.DataFrame(
        {
            "company_name": [
                "Servicios Integrales Mendoza Ltda.",
                "Servicios Integrales Mendozza S.A.",
            ],
            "full_name": ["María López", "Maria Lopez"],
        }
    )

    findings = FuzzyEntityDuplicatesRule().check(frame)

    assert len(findings) == 1
    finding = findings[0].finding
    assert finding.code == "FUZZY_DUPLICATE_ENTITY"
    assert finding.column == "company_name"
    assert finding.row_indices == (1,)
    assert "evidencia" in finding.description.lower()
    assert "no elimina" in finding.recommendation.lower()
    assert any(
        item.code == "FUZZY_DUPLICATE_ENTITY"
        for item in run_rules(frame).findings
    )


def test_fuzzy_entity_duplicate_threshold_is_configurable() -> None:
    frame = pd.DataFrame(
        {
            "empresa": [
                "Comercializadora Pérez Ltda.",
                "Com. Perez Limitada",
            ]
        }
    )

    assert FuzzyEntityDuplicatesRule(threshold=100).check(frame)[0].finding.row_indices == (
        1,
    )

    try:
        FuzzyEntityDuplicatesRule(threshold=101)
    except ValueError as exc:
        assert "entre 0 y 100" in str(exc)
    else:
        raise AssertionError("El umbral fuera de rango debe rechazarse.")


def test_possible_duplicate_keys_are_capped_and_summarized() -> None:
    result = analyze_source(DIRTY_SAMPLE)
    keys = [f for f in result.findings if f.code == "POSSIBLE_DUPLICATE_KEY"]
    summary = [
        f for f in result.findings if f.code == "POSSIBLE_DUPLICATE_KEY_SUMMARY"
    ]

    assert len(keys) <= 3
    assert len(summary) == 1
    assert "Se evaluaron" in summary[0].description
    assert "se muestran 3" in summary[0].description
    assert "se omiten 12 combinaciones son redundantes" in summary[0].description