"""Heuristic quality score calculation.

The score is a transparent triage aid, not a certification of data quality.
"""

from __future__ import annotations

import pandas as pd

from .config import SCORE_WEIGHTS
from .models import QualityComponents
from .rules.engine import RuleOutcome


def _ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return max(0.0, min(1.0, numerator / denominator))


def compute_quality_components(
    frame: pd.DataFrame,
    outcome: RuleOutcome,
) -> QualityComponents:
    """Compute normalized components and the 0-100 score.

    Denominators:
    - N, T and C use all cells (rows x columns).
    - D uses all rows, counting only extra duplicate rows (not the first row
      of each duplicate group).

    Each category uses a disjoint mask, so the same cell/row is not counted
    twice within that category.
    """

    rows, columns = frame.shape
    total_cells = rows * columns

    missing_cells = int(outcome.missing_mask.to_numpy().sum())
    duplicate_rows = int(outcome.duplicate_row_mask.sum())
    invalid_cells = int(outcome.invalid_type_mask.to_numpy().sum())
    consistency_cells = int(outcome.consistency_mask.to_numpy().sum())

    missing_ratio = _ratio(missing_cells, total_cells)
    duplicate_ratio = _ratio(duplicate_rows, rows)
    invalid_type_ratio = _ratio(invalid_cells, total_cells)
    consistency_ratio = _ratio(consistency_cells, total_cells)

    missing_penalty = SCORE_WEIGHTS["missing"] * missing_ratio
    duplicate_penalty = SCORE_WEIGHTS["duplicates"] * duplicate_ratio
    invalid_type_penalty = SCORE_WEIGHTS["invalid_type"] * invalid_type_ratio
    consistency_penalty = SCORE_WEIGHTS["consistency"] * consistency_ratio

    score = 100.0 * (1.0 - missing_penalty - duplicate_penalty - invalid_type_penalty - consistency_penalty)
    score = max(0.0, min(100.0, score))

    return QualityComponents(
        missing_ratio=round(missing_ratio, 8),
        duplicate_ratio=round(duplicate_ratio, 8),
        invalid_type_ratio=round(invalid_type_ratio, 8),
        consistency_ratio=round(consistency_ratio, 8),
        missing_penalty=round(missing_penalty, 8),
        duplicate_penalty=round(duplicate_penalty, 8),
        invalid_type_penalty=round(invalid_type_penalty, 8),
        consistency_penalty=round(consistency_penalty, 8),
        score=round(score, 4),
    )