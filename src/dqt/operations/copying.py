"""Deep copying that also isolates mutable objects inside object cells."""

from __future__ import annotations

import copy
from typing import Any

import pandas as pd

from .spec import OperationError


def _copy_cell(value: Any) -> Any:
    if value is None or value is pd.NA or value is pd.NaT:
        return value
    if isinstance(value, (str, bytes, int, float, bool, complex)):
        return value
    return copy.deepcopy(value)


def deep_copy_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a frame whose object cells are recursively independent.

    ``DataFrame.copy(deep=True)`` copies the data blocks but not arbitrary
    Python objects stored in object columns. This helper deep-copies those
    cells so mutating the result cannot mutate the source frame.
    """

    result = frame.copy(deep=True)
    for column in result.columns:
        series = result[column]
        if not (series.dtype == object or isinstance(series.dtype, pd.StringDtype)):
            continue
        try:
            result[column] = series.map(_copy_cell)
        except Exception as exc:
            raise OperationError(
                f"No se pudo aislar la columna «{column}» con copias profundas."
            ) from exc
    return result