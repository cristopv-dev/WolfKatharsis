"""Core data models shared by ingestion, profiling, rules and reporting."""

from __future__ import annotations

from dataclasses import dataclass, field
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
    mad: float | None = None
    mad_outlier_count: int = 0
    min_length: int | None = None
    max_length: int | None = None


@dataclass(frozen=True)
class Histogram:
    """Bin edges and counts for a numeric histogram."""

    edges: tuple[float, ...]
    counts: tuple[int, ...]


@dataclass(frozen=True)
class MissingCombination:
    """A combination of columns that is missing together, with a row count."""

    columns: tuple[str, ...]
    count: int


@dataclass(frozen=True)
class MissingPatternSummary:
    """Aggregate missingness patterns without storing cell values."""

    rows: int
    complete_rows: int
    rows_any_missing: int
    rows_all_missing: int
    columns_all_missing: int
    top_combinations: tuple[MissingCombination, ...] = ()


@dataclass(frozen=True)
class UnicodeProfile:
    """Per-column counts of text-formatting issues, without original values."""

    name: str
    leading_trailing_whitespace: int = 0
    repeated_whitespace: int = 0
    non_breaking_spaces: int = 0
    invisible_or_format_chars: int = 0
    control_characters: int = 0
    needs_nfkc: int = 0
    cells_with_issues: int = 0


@dataclass(frozen=True)
class CorrelationPair:
    """A high absolute correlation between two numeric columns."""

    column_a: str
    column_b: str
    coefficient: float
    paired_values: int


@dataclass(frozen=True)
class FunctionalDependency:
    """A candidate functional dependency determinant -> dependent."""

    determinant: str
    dependent: str
    coverage: float
    violations: int
    determinant_values: int


@dataclass(frozen=True)
class DependencyDiagnostics:
    """Exploratory correlations and functional dependencies."""

    correlations: tuple[CorrelationPair, ...] = ()
    functional_dependencies: tuple[FunctionalDependency, ...] = ()


@dataclass(frozen=True)
class ExcelStructure:
    """Structural metadata read from an XLSX workbook, without cell values."""

    sheet: str
    max_row: int
    max_column: int
    merged_range_count: int
    merged_ranges: tuple[tuple[int, int, int, int], ...] = ()
    possible_title_rows: int = 0
    blank_headers: tuple[int, ...] = ()
    duplicate_headers: tuple[str, ...] = ()
    separator_rows: tuple[int, ...] = ()
    possible_multiple_tables: bool = False
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class DataDiagnostics:
    """Extended, non-destructive diagnostics for one analysis."""

    missing: MissingPatternSummary
    unicode: tuple[UnicodeProfile, ...] = ()
    dependencies: DependencyDiagnostics = DependencyDiagnostics()
    excel: ExcelStructure | None = None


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
    content_hash: str | None = None
    diagnostics: DataDiagnostics | None = None


@dataclass(frozen=True)
class Dataset:
    """An in-memory table plus provenance metadata."""

    frame: pd.DataFrame
    source_type: str
    file_name: str
    sheet: str | None
    encoding: str | None = None
    delimiter: str | None = None
    excel_structure: ExcelStructure | None = None
    schema_mapping: dict[str, Any] = field(default_factory=dict)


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