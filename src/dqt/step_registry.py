"""Single Source of Truth step registry for WolfKatharsis v2.0.0.

Provides canonical dataclasses for recording every cleaning step executed by
the live engine (`run_plan_on_copy`) and exposing identical structured metadata
through `/api/clean/preview`, `/api/clean/apply`, and exported scripts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

StepEffect = Literal["modify", "remove_rows", "flag", "review_only"]
_VALID_EFFECTS: frozenset[str] = frozenset({"modify", "remove_rows", "flag", "review_only"})


@dataclass
class CleaningStepRecord:
    """Canonical record for a single executed cleaning step."""

    step_id: str
    effect: StepEffect
    affected_rows: int = 0
    affected_columns: list[str] = field(default_factory=list)
    removed_row_indices: list[int] = field(default_factory=list)
    examples: list[dict[str, str]] = field(default_factory=list)
    rows_removed: int = 0

    def __post_init__(self) -> None:
        if self.effect not in _VALID_EFFECTS:
            raise ValueError(
                f"Invalid step effect {self.effect!r}; expected one of {sorted(_VALID_EFFECTS)}"
            )
        if not self.rows_removed and self.removed_row_indices:
            self.rows_removed = len(self.removed_row_indices)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StepExecutionSummary:
    """Collects ordered `CleaningStepRecord` entries for a pipeline run."""

    def __init__(self) -> None:
        self._records: list[CleaningStepRecord] = []

    def record(
        self,
        *,
        step_id: str,
        effect: StepEffect,
        affected_rows: int = 0,
        affected_columns: list[str] | None = None,
        removed_row_indices: list[int] | None = None,
        examples: list[dict[str, str]] | None = None,
        rows_removed: int | None = None,
    ) -> CleaningStepRecord:
        removed = list(removed_row_indices or [])
        computed_removed = rows_removed if rows_removed is not None else len(removed)
        entry = CleaningStepRecord(
            step_id=step_id,
            effect=effect,
            affected_rows=int(affected_rows),
            affected_columns=sorted({str(c) for c in (affected_columns or [])}),
            removed_row_indices=[int(i) for i in removed],
            examples=list(examples or [])[:3],
            rows_removed=int(computed_removed),
        )
        self._records.append(entry)
        return entry

    @property
    def records(self) -> list[CleaningStepRecord]:
        return list(self._records)

    def to_list(self) -> list[dict[str, Any]]:
        return [record.to_dict() for record in self._records]
