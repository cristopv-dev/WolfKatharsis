"""Format consistency: whitespace, case and numeric formatting."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from ..models import Severity
from ..profiling import missing_mask
from ..profiling.statistics import is_numeric_value
from .base import Rule, RuleFinding, build_finding

FORMATTED_NUMBER_RE = re.compile(r"[,\$%()]")
_DIGIT_RE = re.compile(r"\d")


def _full_mask(
    frame: pd.DataFrame, valid: pd.Series, mask: pd.Series
) -> pd.Series:
    full = pd.Series(False, index=frame.index, dtype=bool)
    values = mask.fillna(False).astype(bool)
    if len(values) == len(frame.index):
        values = values.to_numpy()[valid.to_numpy()]
    full.loc[valid] = values
    return full


class FormatConsistencyRule(Rule):
    code = "FORMAT_INCONSISTENCIES"
    name = "Consistencia de formato"
    category = "consistency"
    severity = Severity.LOW

    def check(
        self,
        frame: pd.DataFrame,
        *,
        missing_mask_df: pd.DataFrame | None = None,
    ) -> list[RuleFinding]:
        if frame.empty or frame.shape[1] == 0:
            return []

        mask = missing_mask(frame) if missing_mask_df is None else missing_mask_df
        findings: list[RuleFinding] = []

        for column in frame.columns:
            valid = ~mask[column]
            if not bool(valid.any()):
                continue

            values = frame[column]
            if (
                pd.api.types.is_numeric_dtype(values.dtype)
                or pd.api.types.is_bool_dtype(values.dtype)
                or pd.api.types.is_datetime64_any_dtype(values.dtype)
            ):
                continue

            subset = values[valid]
            full_masks: dict[str, pd.Series] = {}

            whitespace = subset.map(
                lambda value: isinstance(value, str) and value != value.strip()
            )
            if bool(whitespace.any()):
                full_masks["espacios"] = _full_mask(frame, valid, whitespace)

            text_values = subset[subset.map(lambda value: isinstance(value, str))]
            if len(text_values) > 1:
                keys = text_values.map(lambda value: value.strip().casefold())
                stripped = text_values.map(lambda value: value.strip())
                table = pd.DataFrame({"key": keys, "value": stripped})
                variants = table.groupby("key", dropna=False)["value"].nunique()
                multi_variant_keys = set(variants[variants > 1].index)
                if multi_variant_keys:
                    case_flags = subset.map(
                        lambda value: isinstance(value, str)
                        and value.strip().casefold() in multi_variant_keys
                    )
                    full_masks["mayusculas"] = _full_mask(frame, valid, case_flags)

            numeric_flags = subset.map(is_numeric_value)
            formatted_flags = subset.map(
                lambda value: isinstance(value, str)
                and bool(_DIGIT_RE.search(value))
                and bool(FORMATTED_NUMBER_RE.search(value))
            )
            if bool(numeric_flags.any()) and bool(formatted_flags.any()):
                plain_exists = bool((numeric_flags & ~formatted_flags).any())
                if plain_exists:
                    full_masks["numeros"] = _full_mask(frame, valid, formatted_flags)

            if not full_masks:
                continue

            union = np.logical_or.reduce(
                [mask.to_numpy() for mask in full_masks.values()]
            )
            union_series = pd.Series(union, index=frame.index, dtype=bool)
            severity = (
                Severity.MEDIUM
                if "numeros" in full_masks
                else Severity.LOW
            )

            cell_mask = pd.DataFrame(False, index=frame.index, columns=frame.columns)
            cell_mask[column] = union_series

            findings.append(
                RuleFinding(
                    finding=build_finding(
                        code=self.code,
                        rule_name=self.name,
                        category="consistency",
                        column=str(column),
                        severity=severity,
                        affected_count=int(union_series.sum()),
                        description=(
                            f"La columna «{column}» tiene {int(union_series.sum())} "
                            "valores con inconsistencias de formato "
                            f"({', '.join(full_masks)})."
                        ),
                        explanation=(
                            "Se detectaron espacios sobrantes, variantes de "
                            "mayúsculas/minúsculas o formatos numéricos mezclados."
                        ),
                        recommendation=(
                            "Estándarizar el formato en la fuente y documentar la "
                            "regla. No aplicar transformaciones automáticas sin "
                            "validación."
                        ),
                        row_mask=union_series,
                    ),
                    cell_mask=cell_mask,
                )
            )

        return findings