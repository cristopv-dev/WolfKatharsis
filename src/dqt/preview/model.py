"""Preview data models (aggregate counts plus bounded examples)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..pipeline.plan import Plan, PlanValidationResult


@dataclass(frozen=True)
class PreviewExample:
    """One bounded before/after example; values are intentional in preview only."""

    operation_index: int
    operation_id: str
    row_index: Any
    column: str
    before: Any
    after: Any


@dataclass(frozen=True)
class ColumnChange:
    """A schema change, optionally with why it happened."""

    old: str
    new: str
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class OperationPreview:
    """Preview impact for one operation."""

    operation_index: int
    operation_id: str
    name: str
    risk: str
    reversible: bool
    affected_rows: int
    affected_cells: int
    column_changes: tuple[ColumnChange, ...] = ()
    examples: tuple[PreviewExample, ...] = ()


@dataclass(frozen=True)
class PreviewResult:
    """A non-mutating preview of a plan against a frame."""

    plan: Plan
    validation: PlanValidationResult
    operations: tuple[OperationPreview, ...] = ()
    affected_rows: int = 0
    affected_cells: int = 0
    column_changes: tuple[ColumnChange, ...] = ()
    risks: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    examples: tuple[PreviewExample, ...] = ()
    frame_fingerprint: str = ""
    preview_hash: str = ""
    error: str | None = None