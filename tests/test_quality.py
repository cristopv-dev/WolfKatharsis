"""Tests for the heuristic score and non-double-counting guarantees."""

from __future__ import annotations

import pandas as pd
import pytest


def test_score_formula_and_denominators(analyze_frame) -> None:
    frame = pd.DataFrame(
        {
            "a": [1, 1, 1],
            "b": [None, "x", "x"],
        }
    )

    result = analyze_frame(frame)
    components = result.components

    # Weights must stay in sync with src/dqt/config.py SCORE_WEIGHTS (missing=0.25, duplicates=0.30)
    expected_score = 100 * (1 - 0.25 * (1 / 6) - 0.30 * (1 / 3))
    assert components.missing_ratio == pytest.approx(1 / 6)
    assert components.duplicate_ratio == pytest.approx(1 / 3)
    assert components.invalid_type_ratio == 0.0
    assert components.consistency_ratio == 0.0
    assert components.score == pytest.approx(expected_score, abs=0.01)


def test_missing_whitespace_is_not_counted_as_format(analyze_frame) -> None:
    frame = pd.DataFrame({"value": [" ", "b"]})

    result = analyze_frame(frame)

    assert result.components.missing_ratio == pytest.approx(0.5)
    assert result.components.consistency_ratio == 0.0
    assert result.components.score == pytest.approx(100 * (1 - 0.25 * 0.5))  # 87.5 con missing=0.25


def test_clean_frame_scores_one_hundred(analyze_frame, clean_frame) -> None:
    result = analyze_frame(clean_frame)

    assert result.components.score == 100.0
    assert result.components.missing_ratio == 0.0
    assert result.components.duplicate_ratio == 0.0
    assert result.components.invalid_type_ratio == 0.0
    assert result.components.consistency_ratio == 0.0