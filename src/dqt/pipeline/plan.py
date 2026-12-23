"""Declarative transformation plans and their lifecycle."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from types import MappingProxyType
from typing import Any, Mapping

import pandas as pd

from ..operations.comparability import find_uncomparable_object
from ..operations.registry import get_operation, validate_params_for
from ..operations.spec import OperationParamError, validate_params
from ..operations.text import build_column_rename_map


class PlanError(ValueError):
    """Base error for invalid transformation plans."""


class PlanValidationError(PlanError):
    """Raised when a plan definition is structurally invalid."""

    def __init__(self, issues: tuple["PlanValidationIssue", ...]):
        self.issues = issues
        super().__init__("; ".join(issue.message for issue in issues))


class PlanStateError(PlanError):
    """Raised when a plan is not in a state that allows the operation."""


class ApprovalError(PlanError):
    """Raised when approval is missing or does not match the plan."""


class PlanStatus(str, Enum):
    DRAFT = "draft"
    APPLIED = "applied"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass(frozen=True)
class OperationStep:
    """One operation and its validated parameters in a plan."""

    operation_id: str
    params: Mapping[str, Any]


@dataclass
class Plan:
    """A reproducible description of ordered transformations.

    The content (name/operations) is hashed separately from the lifecycle
    status. Status is mutable so a failed or applied plan cannot be silently
    reused; callers must use the plan updated by the engine.
    """

    plan_id: str
    name: str
    operations: tuple[OperationStep, ...]
    created_at: datetime
    status: PlanStatus = PlanStatus.DRAFT

    @property
    def content_hash(self) -> str:
        """Hash the plan definition (name/operations), excluding status/time."""

        payload = {
            "name": self.name,
            "operations": [
                {
                    "operation_id": step.operation_id,
                    "params": step.params,
                }
                for step in self.operations
            ],
        }
        raw = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            default=_json_default,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Approval:
    """Explicit user approval bound to one plan version and dataset preview."""

    plan_id: str
    content_hash: str
    approved_by: str
    approved_at: datetime
    preview_hash: str
    frame_fingerprint: str


@dataclass(frozen=True)
class PlanValidationIssue:
    code: str
    message: str
    operation_index: int | None = None


@dataclass(frozen=True)
class PlanValidationResult:
    plan: Plan
    errors: tuple[PlanValidationIssue, ...] = ()
    warnings: tuple[PlanValidationIssue, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.errors


def _column_params(spec_id: str, params: Mapping[str, Any]) -> list[str] | None:
    if spec_id == "normalize_columns":
        columns = params.get("columns")
        return None if columns is None else list(columns)
    if spec_id == "convert_types":
        column = params.get("column")
        return [str(column)] if column is not None else None
    columns = params.get("columns")
    return list(columns) if columns is not None else None


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze_value(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_value(item) for item in value)
    return value


def _json_default(value: Any) -> Any:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, tuple):
        return list(value)
    return str(value)


def create_plan(mapping: Mapping[str, Any]) -> Plan:
    """Create and structurally validate a plan from a mapping/JSON object.

    Column existence is checked later with ``validate_plan(plan, frame)`` because
    a plan is independent of the dataset it will be applied to.
    """

    if not isinstance(mapping, Mapping):
        raise PlanValidationError(
            (PlanValidationIssue("PLAN_INVALID", "El plan debe ser un objeto JSON."),)
        )

    raw_operations = mapping.get("operations")
    if not isinstance(raw_operations, list) or not raw_operations:
        raise PlanValidationError(
            (
                PlanValidationIssue(
                    "OPERATIONS_REQUIRED",
                    "El plan necesita una lista no vacía de operaciones.",
                ),
            )
        )

    issues: list[PlanValidationIssue] = []
    steps: list[OperationStep] = []
    for index, raw in enumerate(raw_operations):
        if not isinstance(raw, Mapping):
            issues.append(
                PlanValidationIssue(
                    "OPERATION_INVALID",
                    f"La operación {index + 1} debe ser un objeto JSON.",
                    index,
                )
            )
            continue
        operation_id = raw.get("operation_id") or raw.get("operation")
        if not isinstance(operation_id, str) or not operation_id.strip():
            issues.append(
                PlanValidationIssue(
                    "OPERATION_ID_INVALID",
                    f"La operación {index + 1} necesita un 'operation_id' válido.",
                    index,
                )
            )
            continue
        params = raw.get("params", {})
        if not isinstance(params, Mapping):
            issues.append(
                PlanValidationIssue(
                    "PARAMS_INVALID",
                    f"Los parámetros de la operación {index + 1} deben ser un objeto.",
                    index,
                )
            )
            continue
        try:
            validated = validate_params_for(operation_id, params)
        except OperationParamError as exc:
            issues.append(
                PlanValidationIssue(
                    "PARAMS_INVALID",
                    f"Operación {index + 1} ({operation_id}): {exc}",
                    index,
                )
            )
            continue
        steps.append(
            OperationStep(
                operation_id=operation_id,
                params=MappingProxyType(
                    {key: _freeze_value(value) for key, value in validated.items()}
                ),
            )
        )

    if issues:
        raise PlanValidationError(tuple(issues))

    name = str(mapping.get("name") or "Plan de transformación")
    return Plan(
        plan_id=str(uuid.uuid4()),
        name=name,
        operations=tuple(steps),
        created_at=datetime.now().astimezone(),
    )


def validate_plan(plan: Plan, frame: pd.DataFrame) -> PlanValidationResult:
    """Validate a plan against a concrete frame (columns and static rules)."""

    errors: list[PlanValidationIssue] = []
    warnings: list[PlanValidationIssue] = []

    duplicates = frame.columns[frame.columns.duplicated()].unique().tolist()
    if duplicates:
        errors.append(
            PlanValidationIssue(
                "DUPLICATE_COLUMNS",
                "El frame contiene columnas duplicadas: "
                + ", ".join(repr(str(column)) for column in duplicates)
                + ". Resuélvelas antes de aplicar un plan.",
            )
        )

    uncomparable = find_uncomparable_object(frame)
    if uncomparable:
        errors.append(
            PlanValidationIssue(
                "UNCOMPARABLE_OBJECT",
                uncomparable,
            )
        )

    if not plan.operations:
        errors.append(
            PlanValidationIssue("OPERATIONS_REQUIRED", "El plan no tiene operaciones.")
        )

    for index, step in enumerate(plan.operations):
        try:
            spec = get_operation(step.operation_id)
            params = validate_params(spec, step.params)
        except (PlanError, OperationParamError) as exc:
            errors.append(
                PlanValidationIssue(
                    "OPERATION_INVALID",
                    f"Operación {index + 1}: {exc}",
                    index,
                )
            )
            continue

        columns = _column_params(spec.id, params)
        if columns is not None:
            missing = [column for column in columns if column not in frame.columns]
            if missing:
                errors.append(
                    PlanValidationIssue(
                        "COLUMN_MISSING",
                        f"Operación {index + 1} («{spec.id}») referencia columnas "
                        f"inexistentes: {', '.join(missing)}.",
                        index,
                    )
                )

        if spec.id == "normalize_columns":
            _, collisions = build_column_rename_map(
                frame,
                None if params.get("columns") is None else list(params["columns"]),
                form=str(params.get("form", "none")),
                lowercase=bool(params.get("lowercase", False)),
            )
            if collisions:
                warnings.append(
                    PlanValidationIssue(
                        "COLUMN_COLLISION",
                        f"Operación {index + 1} genera {len(collisions)} cambio(s) "
                        "de nombre; revisa sufijos y dependencias.",
                        index,
                    )
                )

        if spec.risk in {"medium", "high"}:
            warnings.append(
                PlanValidationIssue(
                    "RISK",
                    f"Operación {index + 1} («{spec.id}») tiene riesgo {spec.risk}.",
                    index,
                )
            )
        if not spec.reversible:
            warnings.append(
                PlanValidationIssue(
                    "NOT_REVERSIBLE",
                    f"Operación {index + 1} («{spec.id}») no es reversible en la copia.",
                    index,
                )
            )

    return PlanValidationResult(plan=plan, errors=tuple(errors), warnings=tuple(warnings))


def cancel_plan(plan: Plan) -> Plan:
    """Cancel a draft plan in place and return it."""

    if plan.status != PlanStatus.DRAFT:
        raise PlanStateError("Solo los planes en borrador pueden cancelarse.")
    plan.status = PlanStatus.CANCELLED
    return plan