"""Execution engine that unions rule masks and computes score inputs."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from ..config import SEVERITY_ORDER
from ..models import Finding
from ..profiling import missing_mask as compute_missing_mask
from .base import Rule
from .constant_columns import ConstantColumnsRule
from .consistency import FormatConsistencyRule
from .data_types import DataTypeValidationRule
from .duplicates import (
    DuplicateRecordsRule,
    FuzzyEntityDuplicatesRule,
    PossibleKeyDuplicatesRule,
)
from .missing_values import MissingValuesRule


@dataclass(frozen=True)
class RuleOutcome:
    findings: tuple[Finding, ...]
    missing_mask: pd.DataFrame
    duplicate_row_mask: pd.Series
    invalid_type_mask: pd.DataFrame
    consistency_mask: pd.DataFrame


DEFAULT_RULES = (
    MissingValuesRule(),
    DuplicateRecordsRule(),
    PossibleKeyDuplicatesRule(),
    FuzzyEntityDuplicatesRule(),
    DataTypeValidationRule(),
    FormatConsistencyRule(),
    ConstantColumnsRule(),
)


def _empty_frame(frame: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(False, index=frame.index, columns=frame.columns)


def run_rules(
    frame: pd.DataFrame,
    rules: Sequence[Rule] | None = None,
    *,
    missing_mask: pd.DataFrame | None = None,
) -> RuleOutcome:
    """Run all rules and return findings plus non-overlapping category masks."""

    active_rules = DEFAULT_RULES if rules is None else tuple(rules)
    findings: list[Finding] = []
    invalid_type = _empty_frame(frame)
    consistency = _empty_frame(frame)
    duplicate_rows = pd.Series(False, index=frame.index, dtype=bool)

    missing = compute_missing_mask(frame) if missing_mask is None else missing_mask

    for rule in active_rules:
        if rule.code in {"MISSING_VALUES", "DATA_TYPE_VALIDATION", "FORMAT_INCONSISTENCIES"}:
            rule_results = rule.check(frame, missing_mask_df=missing)
        else:
            rule_results = rule.check(frame)
        for result in rule_results:
            findings.append(result.finding)

            if result.cell_mask is not None:
                aligned = result.cell_mask.reindex(
                    index=frame.index, columns=frame.columns, fill_value=False
                )
                boolean = aligned.fillna(False).astype(bool)
                if rule.category == "data_type":
                    invalid_type = invalid_type | boolean
                elif rule.category == "consistency":
                    consistency = consistency | boolean

            if (
                result.row_mask is not None
                and rule.code == "DUPLICATES_EXACT"
            ):
                duplicate_rows.loc[result.row_mask.index] = (
                    result.row_mask.fillna(False).astype(bool).to_numpy()
                )

    findings.sort(
        key=lambda finding: (
            SEVERITY_ORDER.get(finding.severity.value, 99),
            finding.code,
            finding.column or "",
        )
    )

    return RuleOutcome(
        findings=tuple(findings),
        missing_mask=missing,
        duplicate_row_mask=duplicate_rows,
        invalid_type_mask=invalid_type,
        consistency_mask=consistency,
    )