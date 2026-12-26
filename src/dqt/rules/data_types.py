"""Data-type validation and mixed/ambiguous date detection."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from ..models import Severity
from ..profiling import infer_type, missing_mask
from ..profiling.statistics import is_date_like_value, is_numeric_value
from .base import Rule, RuleFinding, build_finding

AMBIGUOUS_DATE_RE = re.compile(r"^\s*(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})\s*$")


def _date_parts(value: Any) -> tuple[int, int, int] | None:
    match = AMBIGUOUS_DATE_RE.match(str(value))
    if not match:
        return None
    first, second, year = match.groups()
    return int(first), int(second), int(year)


def _has_ambiguous_dates(values: pd.Series) -> bool:
    for value in values:
        parts = _date_parts(value)
        if parts and parts[0] <= 12 and parts[1] <= 12:
            return True
    return False


def _date_pattern(value: Any) -> str:
    text = str(value).strip()
    year_first = re.match(r"^\d{4}([./-])", text)
    if year_first:
        separator = year_first.group(1)
        return f"YYYY{separator}MM{separator}DD"
    day_first = re.match(r"^\d{1,2}([./-])", text)
    if day_first:
        return f"numeric{day_first.group(1)}date"
    return "other"


def _has_inconsistent_date_formats(values: pd.Series) -> bool:
    return len({_date_pattern(value) for value in values}) > 1


def _type_groups(values: pd.Series) -> set[str]:
    groups: set[str] = set()
    for value in values:
        if isinstance(value, bool):
            groups.add("boolean")
        elif isinstance(value, (int, float, np.integer, np.floating)):
            groups.add("numeric")
        elif isinstance(value, str):
            groups.add("text")
        elif isinstance(value, (datetime, date, pd.Timestamp)):
            groups.add("datetime")
        else:
            groups.add("other")
    return groups


def _python_mixed(groups: set[str]) -> bool:
    return (
        ("numeric" in groups and "text" in groups)
        or ("datetime" in groups and "text" in groups)
        or ("boolean" in groups and "numeric" in groups)
    )


def _full_mask(
    frame: pd.DataFrame, valid: pd.Series, mask: pd.Series
) -> pd.Series:
    full = pd.Series(False, index=frame.index, dtype=bool)
    values = mask.fillna(False).astype(bool)
    if len(values) == len(frame.index):
        values = values.to_numpy()[valid.to_numpy()]
    full.loc[valid] = values
    return full


def _mixed_group(flags: pd.Series, valid: pd.Series, threshold: float = 0.20) -> bool:
    total = int(valid.sum())
    if total == 0:
        return False
    positives = int(flags[valid].sum())
    negatives = total - positives
    share = positives / total
    return share >= threshold and (
        share >= 0.50 or (positives >= 2 and negatives >= 2)
    )


class DataTypeValidationRule(Rule):
    code = "DATA_TYPE_VALIDATION"
    name = "Validación de tipos de datos"
    category = "data_type"
    severity = Severity.HIGH

    def check(
        self,
        frame: pd.DataFrame,
        *,
        missing_mask_df: pd.DataFrame | None = None,
    ) -> list[RuleFinding]:
        if frame.empty or frame.shape[1] == 0:
            return []

        mask = missing_mask(frame) if missing_mask_df is None else missing_mask_df
        findings: list[RuleFinding] = []

        for column in frame.columns:
            valid = ~mask[column]
            if not bool(valid.any()):
                continue

            values = frame[column]
            if (
                pd.api.types.is_numeric_dtype(values.dtype)
                or pd.api.types.is_bool_dtype(values.dtype)
                or pd.api.types.is_datetime64_any_dtype(values.dtype)
            ):
                continue

            non_missing = values[valid]
            inferred = infer_type(values, mask[column])
            numeric_flags = values.map(is_numeric_value)
            date_flags = values.map(is_date_like_value)
            numeric_share = float(numeric_flags[valid].mean())
            date_share = float(date_flags[valid].mean())

            code: str | None = None
            expected: str | None = None
            invalid_full: pd.Series | None = None

            if inferred == "numeric":
                full_numeric = _full_mask(frame, valid, numeric_flags)
                invalid_full = (~full_numeric) & valid
                expected = "numérico"
                code = "INVALID_DATA_TYPE"

            elif inferred == "datetime":
                full_dates = _full_mask(frame, valid, date_flags)
                cleaned = values.map(
                    lambda value: value.strip() if isinstance(value, str) else value
                )
                parsed = pd.to_datetime(cleaned, errors="coerce", format="mixed")
                full_parsed = _full_mask(frame, valid, parsed.notna())
                invalid_full = ((~(full_dates & full_parsed)) & valid)
                expected = "de tipo fecha/hora"

                if bool(invalid_full.any()):
                    code = "INVALID_DATA_TYPE"
                else:
                    date_values = non_missing[date_flags[valid]]
                    if len(date_values) >= 2:
                        if _has_inconsistent_date_formats(date_values):
                            code = "INCONSISTENT_DATE_FORMAT"
                            invalid_full = _full_mask(frame, valid, date_flags)
                        elif _has_ambiguous_dates(date_values):
                            code = "AMBIGUOUS_DATE_FORMAT"
                            invalid_full = _full_mask(frame, valid, date_flags)

            else:  # text
                numeric_negatives = int((~numeric_flags[valid]).sum())
                date_negatives = int((~date_flags[valid]).sum())

                if numeric_share >= 0.80 and numeric_negatives > 0:
                    code = "INVALID_DATA_TYPE"
                    expected = "numérico"
                    invalid_full = _full_mask(frame, valid, ~numeric_flags)
                elif date_share >= 0.80 and date_negatives > 0:
                    code = "INVALID_DATA_TYPE"
                    expected = "de tipo fecha/hora"
                    invalid_full = _full_mask(frame, valid, ~date_flags)
                elif _python_mixed(_type_groups(non_missing)):
                    code = "MIXED_DATA_TYPE"
                    expected = "numérico" if numeric_share >= 0.50 else "texto"
                    invalid_full = (
                        _full_mask(frame, valid, ~numeric_flags)
                        if expected == "numérico"
                        else _full_mask(frame, valid, numeric_flags)
                    )
                elif _mixed_group(numeric_flags, valid):
                    code = "MIXED_DATA_TYPE"
                    expected = "numérico"
                    invalid_full = _full_mask(frame, valid, ~numeric_flags)
                elif _mixed_group(date_flags, valid):
                    code = "MIXED_DATA_TYPE"
                    expected = "de tipo fecha/hora"
                    invalid_full = _full_mask(frame, valid, ~date_flags)
                else:
                    date_values = non_missing[date_flags[valid]]
                    if len(date_values) >= 2:
                        if _has_inconsistent_date_formats(date_values):
                            code = "INCONSISTENT_DATE_FORMAT"
                            invalid_full = _full_mask(frame, valid, date_flags)
                        elif _has_ambiguous_dates(date_values):
                            code = "AMBIGUOUS_DATE_FORMAT"
                            invalid_full = _full_mask(frame, valid, date_flags)

            if code is None or invalid_full is None:
                continue
            if not bool(invalid_full.any()):
                continue

            if code in {"AMBIGUOUS_DATE_FORMAT", "INCONSISTENT_DATE_FORMAT"}:
                description = (
                    f"La columna «{column}» contiene {int(invalid_full.sum())} "
                    "valores de fecha ambiguos o en formatos distintos."
                )
                explanation = (
                    "Los valores parecen fechas, pero el orden día/mes/año no es "
                    "unívoco o se mezclaron formatos."
                )
                recommendation = (
                    "Estándarizar un formato de fecha explícito (por ejemplo "
                    "YYYY-MM-DD) y confirmar el significado con el origen."
                )
            elif code == "MIXED_DATA_TYPE":
                description = (
                    f"La columna «{column}» mezcla tipos y tiene {int(invalid_full.sum())} "
                    f"valores no conformes con el tipo mayoritario ({expected})."
                )
                explanation = (
                    "No todos los valores no vacíos comparten el mismo tipo o el "
                    "mismo patrón de conversión."
                )
                recommendation = (
                    "Revisar los valores señalados y definir un tipo por columna. "
                    "No convertir de forma destructiva sin validar."
                )
            else:
                description = (
                    f"La columna «{column}» tiene {int(invalid_full.sum())} valores "
                    f"que no coinciden con el tipo esperado ({expected})."
                )
                explanation = (
                    "La mayoría de los valores se comportan como ese tipo, pero "
                    "algunas entradas no son convertibles sin ambigüedad."
                )
                recommendation = (
                    "Corregir o eliminar los valores inválidos en la fuente. "
                    "No sobrescribir datos originales."
                )

            findings.append(
                RuleFinding(
                    finding=build_finding(
                        code=code,
                        rule_name=self.name,
                        category="data_type",
                        column=str(column),
                        severity=(
                            Severity.HIGH
                            if code == "INVALID_DATA_TYPE"
                            else Severity.MEDIUM
                        ),
                        affected_count=int(invalid_full.sum()),
                        description=description,
                        explanation=explanation,
                        recommendation=recommendation,
                        row_mask=invalid_full,
                    ),
                    cell_mask=pd.DataFrame({str(column): invalid_full}),
                )
            )

        return findings