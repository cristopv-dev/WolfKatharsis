"""Missing-value rule (nulls, empty strings and whitespace-only strings)."""

from __future__ import annotations

import pandas as pd

from ..models import Severity
from ..profiling import missing_mask
from .base import Rule, RuleFinding, build_finding


class MissingValuesRule(Rule):
    code = "MISSING_VALUES"
    name = "Valores faltantes"
    category = "missing"
    severity = Severity.MEDIUM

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
            count = int(mask[column].sum())
            if count == 0:
                continue

            percent = count / len(frame) * 100
            if percent >= 50:
                severity = Severity.HIGH
            elif percent >= 10:
                severity = Severity.MEDIUM
            else:
                severity = Severity.LOW

            findings.append(
                RuleFinding(
                    finding=build_finding(
                        code=self.code,
                        rule_name=self.name,
                        category=self.category,
                        column=column,
                        severity=severity,
                        affected_count=count,
                        description=(
                            f"La columna «{column}» tiene {count} valores vacíos o nulos "
                            f"({percent:.1f}% de las filas)."
                        ),
                        explanation=(
                            "Se detectaron celdas nulas, cadenas vacías o cadenas "
                            "compuestas solo por espacios."
                        ),
                        recommendation=(
                            "Revisar el origen de los datos y completar, corregir o "
                            "eliminar esas celdas. No imputar automáticamente sin "
                            "una decisión de negocio."
                        ),
                        row_mask=mask[column],
                    )
                )
            )

        return findings