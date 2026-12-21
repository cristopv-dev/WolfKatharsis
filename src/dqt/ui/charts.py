"""Altair visualizations built exclusively from a QualityResult."""

from __future__ import annotations

from collections import Counter

import altair as alt
import pandas as pd

from ..models import ColumnDetail, QualityResult
from ..reporting.report_builder import build_report
from .labels import CATEGORY_LABELS, SEVERITY_LABELS

SEVERITY_COLORS = {
    "high": "#b44a3f",
    "medium": "#b7791f",
    "low": "#2f6fbe",
    "info": "#5b6770",
}


def _dataframe(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=columns)


def severity_data(result: QualityResult) -> pd.DataFrame:
    """Return real severity counts from the analysis result."""

    report = build_report(result)
    rows = [
        {
            "severidad": severity,
            "etiqueta": SEVERITY_LABELS.get(severity, severity.title()),
            "incidencias": count,
        }
        for severity, count in report.severity_counts.items()
        if count
    ]
    return _dataframe(rows, ["severidad", "etiqueta", "incidencias"])


def category_data(result: QualityResult) -> pd.DataFrame:
    """Return real category counts from the analysis result."""

    report = build_report(result)
    rows = [
        {
            "categoria": category,
            "etiqueta": CATEGORY_LABELS.get(category, category.replace("_", " ").title()),
            "incidencias": count,
        }
        for category, count in report.category_counts.items()
        if count
    ]
    frame = _dataframe(rows, ["categoria", "etiqueta", "incidencias"])
    if not frame.empty:
        frame = frame.sort_values("incidencias", ascending=False)
    return frame


def missing_data(result: QualityResult) -> pd.DataFrame:
    """Return per-column missing counts and percentages."""

    rows = [
        {
            "columna": profile.name,
            "faltantes": profile.missing_count,
            "porcentaje": round(profile.missing_percent * 100, 4),
        }
        for profile in result.column_profiles
    ]
    frame = _dataframe(rows, ["columna", "faltantes", "porcentaje"])
    if not frame.empty:
        frame = frame.sort_values(["porcentaje", "columna"], ascending=[False, True])
    return frame


def types_data(result: QualityResult) -> pd.DataFrame:
    """Return inferred data-type counts."""

    counts = Counter(profile.inferred_type for profile in result.column_profiles)
    rows = [
        {"tipo": tipo, "etiqueta": tipo.replace("_", " ").title(), "columnas": count}
        for tipo, count in counts.items()
    ]
    frame = _dataframe(rows, ["tipo", "etiqueta", "columnas"])
    if not frame.empty:
        frame = frame.sort_values("columnas", ascending=False)
    return frame


def components_data(result: QualityResult) -> pd.DataFrame:
    """Return the weighted score components and their ratios."""

    components = result.components
    rows = [
        {
            "componente": "N · Faltantes",
            "penalizacion": components.missing_penalty,
            "proporcion": components.missing_ratio,
        },
        {
            "componente": "D · Duplicados",
            "penalizacion": components.duplicate_penalty,
            "proporcion": components.duplicate_ratio,
        },
        {
            "componente": "T · Tipos inválidos",
            "penalizacion": components.invalid_type_penalty,
            "proporcion": components.invalid_type_ratio,
        },
        {
            "componente": "C · Formato",
            "penalizacion": components.consistency_penalty,
            "proporcion": components.consistency_ratio,
        },
    ]
    return _dataframe(rows, ["componente", "penalizacion", "proporcion"])


def _bar(
    data: pd.DataFrame,
    x: str,
    y: str,
    *,
    color: object | None = None,
    tooltip: list[alt.Tooltip] | None = None,
    height: int = 300,
) -> alt.Chart:
    chart = alt.Chart(data).mark_bar(cursor="pointer")
    encode = {
        "x": alt.X(x, title=x.replace("_", " ").title()),
        "y": alt.Y(y, title=None),
    }
    if color is not None:
        encode["color"] = color
    if tooltip is not None:
        encode["tooltip"] = tooltip
    return chart.encode(**encode).properties(height=height)


def severity_chart(result: QualityResult) -> alt.Chart | None:
    """Return a severity distribution chart, or None when there are no findings."""

    data = severity_data(result)
    if data.empty:
        return None
    labels = data["etiqueta"].tolist()
    return _bar(
        data,
        x="incidencias",
        y="etiqueta",
        color=alt.Color(
            "severidad:N",
            scale=alt.Scale(
                domain=list(SEVERITY_LABELS),
                range=[SEVERITY_COLORS[key] for key in SEVERITY_LABELS],
            ),
            legend=None,
        ),
        tooltip=[
            alt.Tooltip("etiqueta:N", title="Severidad"),
            alt.Tooltip("incidencias:Q", title="Incidencias"),
        ],
    ).properties(height=300).encode(
        y=alt.Y("etiqueta:N", sort=labels, title=None)
    )


def category_chart(result: QualityResult) -> alt.Chart | None:
    """Return a category distribution chart, or None when there are no findings."""

    data = category_data(result)
    if data.empty:
        return None
    return _bar(
        data,
        x="incidencias",
        y="etiqueta",
        color=alt.value("#2f6fbe"),
        tooltip=[
            alt.Tooltip("etiqueta:N", title="Categoría"),
            alt.Tooltip("incidencias:Q", title="Incidencias"),
        ],
    ).properties(height=300).encode(
        y=alt.Y("etiqueta:N", sort="-x", title=None)
    )


def missing_chart(result: QualityResult) -> alt.Chart | None:
    """Return missing values by column, or None when nothing is missing."""

    data = missing_data(result)
    if data.empty or data["porcentaje"].max() <= 0:
        return None
    return _bar(
        data,
        x="porcentaje",
        y="columna",
        color=alt.value("#b7791f"),
        tooltip=[
            alt.Tooltip("columna:N", title="Columna"),
            alt.Tooltip("faltantes:Q", title="Celdas faltantes"),
            alt.Tooltip("porcentaje:Q", title="% faltantes", format=".2f"),
        ],
    ).properties(height=320).encode(
        y=alt.Y("columna:N", sort="-x", title=None)
    )


def types_chart(result: QualityResult) -> alt.Chart | None:
    """Return inferred data-type counts, or None when there are no columns."""

    data = types_data(result)
    if data.empty:
        return None
    return _bar(
        data,
        x="columnas",
        y="etiqueta",
        color=alt.value("#2f6fbe"),
        tooltip=[
            alt.Tooltip("etiqueta:N", title="Tipo"),
            alt.Tooltip("columnas:Q", title="Columnas"),
        ],
    ).properties(height=300).encode(
        y=alt.Y("etiqueta:N", sort="-x", title=None)
    )


def components_chart(result: QualityResult) -> alt.Chart:
    """Return a weighted score-component chart."""

    data = components_data(result)
    return _bar(
        data,
        x="penalizacion",
        y="componente",
        color=alt.value("#b44a3f"),
        tooltip=[
            alt.Tooltip("componente:N", title="Componente"),
            alt.Tooltip("proporcion:Q", title="Proporción", format=".4f"),
            alt.Tooltip("penalizacion:Q", title="Penalización", format=".4f"),
        ],
    ).properties(height=280).encode(
        y=alt.Y("componente:N", sort="-x", title=None)
    )


def numeric_histogram_data(detail: ColumnDetail) -> pd.DataFrame:
    """Return histogram rows for a numeric column detail."""

    if detail.histogram is None:
        return pd.DataFrame(columns=["intervalo", "centro", "conteo"])
    rows = []
    for index, count in enumerate(detail.histogram.counts):
        start = detail.histogram.edges[index]
        end = detail.histogram.edges[index + 1]
        rows.append(
            {
                "intervalo": f"{start:.10g}–{end:.10g}",
                "centro": (start + end) / 2,
                "conteo": count,
            }
        )
    return pd.DataFrame(rows, columns=["intervalo", "centro", "conteo"])


def numeric_histogram_chart(detail: ColumnDetail) -> alt.Chart | None:
    """Return a numeric histogram, or None when there is no numeric data."""

    data = numeric_histogram_data(detail)
    if data.empty:
        return None
    return (
        alt.Chart(data)
        .mark_bar(cursor="pointer")
        .encode(
            x=alt.X("centro:Q", title="Valor"),
            y=alt.Y("conteo:Q", title="Frecuencia"),
            tooltip=[
                alt.Tooltip("intervalo:N", title="Intervalo"),
                alt.Tooltip("conteo:Q", title="Frecuencia"),
            ],
        )
        .properties(height=320)
    )


def categorical_frequency_data(detail: ColumnDetail) -> pd.DataFrame:
    """Return top category counts plus an optional other bucket."""

    rows = [{"valor": value, "frecuencia": count} for value, count in detail.values]
    if detail.other_count:
        rows.append({"valor": "Otros", "frecuencia": detail.other_count})
    return pd.DataFrame(rows, columns=["valor", "frecuencia"])


def categorical_frequency_chart(detail: ColumnDetail) -> alt.Chart | None:
    """Return a category frequency chart, or None when there is no data."""

    data = categorical_frequency_data(detail)
    if data.empty:
        return None
    return (
        alt.Chart(data)
        .mark_bar(cursor="pointer")
        .encode(
            x=alt.X("frecuencia:Q", title="Frecuencia"),
            y=alt.Y("valor:N", title=None, sort="-x"),
            tooltip=[
                alt.Tooltip("valor:N", title="Valor"),
                alt.Tooltip("frecuencia:Q", title="Frecuencia"),
            ],
        )
        .properties(height=420)
    )


def temporal_distribution_data(detail: ColumnDetail) -> pd.DataFrame:
    """Return period counts for a date-like column detail."""

    rows = [{"periodo": period, "conteo": count} for period, count in detail.period_counts]
    return pd.DataFrame(rows, columns=["periodo", "conteo"])


def temporal_distribution_chart(detail: ColumnDetail) -> alt.Chart | None:
    """Return a temporal frequency chart, or None when there is no data."""

    data = temporal_distribution_data(detail)
    if data.empty:
        return None
    labels = data["periodo"].tolist()
    return (
        alt.Chart(data)
        .mark_bar(cursor="pointer")
        .encode(
            x=alt.X("periodo:N", title="Periodo", sort=labels),
            y=alt.Y("conteo:Q", title="Registros"),
            tooltip=[
                alt.Tooltip("periodo:N", title="Periodo"),
                alt.Tooltip("conteo:Q", title="Registros"),
            ],
        )
        .properties(height=320)
    )