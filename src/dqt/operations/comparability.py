"""Comparability and deterministic-fingerprint helpers for transformation safety."""

from __future__ import annotations

import copy
import math
from datetime import date, datetime, time, timedelta
from typing import Any

import numpy as np
import pandas as pd


class FrameFingerprintError(ValueError):
    """The frame cannot be reduced to a deterministic content fingerprint."""


def _is_missing_scalar(value: Any) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    if isinstance(
        value,
        (str, bytes, bool, int, float, complex, datetime, date, time, timedelta),
    ):
        try:
            return bool(pd.isna(value))
        except (TypeError, ValueError):
            return False
    return False


def _safe_equal(left: Any, right: Any) -> bool:
    if left is right:
        return True
    if _is_missing_scalar(left) and _is_missing_scalar(right):
        return True
    if _is_missing_scalar(left) or _is_missing_scalar(right):
        return False
    try:
        result = left == right
    except Exception:
        return False
    if isinstance(result, (bool, np.bool_)):
        return bool(result)
    if isinstance(result, np.ndarray):
        try:
            return bool(np.all(result))
        except Exception:
            return False
    if hasattr(result, "all"):
        try:
            return bool(result.all())
        except Exception:
            return False
    return False


def _deepcopy_equal(value: Any) -> bool:
    try:
        copied = copy.deepcopy(value)
    except Exception:
        return False
    return _safe_equal(copied, value)


def _is_fingerprintable_value(value: Any) -> bool:
    if _is_missing_scalar(value):
        return True
    if isinstance(value, (str, bytes, bool, int, float, complex, datetime, date, time, timedelta)):
        return True
    if isinstance(value, (list, tuple)):
        return all(_is_fingerprintable_value(item) for item in value)
    if isinstance(value, dict):
        return all(
            _is_fingerprintable_value(key) and _is_fingerprintable_value(item)
            for key, item in value.items()
        )
    if isinstance(value, (set, frozenset, np.ndarray)):
        return False
    # Custom objects: require a stable equality/hash pair and successful deep copy.
    return (
        type(value).__hash__ is not None
        and type(value).__hash__ is not object.__hash__
        and type(value).__eq__ is not object.__eq__
        and _deepcopy_equal(value)
    )


def find_uncomparable_object(frame: pd.DataFrame) -> str | None:
    """Return a message for object cells that cannot be compared reliably."""

    for position, column in enumerate(frame.columns):
        series = frame.iloc[:, position]
        if not (series.dtype == object or isinstance(series.dtype, pd.StringDtype)):
            continue
        for value_position, value in enumerate(series):
            if _is_missing_scalar(value):
                continue
            if not _deepcopy_equal(value):
                return (
                    f"La columna «{column}» contiene un valor en la posición "
                    f"{value_position} sin comparación fiable (por ejemplo, un objeto "
                    "personalizado sin __eq__)."
                )
    return None


def ensure_fingerprintable(frame: pd.DataFrame) -> None:
    """Raise FrameFingerprintError when a deterministic fingerprint is not possible."""

    for position, column in enumerate(frame.columns):
        series = frame.iloc[:, position]
        if not (series.dtype == object or isinstance(series.dtype, pd.StringDtype)):
            continue
        for value_position, value in enumerate(series):
            if not _is_fingerprintable_value(value):
                raise FrameFingerprintError(
                    f"La columna «{column}» contiene un valor en la posición "
                    f"{value_position} que no permite una huella determinista "
                    "(objeto personalizado sin igualdad/hash estable o estructura no soportada)."
                )