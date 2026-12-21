"""Constant-column rule."""

from __future__ import annotations

import pandas as pd

from ..models import Severity
from ..profiling import missing_mask
from .base import Rule, RuleFinding, build_finding


class ConstantColumnsRule(Rule):
    code = "CONSTANT_COLUMN"
    name = "Columnas constantes"
    category = "constant"
    severity = Severity.INFO

    def check(self, frame: pd.DataFrame) -> list[RuleFinding]:
        if frame.empty or frame.shape[1] == 0:
            return []

        mask = missing_mask(frame)
        findings: list[RuleFinding] = []

        for column in frame.columns:
            valid = ~mask[column]
            non_missing = frame[column][valid]
            if len(non_missing) == 0:
                continue

            unique_count = int(non_missing.nunique(dropna=True))
            if unique_count > 1:
                continue

            findings.append(
                RuleFinding(
                    finding=build_finding(
                        code=self.code,
                        rule_name=self.name,
                        category="constant",
                        column=str(column),
                        severity=Severity.INFO,
                        affected_count=int(valid.sum()),
                        description=(
                            f"La columna «{column}» tiene un único valor no vacío "
                            "en todo el dataset."
                        ),
                        explanation=(
                            "No hay variación útil para análisis o segmentación "
                            "en esa columna."
                        ),
                        recommendation=(
                            "Confirmar si la columna es relevante. Si no lo es, "
                            "considerar eliminarla del análisis; no modificar el "
                            "archivo original."
                        ),
                        row_mask=valid,
                    )
                )
            )

        return findings