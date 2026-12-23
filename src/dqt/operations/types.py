"""Explicit type-conversion operations."""

from __future__ import annotations

import re
from datetime import datetime as DateTime
from typing import Any, Mapping

import pandas as pd

from ..profiling.statistics import missing_mask
from .spec import OperationError


_AMBIGUOUS_DATE_RE = re.compile(
    r"^\s*(\d{1,2})([./-])(\d{1,2})\2(\d{4})\s*$"
)


def _ambiguous_date_count(series: pd.Series) -> int:
    """Count day/month-first strings that both interpretations accept."""

    count = 0
    for value in series:
        if not isinstance(value, str) or pd.isna(value):
            continue
        match = _AMBIGUOUS_DATE_RE.match(value)
        if not match:
            continue
        first, separator, second, year = match.groups()
        valid_formats = 0
        for fmt in (f"%d{separator}%m{separator}%Y", f"%m{separator}%d{separator}%Y"):
            try:
                DateTime.strptime(f"{first}{separator}{second}{separator}{year}", fmt)
            except ValueError:
                continue
            valid_formats += 1
        if valid_formats == 2:
            count += 1
    return count


def _failures(
    frame: pd.DataFrame,
    column: str,
    converted: pd.Series,
) -> pd.Series:
    missing = missing_mask(frame)[column].fillna(False).astype(bool)
    return (~missing) & converted.isna()


def convert_types(
    frame: pd.DataFrame,
    params: Mapping[str, Any],
) -> pd.DataFrame:
    """Convert one column using an explicit target type and optional format.

    Conversion is all-or-nothing: if any non-missing value cannot be converted,
    an :class:`OperationError` is raised before the result is returned. Missing
    values remain missing.
    """

    column = str(params["column"])
    if column not in frame.columns:
        raise OperationError(f"Columna inexistente: {column!r}.")
    target = str(params["target_type"])
    series = frame[column]

    if target == "numeric":
        if pd.api.types.is_datetime64_any_dtype(series):
            if isinstance(series.dtype, pd.DatetimeTZDtype):
                raise OperationError(
                    "La conversión de datetime timezone-aware a numérico no está "
                    "soportada. No se pierde información de zona horaria ni se "
                    "elige una conversión silenciosa; conviértelo a UTC de forma "
                    "explícita en una operación futura o rechaza el caso."
                )
            unit = params.get("numeric_unit")
            if unit not in {"seconds", "milliseconds", "nanoseconds"}:
                raise OperationError(
                    "La conversión de fecha a numérico requiere numeric_unit "
                    "explícita: 'seconds', 'milliseconds' o 'nanoseconds'."
                )
            divisor = {
                "seconds": 1_000_000_000,
                "milliseconds": 1_000_000,
                "nanoseconds": 1,
            }[str(unit)]
            nanoseconds = series.astype("datetime64[ns]").astype("int64")
            values = nanoseconds // divisor
            values = values.where(~series.isna(), pd.NA)
            converted = pd.Series(values, index=series.index, dtype="Int64")
        else:
            converted = pd.to_numeric(series, errors="coerce")
            failures = _failures(frame, column, converted)
            if bool(failures.any()):
                raise OperationError(
                    f"No se pudieron convertir {int(failures.sum())} valores a numérico "
                    f"en la columna «{column}»."
                )
        return frame.assign(**{column: converted})

    if target == "datetime":
        datetime_format = params.get("datetime_format")
        if datetime_format:
            converted = pd.to_datetime(
                series,
                format=str(datetime_format),
                errors="coerce",
            )
        else:
            ambiguous = _ambiguous_date_count(series)
            if ambiguous:
                raise OperationError(
                    f"Hay {ambiguous} fechas ambiguas en la columna «{column}». "
                    "Indica datetime_format explícito "
                    "(por ejemplo %d/%m/%Y o %m/%d/%Y) para eliminar la ambigüedad."
                )
            converted = pd.to_datetime(
                series,
                format="mixed",
                errors="coerce",
            )
        failures = _failures(frame, column, converted)
        if bool(failures.any()):
            raise OperationError(
                f"No se pudieron convertir {int(failures.sum())} valores a fecha "
                f"en la columna «{column}»."
            )
        return frame.assign(**{column: converted})

    if target == "boolean":
        true_values = {
            str(value).strip().lower()
            for value in (params.get("true_values") or ["true"])
        }
        false_values = {
            str(value).strip().lower()
            for value in (params.get("false_values") or ["false"])
        }

        def convert(value: object) -> object:
            if pd.isna(value):
                return pd.NA
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                if value == 1:
                    return True
                if value == 0:
                    return False
                return pd.NA
            if isinstance(value, str):
                text = value.strip().lower()
                if text in true_values:
                    return True
                if text in false_values:
                    return False
            return pd.NA

        converted = series.map(convert)
        failures = _failures(frame, column, converted)
        if bool(failures.any()):
            raise OperationError(
                f"No se pudieron convertir {int(failures.sum())} valores a booleano "
                f"en la columna «{column}»."
            )
        return frame.assign(**{column: converted.astype("boolean")})

    if target == "text":
        def convert_text(value: object) -> object:
            if pd.isna(value):
                return pd.NA
            return value if isinstance(value, str) else str(value)

        converted = series.map(convert_text).astype("string")
        return frame.assign(**{column: converted})

    raise OperationError(f"Tipo destino no soportado: {target}.")