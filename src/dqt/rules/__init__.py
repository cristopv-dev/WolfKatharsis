"""Quality rule engine public API."""

from __future__ import annotations

from .base import Rule, RuleFinding
from .constant_columns import ConstantColumnsRule
from .consistency import FormatConsistencyRule
from .data_types import DataTypeValidationRule
from .duplicates import (
    DuplicateRecordsRule,
    FuzzyEntityDuplicatesRule,
    PossibleKeyDuplicatesRule,
)
from .engine import RuleOutcome, run_rules
from .missing_values import MissingValuesRule

__all__ = [
    "Rule",
    "RuleFinding",
    "RuleOutcome",
    "run_rules",
    "MissingValuesRule",
    "DuplicateRecordsRule",
    "FuzzyEntityDuplicatesRule",
    "PossibleKeyDuplicatesRule",
    "DataTypeValidationRule",
    "FormatConsistencyRule",
    "ConstantColumnsRule",
]