"""Column profiling and missing-value detection.

This module is intentionally independent from the rule engine: profiling
describes each column, while rules decide whether a description is a problem.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from ..models import ColumnProfile

NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
LEADING_ZERO_RE = re.compile(r"^[+-]?0\d+$")
DATE_LIKE_RE = re.compile(
    r"^\s*(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})"
    r"(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?\s*$"
)

_TRUE_VALUES = {"true", "false", "yes", "no", "y", "n"}


def is_numeric_value(value: Any) -> bool:
    """Return True for numbers and plain numeric strings.

    Strings with leading zeros (for example ``"00123"``) are intentionally not
    treated as numeric so identifiers do not lose their formatting.
    """

    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float, np.integer, np.floating)):
        if isinstance(value, float) and math.isnan(value):
            return False
        return True
    if isinstance(value, str):
        text = value.strip()
        if not NUMBER_RE.match(text):
            return False
        if LEADING_ZERO_RE.match(text) and text not in {"+0", "-0", "0"}:
            return False
        return True
    return False


def is_date_like_value(value: Any) -> bool:
    """Return True for date/datetime objects or common date-like strings."""

    if isinstance(value, (datetime, date, pd.Timestamp)):
        return True
    if isinstance(value, str):
        return bool(DATE_LIKE_RE.match(value))
    return False


def missing_mask(frame: pd.DataFrame) -> pd.DataFrame:
    """Boolean mask of nulls, empty strings and whitespace-only strings."""

    mask = frame.isna()
    for column in frame.columns:
        series = frame[column]
        if series.dtype == object or isinstance(series.dtype, pd.StringDtype):
            stripped = series.map(
                lambda value: value.strip() if isinstance(value, str) else value
            )
            empty = (
                stripped.map(lambda value: isinstance(value, str) and value == "")
                .fillna(False)
                .astype(bool)
            )
            mask[column] = mask[column] | empty
    return mask.astype(bool)


def _non_missing(series: pd.Series, column_mask: pd.Series) -> pd.Series:
    return series[~column_mask.fillna(False)]


def _as_text(value: Any) -> Any:
    if isinstance(value, bool):
        return "true" if value else "false"
    return value.strip() if isinstance(value, str) else value


def infer_type(series: pd.Series, column_mask: pd.Series) -> str:
    """Infer one of: empty, boolean, numeric, datetime or text."""

    values = _non_missing(series, column_mask)
    if len(values) == 0:
        return "empty"

    texts = values.map(_as_text)
    lowered = texts.map(lambda value: str(value).lower())
    if bool(lowered.isin(_TRUE_VALUES).all()):
        return "boolean"

    numeric_flags = values.map(is_numeric_value)
    if bool(numeric_flags.all()):
        return "numeric"

    date_like = values.map(is_date_like_value)
    if bool(date_like.any()) and bool(date_like.all()):
        # Only infer datetime when every value can be interpreted as a date;
        # otherwise the column is text or mixed and the rules will report it.
        parsed = pd.to_datetime(texts, errors="coerce", format="mixed")
        if bool(parsed.notna().all()):
            return "datetime"

    return "text"


def _format_number(value: float) -> str:
    if math.isnan(value) or math.isinf(value):
        return ""
    return f"{value:.10g}"


def _format_datetime(value: Any) -> str:
    stamp = pd.Timestamp(value)
    if stamp.time() == pd.Timestamp("00:00:00").time():
        return stamp.date().isoformat()
    return stamp.isoformat(sep=" ")


def profile_column(
    series: pd.Series, row_count: int, column_mask: pd.Series
) -> ColumnProfile:
    """Build a :class:`ColumnProfile` for one column."""

    mask = column_mask.fillna(False)
    non_missing = _non_missing(series, mask)
    missing_count = int(mask.sum())
    non_null_count = int(len(non_missing))
    unique_count = int(non_missing.nunique(dropna=True))
    cardinality = unique_count / row_count if row_count else 0.0
    inferred = infer_type(series, mask)

    min_value: str | None = None
    max_value: str | None = None
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    q1: float | None = None
    q3: float | None = None
    outlier_count: int = 0
    mad: float | None = None
    mad_outlier_count: int = 0
    min_length: int | None = None
    max_length: int | None = None

    if inferred == "numeric":
        numeric = pd.to_numeric(non_missing, errors="coerce")
        finite = numeric[np.isfinite(numeric)]
        if bool(numeric.notna().any()):
            min_value = _format_number(float(numeric.min()))
            max_value = _format_number(float(numeric.max()))
            mean = round(float(numeric.mean()), 10)
            median = round(float(numeric.median()), 10)
        if bool(finite.size):
            std = round(float(finite.std(ddof=1)), 10) if finite.size > 1 else None
            q1 = round(float(finite.quantile(0.25)), 10)
            q3 = round(float(finite.quantile(0.75)), 10)
            iqr = q3 - q1
            if iqr > 0:
                outlier_count = int(
                    (
                        (finite < q1 - 1.5 * iqr)
                        | (finite > q3 + 1.5 * iqr)
                    ).sum()
                )
            if finite.size >= 2:
                median_value = float(finite.median())
                mad_value = float((finite - median_value).abs().median())
                mad = round(mad_value, 10)
                if mad_value > 0:
                    modified_z = 0.6745 * (finite - median_value) / mad_value
                    mad_outlier_count = int((modified_z.abs() > 3.5).sum())
    elif inferred == "datetime":
        cleaned = non_missing.map(
            lambda value: value.strip() if isinstance(value, str) else value
        )
        parsed = pd.to_datetime(cleaned, errors="coerce", format="mixed")
        if bool(parsed.notna().any()):
            min_value = _format_datetime(parsed.min())
            max_value = _format_datetime(parsed.max())
    elif inferred == "text":
        lengths = non_missing.map(
            lambda value: len(value.strip()) if isinstance(value, str) else len(str(value))
        )
        if len(lengths):
            min_length = int(lengths.min())
            max_length = int(lengths.max())

    return ColumnProfile(
        name=str(series.name),
        inferred_type=inferred,
        row_count=int(row_count),
        missing_count=missing_count,
        missing_percent=round((missing_count / row_count * 100) if row_count else 0.0, 4),
        unique_count=unique_count,
        cardinality=round(cardinality, 6),
        min_value=min_value,
        max_value=max_value,
        mean=mean,
        median=median,
        std=std,
        q1=q1,
        q3=q3,
        outlier_count=outlier_count,
        mad=mad,
        mad_outlier_count=mad_outlier_count,
        min_length=min_length,
        max_length=max_length,
    )


def profile_dataframe(
    frame: pd.DataFrame,
    *,
    mask: pd.DataFrame | None = None,
) -> tuple[ColumnProfile, ...]:
    """Profile every column in a dataframe."""

    mask = missing_mask(frame) if mask is None else mask
    return tuple(
        profile_column(frame[column], len(frame), mask[column]) for column in frame.columns
    )