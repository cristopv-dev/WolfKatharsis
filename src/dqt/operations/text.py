"""Deterministic text and column-name operations."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal, Mapping, cast

import pandas as pd

from .spec import OperationError


def _require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise OperationError(
            "Columnas inexistentes: " + ", ".join(repr(column) for column in missing)
        )


def _map_strings(
    frame: pd.DataFrame,
    columns: list[str],
    transform,
) -> pd.DataFrame:
    """Return a copy with ``transform`` applied to string values only."""

    _require_columns(frame, columns)
    result = frame.copy(deep=True)
    for column in columns:
        series = result[column]
        if isinstance(series.dtype, pd.CategoricalDtype):
            raise OperationError(
                f"La columna «{column}» es categorical y no se admite en "
                "operaciones de texto. Conviértela a texto o usa una operación "
                "específica."
            )

        def transform_value(value: object) -> object:
            return transform(value) if isinstance(value, str) else value

        result[column] = series.map(transform_value)
    return result


def trim_whitespace(frame: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    """Remove leading/trailing whitespace from string values."""

    return _map_strings(
        frame,
        list(params["columns"]),
        lambda value: value.strip(),
    )


def normalize_whitespace(
    frame: pd.DataFrame,
    params: Mapping[str, Any],
) -> pd.DataFrame:
    """Collapse repeated whitespace and trim string values."""

    return _map_strings(
        frame,
        list(params["columns"]),
        lambda value: re.sub(r"\s+", " ", value).strip(),
    )


def normalize_unicode(
    frame: pd.DataFrame,
    params: Mapping[str, Any],
) -> pd.DataFrame:
    """Apply an explicit Unicode normalization form to string values."""

    form = str(params["form"])
    if form not in {"NFKC", "NFC", "NFD"}:
        raise OperationError(f"Forma Unicode no soportada: {form}")
    return _map_strings(
        frame,
        list(params["columns"]),
        lambda value: unicodedata.normalize(form, value),
    )


def _base_name(name: object, form: str, lowercase: bool) -> str:
    text = str(name)
    if form != "none":
        text = unicodedata.normalize(
            cast(Literal["NFKC", "NFC", "NFD"], form), text
        )
    text = re.sub(r"\s+", " ", text).strip()
    if lowercase:
        text = text.lower()
    return text


def build_column_rename_map(
    frame: pd.DataFrame,
    columns: list[str] | None,
    *,
    form: str = "none",
    lowercase: bool = False,
) -> tuple[dict[str, str], list[dict[str, str]]]:
    """Build a deterministic rename map and collision reports.

    Columns not listed in ``columns`` are preserved. If ``columns`` is None,
    every column is normalized. Collisions receive a numeric suffix so the
    result never contains duplicate column names.
    """

    target_columns = list(frame.columns) if columns is None else list(columns)
    _require_columns(frame, target_columns)
    fixed = set(frame.columns) - set(target_columns)
    bases = [_base_name(column, form, lowercase) or f"Column_{index + 1}" for index, column in enumerate(target_columns)]
    counts: dict[str, int] = {}
    for base in bases:
        counts[base] = counts.get(base, 0) + 1

    mapping: dict[str, str] = {}
    collisions: list[dict[str, str]] = []
    used = set(fixed)
    for index, (original, base) in enumerate(zip(target_columns, bases)):
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        mapping[original] = candidate
        used.add(candidate)

        reasons: list[str] = []
        if candidate != original:
            reasons.append("name_changed")
        if counts[base] > 1:
            reasons.append("duplicate_target")
        if base in fixed:
            reasons.append("collides_with_existing_column")
        if reasons:
            collisions.append(
                {
                    "column": str(original),
                    "new_name": candidate,
                    "reasons": ", ".join(dict.fromkeys(reasons)),
                }
            )
    return mapping, collisions


def normalize_columns(
    frame: pd.DataFrame,
    params: Mapping[str, Any],
) -> pd.DataFrame:
    """Normalize selected column names, resolving collisions deterministically."""

    columns = params.get("columns")
    form = str(params.get("form", "none"))
    lowercase = bool(params.get("lowercase", False))
    if form not in {"none", "NFKC", "NFC", "NFD"}:
        raise OperationError(f"Forma Unicode no soportada: {form}")
    mapping, _ = build_column_rename_map(
        frame,
        None if columns is None else list(columns),
        form=form,
        lowercase=lowercase,
    )
    return frame.rename(columns=mapping)