"""Operation contracts and parameter validation for the transformation core."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, Mapping

import pandas as pd


OperationRisk = Literal["low", "medium", "high"]


class OperationError(ValueError):
    """Raised when an operation cannot be applied safely."""


class OperationParamError(OperationError):
    """Raised when operation parameters are missing or malformed."""


@dataclass(frozen=True)
class ParamSpec:
    """A validated parameter declaration for an operation."""

    name: str
    type: str
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] = ()
    description: str = ""
    min_items: int = 0
    max_items: int | None = None
    nullable: bool = False


@dataclass(frozen=True)
class OperationSpec:
    """Immutable declaration of one deterministic transformation."""

    id: str
    name: str
    description: str
    params: tuple[ParamSpec, ...]
    risk: OperationRisk
    reversible: bool
    recovery: str
    apply: Callable[[pd.DataFrame, Mapping[str, Any]], pd.DataFrame]
    requires: tuple[str, ...] = ()


def validate_params(
    spec: OperationSpec,
    raw: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Validate and fill defaults for one operation's parameters.

    Unknown keys and wrong types raise :class:`OperationParamError`. The
    returned dictionary is safe to hand to the operation implementation.
    """

    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise OperationParamError("Los parámetros de la operación deben ser un objeto.")

    declared = {param.name: param for param in spec.params}
    unknown = sorted(set(raw) - set(declared))
    if unknown:
        raise OperationParamError(
            f"Parámetros no válidos para «{spec.id}»: {', '.join(unknown)}."
        )

    params: dict[str, Any] = {}
    for param in spec.params:
        value = raw.get(param.name, param.default)
        if value is None:
            if param.required or not param.nullable:
                raise OperationParamError(
                    f"Falta el parámetro obligatorio «{param.name}» de «{spec.id}»."
                )
            params[param.name] = None
            continue

        if param.type == "string":
            if not isinstance(value, str) or not value.strip():
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» debe ser texto no vacío."
                )
            params[param.name] = value
        elif param.type == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» debe ser un entero."
                )
            params[param.name] = value
        elif param.type == "boolean":
            if not isinstance(value, bool):
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» debe ser booleano."
                )
            params[param.name] = value
        elif param.type == "choice":
            if not isinstance(value, str) or value not in param.choices:
                choices = ", ".join(param.choices)
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» debe ser uno de: {choices}."
                )
            params[param.name] = value
        elif param.type == "string_list":
            if not isinstance(value, (list, tuple)):
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» debe ser una lista de textos."
                )
            values = [item for item in value]
            if len(values) < param.min_items:
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» necesita al menos "
                    f"{param.min_items} valores."
                )
            if param.max_items is not None and len(values) > param.max_items:
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» admite como máximo "
                    f"{param.max_items} valores."
                )
            if any(not isinstance(item, str) or not item.strip() for item in values):
                raise OperationParamError(
                    f"El parámetro «{param.name}» de «{spec.id}» contiene un valor vacío."
                )
            params[param.name] = values
        else:  # pragma: no cover - defensive for future parameter types
            raise OperationParamError(
                f"Tipo de parámetro no soportado «{param.type}» en «{spec.id}»."
            )

    return params