"""Core data models shared by ingestion, profiling, rules and reporting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

import pandas as pd


class Severity(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass(frozen=True)
class ColumnProfile:
    """Profile of one column.

    Statistics are only populated when they are meaningful for the inferred
    type: numeric/datetime columns receive min/max (and mean/median for numeric
    columns), while text columns receive minimum/maximum length.
    """

    name: str
    inferred_type: str
    row_count: int
    missing_count: int
    missing_percent: float
    unique_count: int
    cardinality: float
    min_value: str | None = None
    max_value: str | None = None
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    q1: float | None = None
    q3: float | None = None
    outlier_count: int = 0
    min_length: int | None = None
    max_length: int | None = None


@dataclass(frozen=True)
class Histogram:
    """Bin edges and counts for a numeric histogram."""

    edges: tuple[float, ...]
    counts: tuple[int, ...]


@dataclass(frozen=True)
class ColumnDetail:
    """Aggregation-ready profiling detail for one column.

    Only aggregates are stored: no original cell values or row samples. The
    histogram and value frequencies are safe to render in the local UI.
    """

    profile: ColumnProfile
    kind: str
    histogram: Histogram | None = None
    values: tuple[tuple[str, int], ...] = ()
    other_count: int = 0
    value_total: int = 0
    period_counts: tuple[tuple[str, int], ...] = ()
    invalid_count: int = 0
    ambiguous_count: int = 0
    finding_count: int = 0
    finding_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Finding:
    """Structured, non-destructive result of one quality rule."""

    code: str
    rule_name: str
    category: str
    column: str | None
    severity: Severity
    affected_count: int
    description: str
    explanation: str
    recommendation: str
    row_indices: tuple[int, ...] = ()
    rows_truncated: bool = False
    key_columns: tuple[str, ...] = ()


@dataclass(frozen=True)
class QualityComponents:
    """Normalized score components and the resulting heuristic score."""

    missing_ratio: float
    duplicate_ratio: float
    invalid_type_ratio: float
    consistency_ratio: float
    missing_penalty: float
    duplicate_penalty: float
    invalid_type_penalty: float
    consistency_penalty: float
    score: float


@dataclass(frozen=True)
class QualityResult:
    """Complete result of one analysis, without storing original cell values."""

    file_name: str
    source_type: str
    sheet: str | None
    rows: int
    columns: int
    column_profiles: tuple[ColumnProfile, ...]
    findings: tuple[Finding, ...]
    components: QualityComponents
    generated_at: datetime
    engine_version: str
    column_details: tuple[ColumnDetail, ...] = ()


@dataclass(frozen=True)
class Dataset:
    """An in-memory table plus provenance metadata."""

    frame: pd.DataFrame
    source_type: str
    file_name: str
    sheet: str | None
    encoding: str | None = None
    delimiter: str | None = None


def score_band(score: float) -> str:
    """Return a stable band key for a 0-100 score.

    Bands are labels for communication, not a certification.
    """

    if score >= 90:
        return "excellent"
    if score >= 75:
        return "good"
    if score >= 60:
        return "fair"
    if score >= 40:
        return "poor"
    return "critical"


def severity_value(severity: Severity | str) -> str:
    """Normalize a severity to its lowercase string value."""

    return severity.value if isinstance(severity, Severity) else str(severity).lower()