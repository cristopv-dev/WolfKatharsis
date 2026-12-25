"""Aggregation-ready column details for the Data Profiling experience.

The engine keeps the analysis independent of the web frontend. This module derives
only aggregates from the analyzed frame: histograms, top value frequencies,
date periods and quality-finding counts. No original cell values or row samples
are stored.
"""

from __future__ import annotations

import re
from collections import defaultdict

import numpy as np
import pandas as pd

from ..models import ColumnDetail, ColumnProfile, Finding, Histogram
from .statistics import missing_mask

HISTOGRAM_BINS = 20
TOP_CATEGORICAL_VALUES = 20
HIGH_CARDINALITY_MIN_UNIQUE = 50
HIGH_CARDINALITY_RATIO = 0.5

AMBIGUOUS_DATE_RE = re.compile(
    r"^\s*(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\s*$"
)


def is_constant(profile: ColumnProfile) -> bool:
    """Return True when a column has one non-missing value."""

    return profile.unique_count == 1 and profile.missing_count < profile.row_count


def is_high_cardinality(profile: ColumnProfile) -> bool:
    """Return True for columns with many distinct values relative to rows."""

    return (
        profile.unique_count > HIGH_CARDINALITY_MIN_UNIQUE
        and profile.cardinality > HIGH_CARDINALITY_RATIO
    )


def _kind(inferred_type: str) -> str:
    if inferred_type == "numeric":
        return "numeric"
    if inferred_type == "datetime":
        return "datetime"
    if inferred_type == "empty":
        return "empty"
    return "categorical"


def _is_ambiguous_date(value: object) -> bool:
    match = AMBIGUOUS_DATE_RE.match(str(value))
    if not match:
        return False
    first, second, _year = match.groups()
    return int(first) <= 12 and int(second) <= 12


def _histogram(values: pd.Series) -> Histogram | None:
    finite = values[np.isfinite(values)]
    if finite.empty:
        return None
    counts, edges = np.histogram(finite, bins=HISTOGRAM_BINS)
    return Histogram(
        edges=tuple(float(value) for value in edges),
        counts=tuple(int(value) for value in counts),
    )


def _top_values(values: pd.Series) -> tuple[tuple[str, int], ...]:
    if values.empty:
        return ()
    counts = values.value_counts().head(TOP_CATEGORICAL_VALUES)
    return tuple((str(value), int(count)) for value, count in counts.items())


def _other_count(values: pd.Series) -> int:
    if values.empty:
        return 0
    counts = values.value_counts()
    if len(counts) <= TOP_CATEGORICAL_VALUES:
        return 0
    return int(counts.iloc[TOP_CATEGORICAL_VALUES:].sum())


def build_column_details(
    frame: pd.DataFrame,
    profiles: tuple[ColumnProfile, ...] | list[ColumnProfile],
    findings: tuple[Finding, ...] | list[Finding],
) -> tuple[ColumnDetail, ...]:
    """Build aggregate details for every profiled column."""

    mask = missing_mask(frame)
    findings_by_column: dict[str, list[Finding]] = defaultdict(list)
    for finding in findings:
        if finding.column is not None:
            findings_by_column[finding.column].append(finding)

    details: list[ColumnDetail] = []
    for profile in profiles:
        series = frame[profile.name]
        column_mask = mask[profile.name].fillna(False).astype(bool)
        non_missing = series[~column_mask]
        kind = _kind(profile.inferred_type)

        histogram: Histogram | None = None
        values: tuple[tuple[str, int], ...] = ()
        other_count = 0
        value_total = 0
        period_counts: tuple[tuple[str, int], ...] = ()
        invalid_count = 0
        ambiguous_count = 0

        if kind == "numeric":
            numeric = pd.to_numeric(non_missing, errors="coerce").astype("float64")
            histogram = _histogram(numeric)
        elif kind == "datetime":
            cleaned = non_missing.map(
                lambda value: value.strip() if isinstance(value, str) else value
            )
            parsed = pd.to_datetime(cleaned, errors="coerce", format="mixed")
            invalid_count = int(len(non_missing) - int(parsed.notna().sum()))
            ambiguous_count = int(
                sum(1 for value in non_missing if _is_ambiguous_date(value))
            )
            valid = parsed.dropna()
            if len(valid):
                periods = (
                    valid.dt.to_period("M")
                    .astype(str)
                    .value_counts()
                    .sort_index()
                )
                period_counts = tuple(
                    (str(period), int(count)) for period, count in periods.items()
                )
        elif kind == "categorical":
            texts = non_missing.map(
                lambda value: value.strip() if isinstance(value, str) else value
            )
            values = _top_values(texts)
            other_count = _other_count(texts)
            value_total = int(len(non_missing))

        column_findings = findings_by_column.get(profile.name, [])
        details.append(
            ColumnDetail(
                profile=profile,
                kind=kind,
                histogram=histogram,
                values=values,
                other_count=other_count,
                value_total=value_total,
                period_counts=period_counts,
                invalid_count=invalid_count,
                ambiguous_count=ambiguous_count,
                finding_count=len(column_findings),
                finding_codes=tuple(
                    sorted({finding.code for finding in column_findings})
                ),
            )
        )

    return tuple(details)