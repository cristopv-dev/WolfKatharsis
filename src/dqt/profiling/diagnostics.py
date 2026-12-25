"""Extended, non-destructive diagnostics.

These helpers aggregate evidence about missingness, text formatting, numeric
dispersion and candidate dependencies. They never modify the input DataFrame
and never store original cell values.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

import pandas as pd

from ..models import (
    CorrelationPair,
    DataDiagnostics,
    DependencyDiagnostics,
    ExcelStructure,
    FunctionalDependency,
    MissingCombination,
    MissingPatternSummary,
    UnicodeProfile,
    ColumnProfile,
)
from .statistics import missing_mask

_WHITESPACE_RE = re.compile(r"\s{2,}")
_CONTROL_EXCEPTIONS = {"\n", "\r", "\t"}


def missing_pattern_summary(
    frame: pd.DataFrame,
    mask: pd.DataFrame | None = None,
) -> MissingPatternSummary:
    """Summarize complete/all-missing rows and the most common missing patterns."""

    mask = missing_mask(frame) if mask is None else mask
    any_missing = mask.any(axis=1)
    all_missing = mask.all(axis=1)
    combinations: Counter[tuple[str, ...]] = Counter()

    col_names = tuple(frame.columns)
    for row in mask.loc[any_missing].to_numpy(dtype=bool):
        combinations[tuple(col for col, flag in zip(col_names, row) if flag)] += 1

    top_combinations = tuple(
        MissingCombination(columns=columns, count=count)
        for columns, count in combinations.most_common(10)
    )
    return MissingPatternSummary(
        rows=int(len(frame)),
        complete_rows=int((~any_missing).sum()),
        rows_any_missing=int(any_missing.sum()),
        rows_all_missing=int(all_missing.sum()),
        columns_all_missing=int(mask.all(axis=0).sum()),
        top_combinations=top_combinations,
    )


def _unicode_profile(
    name: str,
    series: pd.Series,
    mask: pd.Series,
) -> UnicodeProfile:
    """Count text-formatting issues per column without retaining the values."""

    leading_trailing = 0
    repeated = 0
    non_breaking = 0
    invisible_format = 0
    control = 0
    needs_nfkc = 0
    cells_with_issues = 0

    for value in series[~mask.fillna(False).astype(bool)]:
        if not isinstance(value, str):
            continue

        issues = False
        if value != value.strip():
            leading_trailing += 1
            issues = True
        if _WHITESPACE_RE.search(value):
            repeated += 1
            issues = True
        if "\u00a0" in value:
            non_breaking += 1
            issues = True

        cell_invisible = False
        cell_control = False
        for character in value:
            category = unicodedata.category(character)
            if category == "Cf":
                cell_invisible = True
            elif category == "Cc" and character not in _CONTROL_EXCEPTIONS:
                cell_control = True
        if cell_invisible:
            invisible_format += 1
            issues = True
        if cell_control:
            control += 1
            issues = True
        if unicodedata.normalize("NFKC", value) != value:
            needs_nfkc += 1
            issues = True
        if issues:
            cells_with_issues += 1

    return UnicodeProfile(
        name=name,
        leading_trailing_whitespace=leading_trailing,
        repeated_whitespace=repeated,
        non_breaking_spaces=non_breaking,
        invisible_or_format_chars=invisible_format,
        control_characters=control,
        needs_nfkc=needs_nfkc,
        cells_with_issues=cells_with_issues,
    )


def unicode_profiles(
    frame: pd.DataFrame,
    mask: pd.DataFrame | None = None,
) -> tuple[UnicodeProfile, ...]:
    """Build a Unicode/text-format profile for every column."""

    mask = missing_mask(frame) if mask is None else mask
    return tuple(
        _unicode_profile(str(column), frame[column], mask[column])
        for column in frame.columns
    )


def dependency_diagnostics(
    frame: pd.DataFrame,
    profiles: tuple[ColumnProfile, ...],
    *,
    correlation_threshold: float = 0.9,
    max_determinants: int = 25,
    max_pairs: int = 25,
) -> DependencyDiagnostics:
    """Find exploratory high correlations and candidate functional dependencies.

    A correlation is not causation. A functional dependency is a candidate that
    must be validated with business rules; it is not proof of a key.
    """

    numeric = [profile for profile in profiles if profile.inferred_type == "numeric"]
    correlations: list[tuple[str, str, float, int]] = []

    for index, first in enumerate(numeric):
        for second in numeric[index + 1 :]:
            left = pd.to_numeric(frame[first.name], errors="coerce")
            right = pd.to_numeric(frame[second.name], errors="coerce")
            pair = pd.DataFrame({"left": left, "right": right}).dropna()
            if len(pair) < 3:
                continue
            coefficient = pair["left"].corr(pair["right"])
            if pd.isna(coefficient) or abs(float(coefficient)) < correlation_threshold:
                continue
            correlations.append(
                (first.name, second.name, round(float(coefficient), 6), int(len(pair)))
            )

    correlations.sort(key=lambda item: abs(item[2]), reverse=True)
    correlation_pairs = tuple(
        CorrelationPair(
            column_a=column_a,
            column_b=column_b,
            coefficient=coefficient,
            paired_values=paired_values,
        )
        for column_a, column_b, coefficient, paired_values in correlations[:10]
    )

    determinants = [
        profile
        for profile in profiles
        if profile.unique_count > 1
        and profile.unique_count < len(frame)
        and profile.unique_count <= 1000
    ]
    determinants.sort(key=lambda profile: (profile.unique_count, profile.name))

    dependencies: list[FunctionalDependency] = []
    seen: set[tuple[str, str]] = set()

    for determinant in determinants[:max_determinants]:
        for dependent in profiles:
            if dependent.name == determinant.name or dependent.unique_count <= 1:
                continue
            key = (determinant.name, dependent.name)
            if key in seen:
                continue

            subset = frame[[determinant.name, dependent.name]].dropna(
                subset=[determinant.name]
            )
            if len(subset) < 2:
                continue

            groups = subset.groupby(determinant.name, dropna=False)[
                dependent.name
            ].nunique(dropna=False)
            bad_values = groups[groups > 1].index
            violations = int(subset[determinant.name].isin(bad_values).sum())

            if violations == 0:
                dependencies.append(
                    FunctionalDependency(
                        determinant=determinant.name,
                        dependent=dependent.name,
                        coverage=round(len(subset) / len(frame), 6),
                        violations=0,
                        determinant_values=int(determinant.unique_count),
                    )
                )
                seen.add(key)
                if len(dependencies) >= max_pairs:
                    break
        if len(dependencies) >= max_pairs:
            break

    dependencies.sort(
        key=lambda item: (
            -item.coverage,
            item.determinant_values,
            item.determinant,
            item.dependent,
        )
    )
    return DependencyDiagnostics(
        correlations=correlation_pairs,
        functional_dependencies=tuple(dependencies[:10]),
    )


def build_data_diagnostics(
    frame: pd.DataFrame,
    profiles: tuple[ColumnProfile, ...],
    excel_structure: ExcelStructure | None = None,
    *,
    mask: pd.DataFrame | None = None,
) -> DataDiagnostics:
    """Build the complete extended diagnostics for an analysis."""

    mask = missing_mask(frame) if mask is None else mask
    return DataDiagnostics(
        missing=missing_pattern_summary(frame, mask),
        unicode=unicode_profiles(frame, mask),
        dependencies=dependency_diagnostics(frame, profiles),
        excel=excel_structure,
    )