"""Safe execution of plans on independent copies with post-validation and audit."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Mapping

import pandas as pd

from ..audit.store import AuditRecord, AuditStore, OperationAudit
from ..operations.copying import deep_copy_frame
from ..operations.registry import apply_operation, get_operation
from ..operations.spec import OperationError
from ..preview.binding import FrameFingerprintError, frame_fingerprint, preview_hash
from ..pipeline.plan import (
    Approval,
    ApprovalError,
    OperationStep,
    Plan,
    PlanStatus,
    PlanStateError,
    validate_plan,
)
from ..profiling.statistics import missing_mask


class PostApplyValidationError(ValueError):
    """Raised when the resulting copy fails post-validation."""


class TransformExecutionError(ValueError):
    """Raised when execution fails without modifying the source frame."""


@dataclass(frozen=True)
class PostApplyValidation:
    passed: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class ApplyResult:
    frame: pd.DataFrame
    plan: Plan
    audit: AuditRecord
    validation: PostApplyValidation


def _operation_columns(
    step: OperationStep,
    frame: pd.DataFrame,
) -> list[str]:
    # Kept deliberately simple: operations address explicit columns or all
    # columns for normalize_columns.
    params = step.params
    if "columns" in params:
        columns = params.get("columns")
        return list(columns) if columns is not None else list(frame.columns)
    if "column" in params and params.get("column") is not None:
        return [str(params["column"])]
    return []


def _operation_audit(step: OperationStep, spec) -> OperationAudit:
    return OperationAudit(
        operation_id=step.operation_id,
        name=spec.name,
        params=dict(step.params),
        risk=spec.risk,
        reversible=spec.reversible,
    )


def _base_audit(
    plan: Plan,
    frame: pd.DataFrame,
    audit_id: str,
    status: str = "failed",
    error: str | None = None,
) -> AuditRecord:
    operations = []
    columns = []
    for step in plan.operations:
        spec = get_operation(step.operation_id)
        operations.append(_operation_audit(step, spec))
        columns.extend(_operation_columns(step, frame))
    # Deduplicate while preserving order.
    unique_columns = tuple(dict.fromkeys(columns))
    return AuditRecord(
        audit_id=audit_id,
        plan_id=plan.plan_id,
        plan_name=plan.name,
        created_at=datetime.now().astimezone(),
        applied_at=None,
        status=status,
        operations=tuple(operations),
        columns_affected=unique_columns,
        rows_before=int(len(frame)),
        rows_after=None,
        cells_before=int(frame.shape[0] * frame.shape[1]),
        cells_after=None,
        post_validation=None,
        error=error,
    )


def sanitize_error(exc: Exception) -> str:
    """Return a safe audit message, never an arbitrary exception payload."""

    if isinstance(exc, (OperationError, PostApplyValidationError)):
        return str(exc)
    return "Error inesperado en la ejecución."


def _record_failure(
    plan: Plan,
    frame: pd.DataFrame,
    audit_store: AuditStore | None,
    error: str,
) -> None:
    if audit_store is None:
        return
    try:
        audit_store.record(
            _base_audit(
                plan,
                frame,
                audit_id=f"audit-{plan.plan_id}-{uuid.uuid4()}",
                status="failed",
                error=error,
            )
        )
    except Exception:
        # Never let audit persistence hide the original execution failure.
        pass


def validate_after(
    plan: Plan,
    before: pd.DataFrame,
    after: pd.DataFrame,
) -> PostApplyValidation:
    """Check that execution preserved rows/columns and did not add missing cells."""

    errors: list[str] = []
    warnings: list[str] = []

    if len(before) != len(after):
        errors.append("El número de filas cambió durante la ejecución.")
    if before.shape[1] != after.shape[1]:
        errors.append("El número de columnas cambió durante la ejecución.")
    if after.columns.duplicated().any():
        errors.append("El resultado contiene columnas duplicadas.")

    missing_before = int(missing_mask(before).sum().sum())
    missing_after = int(missing_mask(after).sum().sum())
    if missing_before != missing_after:
        errors.append(
            "El número de celdas faltantes cambió durante la ejecución "
            f"({missing_before} -> {missing_after})."
        )

    try:
        expected = _apply_operations(plan, before)
        pd.testing.assert_frame_equal(after, expected, check_dtype=True)
    except Exception:
        errors.append(
            "El resultado no coincide con el resultado esperado del plan."
        )

    return PostApplyValidation(
        passed=not errors,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def _apply_operations(plan: Plan, frame: pd.DataFrame) -> pd.DataFrame:
    working = deep_copy_frame(frame)
    for step in plan.operations:
        working = apply_operation(step.operation_id, working, step.params)
    return working


def apply_plan(
    plan: Plan,
    frame: pd.DataFrame,
    approval: Approval,
    *,
    audit_store: AuditStore | None = None,
) -> ApplyResult:
    """Apply a draft plan to a copy only after matching explicit approval.

    The source frame is never modified. The plan object is consumed: success
    marks it APPLIED and any failure marks it FAILED, so neither can be
    accidentally executed again. Any failure aborts before returning a result
    and records a metadata-only audit entry when a store is supplied.
    """

    if plan.status != PlanStatus.DRAFT:
        raise PlanStateError("El plan no está en borrador y no puede ejecutarse.")
    if approval.plan_id != plan.plan_id:
        raise ApprovalError("La aprobación no corresponde a este plan.")
    if approval.content_hash != plan.content_hash:
        raise ApprovalError("La aprobación no coincide con la versión actual del plan.")
    if not approval.approved_by.strip():
        raise ApprovalError("Debe indicar quién aprueba la ejecución.")

    try:
        fingerprint = frame_fingerprint(frame)
    except FrameFingerprintError as exc:
        plan.status = PlanStatus.FAILED
        _record_failure(
            plan,
            frame,
            audit_store,
            f"No se puede calcular una huella determinista del frame: {exc}",
        )
        raise TransformExecutionError(
            f"No se puede calcular una huella determinista del frame: {exc}"
        ) from exc

    if approval.frame_fingerprint != fingerprint:
        raise ApprovalError("La aprobación no corresponde al dataset original.")
    if approval.preview_hash != preview_hash(plan, fingerprint):
        raise ApprovalError(
            "La aprobación no corresponde al preview exacto que se pretende ejecutar."
        )

    validation = validate_plan(plan, frame)
    if not validation.passed:
        plan.status = PlanStatus.FAILED
        _record_failure(
            plan,
            frame,
            audit_store,
            "El plan no pasa la validación: "
            + " ".join(issue.message for issue in validation.errors),
        )
        raise TransformExecutionError(
            "El plan no pasa la validación: "
            + " ".join(issue.message for issue in validation.errors)
        )

    try:
        base = _base_audit(
            plan,
            frame,
            audit_id=f"audit-{plan.plan_id}-{uuid.uuid4()}",
        )
        working = _apply_operations(plan, frame)
        validation = validate_after(plan, frame, working)
        if not validation.passed:
            raise PostApplyValidationError(
                "La validación posterior falló: " + " ".join(validation.errors)
            )

        audit = replace(
            base,
            status="applied",
            applied_at=datetime.now().astimezone(),
            rows_after=int(len(working)),
            cells_after=int(working.shape[0] * working.shape[1]),
            post_validation={
                "passed": validation.passed,
                "errors": list(validation.errors),
                "warnings": list(validation.warnings),
            },
            error=None,
        )
        if audit_store is not None:
            audit_store.record(audit)
        plan.status = PlanStatus.APPLIED
        return ApplyResult(
            frame=working,
            plan=plan,
            audit=audit,
            validation=validation,
        )
    except Exception as exc:
        plan.status = PlanStatus.FAILED
        message = sanitize_error(exc)
        _record_failure(plan, frame, audit_store, message)
        raise TransformExecutionError(message) from exc