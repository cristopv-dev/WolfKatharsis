"""Declarative data contracts and non-destructive validation.

Contracts are explicit user-supplied rules. Validation never modifies the
DataFrame and never feeds the heuristic Quality Score.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from ..profiling.statistics import is_date_like_value, missing_mask


class ContractError(ValueError):
    """Raised when a contract definition is malformed."""


class ContractSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class ContractRule:
    column: str
    rule: str
    value: Any = None
    severity: ContractSeverity | str = ContractSeverity.ERROR
    message: str = ""


@dataclass(frozen=True)
class DatasetContract:
    name: str
    rules: tuple[ContractRule, ...]
    version: str = "1.0"


@dataclass(frozen=True)
class ContractViolation:
    code: str
    column: str
    rule: str
    severity: str
    affected_count: int
    description: str
    explanation: str
    recommendation: str


@dataclass(frozen=True)
class ContractResult:
    contract_name: str
    checked_rules: int
    violations: tuple[ContractViolation, ...] = ()

    @property
    def passed(self) -> bool:
        return not any(
            violation.severity == ContractSeverity.ERROR.value
            for violation in self.violations
        )

    @property
    def errors(self) -> int:
        return sum(
            1
            for violation in self.violations
            if violation.severity == ContractSeverity.ERROR.value
        )

    @property
    def warnings(self) -> int:
        return sum(
            1
            for violation in self.violations
            if violation.severity == ContractSeverity.WARNING.value
        )

    @property
    def infos(self) -> int:
        return sum(
            1
            for violation in self.violations
            if violation.severity == ContractSeverity.INFO.value
        )


def _severity(value: ContractSeverity | str) -> str:
    text = value.value if isinstance(value, ContractSeverity) else str(value).lower()
    if text not in {item.value for item in ContractSeverity}:
        raise ContractError(f"Severidad no válida: {value}")
    return text


def contract_from_mapping(data: Mapping[str, Any]) -> DatasetContract:
    """Build a contract from a mapping/JSON object."""

    if not isinstance(data, Mapping):
        raise ContractError("El contrato debe ser un objeto JSON.")

    raw_rules = data.get("rules")
    if not isinstance(raw_rules, list):
        raise ContractError("El contrato necesita una lista 'rules'.")

    rules: list[ContractRule] = []
    for index, raw in enumerate(raw_rules, start=1):
        if not isinstance(raw, Mapping):
            raise ContractError(f"La regla {index} debe ser un objeto JSON.")
        column = raw.get("column")
        rule = raw.get("rule")
        if not isinstance(column, str) or not column.strip():
            raise ContractError(f"La regla {index} necesita un 'column' no vacío.")
        if not isinstance(rule, str) or not rule.strip():
            raise ContractError(f"La regla {index} necesita un 'rule' no vacío.")
        rules.append(
            ContractRule(
                column=column.strip(),
                rule=rule.strip().lower(),
                value=raw.get("value"),
                severity=_severity(raw.get("severity", ContractSeverity.ERROR)),
                message=str(raw.get("message", "")),
            )
        )

    return DatasetContract(
        name=str(data.get("name") or "Contrato"),
        version=str(data.get("version") or "1.0"),
        rules=tuple(rules),
    )


def load_contract(path: str | Path) -> DatasetContract:
    """Load a contract from a JSON file."""

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ContractError(f"JSON inválido: {exc}") from exc
    except OSError as exc:
        raise ContractError(f"No se pudo leer el contrato: {exc}") from exc
    return contract_from_mapping(data)


def _violation(
    *,
    code: str,
    rule: ContractRule,
    affected_count: int,
    description: str,
    explanation: str,
    recommendation: str,
) -> ContractViolation:
    return ContractViolation(
        code=code,
        column=rule.column,
        rule=rule.rule,
        severity=_severity(rule.severity),
        affected_count=max(0, int(affected_count)),
        description=rule.message or description,
        explanation=explanation,
        recommendation=recommendation,
    )


def _missing_mask(frame: pd.DataFrame, column: str) -> pd.Series:
    return missing_mask(frame)[column].fillna(False).astype(bool)


def _validate_numeric_rule(
    frame: pd.DataFrame,
    rule: ContractRule,
    *,
    lower: bool,
) -> int:
    if not isinstance(rule.value, (int, float)) or isinstance(rule.value, bool):
        raise ContractError(f"La regla {rule.rule} de «{rule.column}» necesita un numérico.")
    mask = _missing_mask(frame, rule.column)
    numeric = pd.to_numeric(frame[rule.column], errors="coerce")
    non_missing = ~mask
    non_numeric = non_missing & numeric.isna()
    if lower:
        out_of_range = numeric.notna() & (numeric < float(rule.value))
    else:
        out_of_range = numeric.notna() & (numeric > float(rule.value))
    return int((non_numeric | out_of_range).sum())


def _validate_allowed_values(frame: pd.DataFrame, rule: ContractRule) -> int:
    allowed = rule.value
    if not isinstance(allowed, (list, tuple, set)):
        raise ContractError(
            f"La regla allowed_values de «{rule.column}» necesita una lista de valores."
        )
    mask = _missing_mask(frame, rule.column)
    non_missing = ~mask
    return int((non_missing & ~frame[rule.column].isin(allowed)).sum())


def _validate_regex(frame: pd.DataFrame, rule: ContractRule) -> int:
    pattern = rule.value
    if not isinstance(pattern, str):
        raise ContractError(
            f"La regla regex de «{rule.column}» necesita un patrón de texto."
        )
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ContractError(f"RegExp inválido en «{rule.column}»: {exc}") from exc
    mask = _missing_mask(frame, rule.column)
    non_missing = ~mask

    def matches(value: object) -> bool:
        return isinstance(value, str) and re.fullmatch(pattern, value) is not None

    return int((non_missing & ~frame[rule.column].map(matches)).sum())


def _validate_type(frame: pd.DataFrame, rule: ContractRule) -> int:
    expected = rule.rule
    mask = _missing_mask(frame, rule.column)
    non_missing = ~mask
    series = frame[rule.column]

    if expected == "numeric":
        incompatible = non_missing & pd.to_numeric(series, errors="coerce").isna()
    elif expected == "datetime":
        incompatible = non_missing & ~series.map(
            lambda value: is_date_like_value(value)
        )
    elif expected == "boolean":
        incompatible = non_missing & ~series.map(
            lambda value: isinstance(value, (bool, bool)) or hasattr(value, "item")
            and isinstance(value.item(), bool)
        )
    elif expected == "text":
        incompatible = pd.Series(False, index=frame.index)
    else:
        raise ContractError(f"Tipo no válido en «{rule.column}»: {expected}")

    return int(incompatible.sum())


def validate_contract(
    frame: pd.DataFrame,
    contract: DatasetContract,
) -> ContractResult:
    """Validate a DataFrame against a contract without modifying it."""

    violations: list[ContractViolation] = []

    for rule in contract.rules:
        if rule.column not in frame.columns:
            violations.append(
                _violation(
                    code="COLUMN_MISSING",
                    rule=rule,
                    affected_count=len(frame),
                    description=f"La columna «{rule.column}» no existe.",
                    explanation=(
                        "El contrato referencia una columna que no está presente "
                        "en el dataset analizado."
                    ),
                    recommendation="Revisa el nombre de la columna o corrige el contrato.",
                )
            )
            continue

        try:
            if rule.rule == "not_null":
                affected = int(_missing_mask(frame, rule.column).sum())
                description = "Hay valores faltantes en una columna obligatoria."
                explanation = "El contrato exige que la columna no tenga nulos o cadenas vacías."
                recommendation = "Completa o elimina esos registros con una operación explícita."
                if affected:
                    violations.append(
                        _violation(
                            code="NOT_NULL",
                            rule=rule,
                            affected_count=affected,
                            description=description,
                            explanation=explanation,
                            recommendation=recommendation,
                        )
                    )
            elif rule.rule == "unique":
                affected = int(frame[rule.column].duplicated(keep="first").sum())
                description = "Hay valores duplicados en una columna clave."
                explanation = "El contrato exige unicidad de valores no nulos."
                recommendation = "Revisa los registros duplicados antes de usar la clave."
                if affected:
                    violations.append(
                        _violation(
                            code="UNIQUE",
                            rule=rule,
                            affected_count=affected,
                            description=description,
                            explanation=explanation,
                            recommendation=recommendation,
                        )
                    )
            elif rule.rule in {"min", "max"}:
                affected = _validate_numeric_rule(
                    frame, rule, lower=(rule.rule == "min")
                )
                if affected:
                    violations.append(
                        _violation(
                            code="RANGE",
                            rule=rule,
                            affected_count=affected,
                            description=(
                                f"Hay valores fuera del rango mínimo {rule.value} "
                                f"en «{rule.column}»."
                                if rule.rule == "min"
                                else f"Hay valores fuera del rango máximo {rule.value} "
                                f"en «{rule.column}»."
                            ),
                            explanation=(
                                "El contrato define un límite numérico y algunos "
                                "valores no son numéricos o quedan fuera del límite."
                            ),
                            recommendation=(
                                "Corrige los valores o ajusta el contrato con evidencia."
                            ),
                        )
                    )
            elif rule.rule == "allowed_values":
                affected = _validate_allowed_values(frame, rule)
                if affected:
                    violations.append(
                        _violation(
                            code="ALLOWED_VALUES",
                            rule=rule,
                            affected_count=affected,
                            description=f"Hay valores no permitidos en «{rule.column}».",
                            explanation=(
                                "El contrato define un catálogo de valores válidos."
                            ),
                            recommendation=(
                                "Usa uno de los valores permitidos o actualiza el catálogo."
                            ),
                        )
                    )
            elif rule.rule == "regex":
                affected = _validate_regex(frame, rule)
                if affected:
                    violations.append(
                        _violation(
                            code="REGEX",
                            rule=rule,
                            affected_count=affected,
                            description=f"Hay valores que no cumplen el patrón en «{rule.column}».",
                            explanation="El contrato define una expresión regular de validación.",
                            recommendation="Corrige los valores o revisa el patrón.",
                        )
                    )
            elif rule.rule == "type" or rule.rule in {"numeric", "datetime", "boolean", "text"}:
                expected = rule.value if rule.rule == "type" else rule.rule
                if not isinstance(expected, str):
                    raise ContractError(
                        f"La regla type de «{rule.column}» necesita un tipo en texto."
                    )
                affected = _validate_type(
                    frame,
                    ContractRule(
                        column=rule.column,
                        rule=expected,
                        severity=rule.severity,
                        message=rule.message,
                    ),
                )
                if affected:
                    violations.append(
                        _violation(
                            code="TYPE",
                            rule=rule,
                            affected_count=affected,
                            description=f"Hay valores incompatibles con el tipo {rule.rule} en «{rule.column}».",
                            explanation="El contrato declara un tipo esperado para la columna.",
                            recommendation="Convierte o corrige los valores con una operación explícita.",
                        )
                    )
            else:
                violations.append(
                    _violation(
                        code="UNKNOWN_RULE",
                        rule=rule,
                        affected_count=0,
                        description=f"Regla desconocida: {rule.rule}.",
                        explanation="El motor no implementa esta regla de contrato.",
                        recommendation="Usa una regla soportada o extiende el motor.",
                    )
                )
        except ContractError:
            raise
        except Exception as exc:  # pragma: no cover - defensive for bad data
            raise ContractError(
                f"No se pudo validar la regla {rule.rule} en «{rule.column}»: {exc}"
            ) from exc

    return ContractResult(
        contract_name=contract.name,
        checked_rules=len(contract.rules),
        violations=tuple(violations),
    )


def violations_to_dataframe(result: ContractResult) -> pd.DataFrame:
    """Return contract violations as a display-safe dataframe (counts only)."""

    return pd.DataFrame(
        [
            {
                "código": violation.code,
                "columna": violation.column,
                "regla": violation.rule,
                "severidad": violation.severity,
                "celdas_afectadas": violation.affected_count,
                "descripción": violation.description,
                "recomendación": violation.recommendation,
            }
            for violation in result.violations
        ],
        columns=[
            "código",
            "columna",
            "regla",
            "severidad",
            "celdas_afectadas",
            "descripción",
            "recomendación",
        ],
    )


def contract_template() -> dict[str, Any]:
    """Return a clearly illustrative JSON template, not a business rule set."""

    return {
        "name": "Contrato de ejemplo (ajustar)",
        "version": "1.0",
        "rules": [
            {"column": "id", "rule": "not_null", "severity": "error"},
            {"column": "id", "rule": "unique", "severity": "warning"},
            {"column": "value", "rule": "min", "value": 0, "severity": "error"},
        ],
    }