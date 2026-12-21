"""Base classes and helpers for reusable quality rules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..models import Finding, Severity


@dataclass
class RuleFinding:
    """A rule result plus the exact masks used to compute it."""

    finding: Finding
    cell_mask: pd.DataFrame | None = None
    row_mask: pd.Series | None = None


class Rule(ABC):
    """Interface implemented by every data-quality check."""

    code: str
    name: str
    category: str
    severity: Severity

    @abstractmethod
    def check(self, frame: pd.DataFrame) -> list[RuleFinding]:
        """Return findings for the provided dataframe."""


def _row_indices(mask: pd.Series, limit: int = 100) -> tuple[tuple[int, ...], bool]:
    positions = np.flatnonzero(mask.fillna(False).to_numpy(dtype=bool))
    return tuple(int(position) for position in positions[:limit]), len(positions) > limit


def build_finding(
    *,
    code: str,
    rule_name: str,
    category: str,
    column: str | None,
    severity: Severity,
    affected_count: int,
    description: str,
    explanation: str,
    recommendation: str,
    row_mask: pd.Series | None = None,
    key_columns: tuple[str, ...] = (),
) -> Finding:
    """Create a finding and attach at most the first 100 row positions."""

    if row_mask is None:
        row_indices, truncated = (), False
    else:
        row_indices, truncated = _row_indices(row_mask)

    return Finding(
        code=code,
        rule_name=rule_name,
        category=category,
        column=column,
        severity=severity,
        affected_count=int(affected_count),
        description=description,
        explanation=explanation,
        recommendation=recommendation,
        row_indices=row_indices,
        rows_truncated=truncated,
        key_columns=key_columns,
    )