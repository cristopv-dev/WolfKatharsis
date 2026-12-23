"""Build a preview by applying the plan to an internal copy.

The original DataFrame is never passed to an operation. Preview is therefore a
simulation: it returns counts and bounded examples, not a committed result.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

import pandas as pd

from ..operations.copying import deep_copy_frame
from ..operations.registry import apply_operation, get_operation
from ..operations.text import build_column_rename_map
from ..pipeline.plan import Plan, PlanValidationIssue, validate_plan
from .binding import FrameFingerprintError, frame_fingerprint, preview_hash
from .model import ColumnChange, OperationPreview, PreviewExample, PreviewResult


def _value_mask(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    if before.columns.equals(after.columns):
        left = before
        right = after
    elif set(before.columns) == set(after.columns) and before.index.equals(after.index):
        # Column order changed but names are the same: align by name.
        left = before
        right = after
    elif (
        len(before) == len(after)
        and before.index.equals(after.index)
        and len(before.columns) == len(after.columns)
    ):
        # Schema changed (typically renames). Align positionally so a renamed
        # column is not compared against an unrelated column that happens to
        # share its new name.
        left = pd.DataFrame(
            before.to_numpy(dtype=object),
            index=before.index,
            columns=range(len(before.columns)),
        )
        right = pd.DataFrame(
            after.to_numpy(dtype=object),
            index=after.index,
            columns=range(len(after.columns)),
        )
    else:
        common = [column for column in before.columns if column in after.columns]
        if not common:
            return pd.DataFrame(False, index=before.index, columns=[])
        left = before[common]
        right = after[common]

    mask = left.ne(right)
    mask = mask & ~(left.isna() & right.isna())
    return mask.fillna(False).astype(bool)


def _column_changes(
    before: pd.DataFrame,
    after: pd.DataFrame,
) -> tuple[ColumnChange, ...]:
    old = list(before.columns)
    new = list(after.columns)
    if len(old) == len(new) and before.index.equals(after.index):
        changes: list[ColumnChange] = []
        for old_column, new_column in zip(old, new):
            if old_column == new_column:
                continue
            reasons = ("reordered",) if set(old) == set(new) else ("renamed",)
            changes.append(ColumnChange(str(old_column), str(new_column), reasons))
        return tuple(changes)

    changes = []
    for column in old:
        if column not in new:
            changes.append(ColumnChange(str(column), "<removed>", ("removed",)))
    for column in new:
        if column not in old:
            changes.append(ColumnChange("<new>", str(column), ("added",)))
    return tuple(changes)


def _normalize_column_changes(
    before: pd.DataFrame,
    params: Mapping[str, Any],
) -> tuple[ColumnChange, ...]:
    columns = params.get("columns")
    _, collisions = build_column_rename_map(
        before,
        None if columns is None else list(columns),
        form=str(params.get("form", "none")),
        lowercase=bool(params.get("lowercase", False)),
    )
    return tuple(
        ColumnChange(
            str(item["column"]),
            str(item["new_name"]),
            tuple(str(reason) for reason in item["reasons"].split(", ")),
        )
        for item in collisions
    )


def _examples(
    before: pd.DataFrame,
    after: pd.DataFrame,
    mask: pd.DataFrame,
    step_index: int,
    operation_id: str,
    limit: int,
) -> tuple[PreviewExample, ...]:
    examples: list[PreviewExample] = []
    for row_position, row_index in enumerate(mask.index):
        for column_position, column in enumerate(mask.columns):
            if bool(mask.iat[row_position, column_position]):
                examples.append(
                    PreviewExample(
                        operation_index=step_index,
                        operation_id=operation_id,
                        row_index=row_index,
                        column=str(column),
                        before=before.iat[row_position, column_position],
                        after=after.iat[row_position, column_position],
                    )
                )
                if len(examples) >= limit:
                    return tuple(examples)
    return tuple(examples)


def _operation_preview(
    before: pd.DataFrame,
    after: pd.DataFrame,
    step_index: int,
    operation_id: str,
    name: str,
    risk: str,
    reversible: bool,
    limit: int,
    column_changes: tuple[ColumnChange, ...] | None = None,
) -> OperationPreview:
    mask = _value_mask(before, after)
    examples = _examples(
        before,
        after,
        mask,
        step_index,
        operation_id,
        limit,
    )
    return OperationPreview(
        operation_index=step_index,
        operation_id=operation_id,
        name=name,
        risk=risk,
        reversible=reversible,
        affected_rows=int(mask.any(axis=1).sum()) if len(mask.columns) else 0,
        affected_cells=int(mask.to_numpy().sum()),
        column_changes=column_changes
        if column_changes is not None
        else _column_changes(before, after),
        examples=examples,
    )


def build_preview(
    plan: Plan,
    frame: pd.DataFrame,
    *,
    max_examples: int = 5,
    max_total_examples: int = 20,
    mask_examples: bool = False,
) -> PreviewResult:
    """Return what a plan would change without mutating ``frame`` or files."""

    try:
        fingerprint = frame_fingerprint(frame)
        bound_hash = preview_hash(plan, fingerprint)
    except FrameFingerprintError as exc:
        validation = validate_plan(plan, frame)
        return PreviewResult(
            plan=plan,
            validation=validation,
            frame_fingerprint="",
            preview_hash="",
            error=f"No se puede calcular una huella determinista del frame: {exc}",
        )

    validation = validate_plan(plan, frame)
    if not validation.passed:
        return PreviewResult(
            plan=plan,
            validation=validation,
            frame_fingerprint=fingerprint,
            preview_hash=bound_hash,
            error="El plan no pasa la validación.",
        )

    try:
        working = deep_copy_frame(frame)
    except Exception as exc:
        return PreviewResult(
            plan=plan,
            validation=validation,
            frame_fingerprint=fingerprint,
            preview_hash=bound_hash,
            error=f"No se pudo aislar una copia del frame: {exc}",
        )

    operation_previews: list[OperationPreview] = []
    examples: list[PreviewExample] = []

    for index, step in enumerate(plan.operations):
        spec = get_operation(step.operation_id)
        try:
            before = deep_copy_frame(working)
            after = apply_operation(step.operation_id, working, step.params)
        except Exception as exc:
            issue = PlanValidationIssue(
                "EXECUTION_ERROR",
                f"Operación {index + 1} («{step.operation_id}») falló: {exc}",
                index,
            )
            failed_validation = replace(
                validation,
                errors=validation.errors + (issue,),
            )
            return PreviewResult(
                plan=plan,
                validation=failed_validation,
                operations=tuple(operation_previews),
                frame_fingerprint=fingerprint,
                preview_hash=bound_hash,
                error=str(exc),
            )

        preview = _operation_preview(
            before,
            after,
            index,
            step.operation_id,
            spec.name,
            spec.risk,
            spec.reversible,
            max_examples,
            _normalize_column_changes(before, step.params)
            if step.operation_id == "normalize_columns"
            else None,
        )
        operation_previews.append(preview)
        examples.extend(preview.examples)
        working = after

    final_mask = _value_mask(frame, working)
    final_changes = _column_changes(frame, working)
    risks = tuple(
        f"{get_operation(step.operation_id).risk}: {step.operation_id}"
        for step in plan.operations
    )
    warnings = tuple(issue.message for issue in validation.warnings)
    if not all(get_operation(step.operation_id).reversible for step in plan.operations):
        warnings = warnings + (
            "El plan incluye operaciones no reversibles en la copia; "
            "el frame original permanece intacto.",
        )

    selected_examples = tuple(
        examples[
            : max(0, min(max_examples * len(plan.operations), max_total_examples))
        ]
    )
    if mask_examples:
        selected_examples = tuple(
            replace(example, before="***", after="***")
            for example in selected_examples
        )

    return PreviewResult(
        plan=plan,
        validation=validation,
        operations=tuple(operation_previews),
        affected_rows=int(final_mask.any(axis=1).sum()) if len(final_mask.columns) else 0,
        affected_cells=int(final_mask.to_numpy().sum()),
        column_changes=final_changes,
        risks=risks,
        warnings=warnings,
        examples=selected_examples,
        frame_fingerprint=fingerprint,
        preview_hash=bound_hash,
    )