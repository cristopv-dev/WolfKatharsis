"""Build the structured view used by both exporters and the dashboard."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..models import ColumnProfile, Finding, QualityResult


@dataclass(frozen=True)
class ReportData:
    result: QualityResult
    profiles: tuple[ColumnProfile, ...]
    findings: tuple[Finding, ...]
    severity_counts: dict[str, int]
    category_counts: dict[str, int]


def build_report(result: QualityResult) -> ReportData:
    """Aggregate counts without altering the underlying result."""

    severity_counts = {"high": 0, "medium": 0, "low": 0, "info": 0}
    category_counts: dict[str, int] = {}
    for finding in result.findings:
        severity_counts[finding.severity.value] = (
            severity_counts.get(finding.severity.value, 0) + 1
        )
        category_counts[finding.category] = category_counts.get(finding.category, 0) + 1

    return ReportData(
        result=result,
        profiles=result.column_profiles,
        findings=result.findings,
        severity_counts=severity_counts,
        category_counts=category_counts,
    )


def profiles_to_dataframe(result: QualityResult) -> pd.DataFrame:
    """Return profiles as export-friendly rows."""

    rows = []
    for profile in result.column_profiles:
        rows.append(
            {
                "columna": profile.name,
                "tipo_inferido": profile.inferred_type,
                "filas": profile.row_count,
                "vacios": profile.missing_count,
                "porcentaje_vacios": round(profile.missing_percent, 4),
                "unicos": profile.unique_count,
                "cardinalidad": profile.cardinality,
                "minimo": profile.min_value,
                "maximo": profile.max_value,
                "media": profile.mean,
                "mediana": profile.median,
                "longitud_minima": profile.min_length,
                "longitud_maxima": profile.max_length,
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "columna",
            "tipo_inferido",
            "filas",
            "vacios",
            "porcentaje_vacios",
            "unicos",
            "cardinalidad",
            "minimo",
            "maximo",
            "media",
            "mediana",
            "longitud_minima",
            "longitud_maxima",
        ],
    )


def findings_to_dataframe(result: QualityResult) -> pd.DataFrame:
    """Return findings as export-friendly rows, including row references."""

    rows = []
    for finding in result.findings:
        rows.append(
            {
                "codigo": finding.code,
                "regla": finding.rule_name,
                "categoria": finding.category,
                "severidad": finding.severity.value,
                "columna": finding.column or "",
                "afectadas": finding.affected_count,
                "descripcion": finding.description,
                "explicacion": finding.explanation,
                "recomendacion": finding.recommendation,
                "filas": "; ".join(str(index) for index in finding.row_indices),
                "filas_truncadas": finding.rows_truncated,
                "columnas_clave": "; ".join(finding.key_columns),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "codigo",
            "regla",
            "categoria",
            "severidad",
            "columna",
            "afectadas",
            "descripcion",
            "explicacion",
            "recomendacion",
            "filas",
            "filas_truncadas",
            "columnas_clave",
        ],
    )


def components_to_dataframe(result: QualityResult) -> pd.DataFrame:
    """Return score components and their weighted penalties."""

    components = result.components
    rows = [
        ("N - faltantes", components.missing_ratio, components.missing_penalty),
        ("D - duplicados", components.duplicate_ratio, components.duplicate_penalty),
        ("T - tipos inválidos", components.invalid_type_ratio, components.invalid_type_penalty),
        ("C - formato", components.consistency_ratio, components.consistency_penalty),
    ]
    return pd.DataFrame(
        [
            {"componente": name, "proporcion": ratio, "penalizacion_ponderada": penalty}
            for name, ratio, penalty in rows
        ]
        + [
            {
                "componente": "Puntuación final (0-100)",
                "proporcion": components.score / 100.0,
                "penalizacion_ponderada": 0.0,
            }
        ]
    )