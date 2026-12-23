"""Data Profiling page and pure table helpers.

The page consumes the current in-memory :class:`QualityResult`; it never
re-reads or re-analyzes the source file.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..models import ColumnDetail, ColumnProfile, QualityResult
from ..profiling import is_constant, is_high_cardinality
from ..reporting.report_builder import (
    findings_to_dataframe,
    min_max_for_profile,
)
from .charts import (
    categorical_frequency_chart,
    numeric_histogram_chart,
    temporal_distribution_chart,
)
from .components import kpi_grid, page_header
from .diagnostics import render_extended_diagnostics
from .labels import category_label, severity_label
from .theme import section_title

TYPE_LABELS = {
    "numeric": "Numérica",
    "datetime": "Fecha/hora",
    "text": "Texto",
    "boolean": "Booleana",
    "empty": "Vacía",
}

TYPE_GROUP_LABELS = {
    "numeric": "Numérica",
    "datetime": "Fecha/hora",
    "text": "Categórica",
    "boolean": "Categórica",
    "empty": "Categórica",
}


def type_label(inferred_type: str) -> str:
    """Return a Spanish label for an inferred type."""

    return TYPE_LABELS.get(inferred_type, inferred_type.replace("_", " ").title())


def type_group(inferred_type: str) -> str:
    """Return the broad group used by the profiling summary."""

    return TYPE_GROUP_LABELS.get(inferred_type, "Categórica")


def profile_table(
    details: tuple[ColumnDetail, ...] | list[ColumnDetail],
    result: QualityResult | None = None,
) -> pd.DataFrame:
    """Build the interactive profiling table from aggregate details.

    When a result is supplied, min/max are masked for datasets with fewer
    than 10 rows; mean/median remain available. The motor values are not
    modified, only this display table.
    """

    protect_min_max = result is not None and result.rows < 10
    rows = []
    for detail in details:
        profile = detail.profile
        min_value, max_value = min_max_for_profile(profile, protect_min_max)
        rows.append(
            {
                "columna": profile.name,
                "tipo": type_label(profile.inferred_type),
                "tipo_inferido": profile.inferred_type,
                "registros": profile.row_count,
                "faltantes": profile.missing_count,
                "porcentaje_faltantes": round(profile.missing_percent, 2),
                "unicos": profile.unique_count,
                "cardinalidad": round(profile.cardinality * 100, 1),
                "minimo": min_value,
                "maximo": max_value,
                "media": profile.mean,
                "mediana": profile.median,
                "desviacion_estandar": profile.std,
                "q1": profile.q1,
                "q3": profile.q3,
                "atipicos": profile.outlier_count,
                "longitud_minima": profile.min_length,
                "longitud_maxima": profile.max_length,
                "constante": "Sí" if is_constant(profile) else "No",
                "alta_cardinalidad": (
                    "Sí" if is_high_cardinality(profile) else "No"
                ),
                "incidencias": detail.finding_count,
            }
        )
    return pd.DataFrame(rows)


def filter_profiles(
    table: pd.DataFrame,
    *,
    tipos: list[str] | tuple[str, ...] = (),
    busqueda: str = "",
    solo_faltantes: bool = False,
    solo_constantes: bool = False,
    solo_alta_cardinalidad: bool = False,
) -> pd.DataFrame:
    """Filter the profiling table without mutating the source data."""

    filtered = table
    if tipos:
        filtered = filtered[filtered["tipo_inferido"].isin(tipos)]
    if busqueda:
        filtered = filtered[
            filtered["columna"].astype(str).str.contains(
                busqueda, case=False, na=False, regex=False
            )
        ]
    if solo_faltantes:
        filtered = filtered[filtered["faltantes"] > 0]
    if solo_constantes:
        filtered = filtered[filtered["constante"] == "Sí"]
    if solo_alta_cardinalidad:
        filtered = filtered[filtered["alta_cardinalidad"] == "Sí"]
    return filtered.reset_index(drop=True)


def sort_profiles(
    table: pd.DataFrame, columna: str, ascendente: bool = True
) -> pd.DataFrame:
    """Sort a profiling table by a visible column."""

    if columna not in table.columns:
        return table
    return table.sort_values(columna, ascending=ascendente, na_position="last")


def _findings_for_column(result: QualityResult, column: str) -> pd.DataFrame:
    frame = findings_to_dataframe(result)
    if frame.empty:
        return frame
    return frame[frame["columna"] == column].copy()


def _detail_metrics(detail: ColumnDetail) -> list[tuple[str, str, str, str]]:
    profile = detail.profile
    return [
        ("Tipo", type_label(profile.inferred_type), f"{profile.row_count:,} registros", "neutral"),
        (
            "Faltantes",
            f"{profile.missing_count:,}",
            f"{profile.missing_percent:.2f}% de las celdas",
            "warn" if profile.missing_count else "good",
        ),
        (
            "Valores únicos",
            f"{profile.unique_count:,}",
            f"Cardinalidad {profile.cardinality:.2%}",
            "neutral",
        ),
        (
            "Incidencias",
            f"{detail.finding_count:,}",
            "Hallazgos asignados a la columna",
            "bad" if detail.finding_count else "good",
        ),
    ]


def _numeric_view(detail: ColumnDetail, protect_min_max: bool = False) -> None:
    profile = detail.profile
    min_value, max_value = min_max_for_profile(profile, protect_min_max)
    st.markdown("#### Distribución numérica")
    chart = numeric_histogram_chart(detail)
    if chart is None:
        st.info("La columna no tiene valores numéricos disponibles para un histograma.")
    else:
        st.altair_chart(chart, width="stretch")

    columns = st.columns(4)
    columns[0].metric("Media", "—" if profile.mean is None else f"{profile.mean:,.10g}")
    columns[1].metric("Mediana", "—" if profile.median is None else f"{profile.median:,.10g}")
    columns[2].metric("Desviación estándar", "—" if profile.std is None else f"{profile.std:,.10g}")
    columns[3].metric("Atípicos exploratorios", f"{profile.outlier_count:,}")

    stats = pd.DataFrame(
        [
            {"Métrica": "Mínimo", "Valor": "—" if min_value is None else min_value},
            {"Métrica": "Máximo", "Valor": "—" if max_value is None else max_value},
            {"Métrica": "Primer cuartil (Q1)", "Valor": "—" if profile.q1 is None else f"{profile.q1:,.10g}"},
            {"Métrica": "Tercer cuartil (Q3)", "Valor": "—" if profile.q3 is None else f"{profile.q3:,.10g}"},
            {"Métrica": "Conteo no vacío", "Valor": f"{profile.row_count - profile.missing_count:,}"},
        ]
    )
    st.dataframe(stats, hide_index=True, width="stretch")
    if profile.outlier_count:
        st.info(
            "Se detectaron posibles valores atípicos con la regla IQR "
            "(1,5 × IQR). Es una señal exploratoria; no se han corregido "
            "ni marcado como errores."
        )
    else:
        st.caption("No se detectaron valores atípicos con la regla IQR exploratoria.")


def _categorical_view(detail: ColumnDetail) -> None:
    st.markdown("#### Frecuencias de categorías")
    chart = categorical_frequency_chart(detail)
    if chart is None:
        st.info("La columna no tiene valores no vacíos para mostrar frecuencias.")
    else:
        st.altair_chart(chart, width="stretch")

    rows = [
        {
            "Valor": value,
            "Frecuencia": count,
            "Porcentaje": round(count / detail.value_total * 100, 2)
            if detail.value_total
            else 0.0,
        }
        for value, count in detail.values
    ]
    if detail.other_count:
        rows.append(
            {
                "Valor": "Otros",
                "Frecuencia": detail.other_count,
                "Porcentaje": round(
                    detail.other_count / detail.value_total * 100, 2
                )
                if detail.value_total
                else 0.0,
            }
        )
    frame = pd.DataFrame(rows, columns=["Valor", "Frecuencia", "Porcentaje"])
    st.dataframe(frame, hide_index=True, width="stretch")
    st.caption(
        "Se muestran los 20 valores más frecuentes; el resto se agrupa en "
        "«Otros». Las frecuencias son absolutas y relativas al total de "
        "valores no vacíos."
    )


def _datetime_view(detail: ColumnDetail) -> None:
    st.markdown("#### Distribución temporal")
    chart = temporal_distribution_chart(detail)
    if chart is None:
        st.info("La columna no tiene fechas válidas para distribuir por período.")
    else:
        st.altair_chart(chart, width="stretch")

    rows = [
        {
            "Periodo": period,
            "Registros": count,
            "Porcentaje": round(count / sum(value for _, value in detail.period_counts) * 100, 2)
            if detail.period_counts
            else 0.0,
        }
        for period, count in detail.period_counts
    ]
    frame = pd.DataFrame(rows, columns=["Periodo", "Registros", "Porcentaje"])
    st.dataframe(frame, hide_index=True, width="stretch")

    if detail.invalid_count or detail.ambiguous_count:
        st.warning(
            "La columna tiene "
            f"{detail.invalid_count:,} valores inválidos y "
            f"{detail.ambiguous_count:,} valores ambiguos según el motor. "
            "Revisa las incidencias de la columna antes de usarla."
        )
    else:
        st.caption(
            "No se detectaron valores de fecha inválidos o ambiguos para "
            "esta columna."
        )


def _empty_view(detail: ColumnDetail) -> None:
    st.info(
        "La columna no tiene valores no vacíos. No hay distribuciones que "
        "mostrar; la columna se informa como vacía en la tabla de perfilado."
    )


def render_data_profiling(result: QualityResult | None) -> None:
    """Render the Data Profiling section from a session result."""

    page_header(
        "Data Profiling",
        "Explora cada columna, sus distribuciones y su calidad sin reanalizar el archivo.",
        badge="Análisis en sesión" if result is not None else "Sin análisis",
        badge_tone="neutral",
        context=(
            f"{result.rows:,} filas × {result.columns:,} columnas"
            if result is not None
            else None
        ),
    )

    if result is None:
        st.info(
            "Todavía no hay un análisis disponible. Ve a «Analizar datos», "
            "sube un archivo CSV/XLSX y pulsa «Ejecutar análisis», o usa "
            "«Datos de prueba» en el panel lateral."
        )
        return

    details = getattr(result, "column_details", ())
    if not details:
        st.warning(
            "El análisis actual no incluye detalles de perfilado. "
            "Vuelve a ejecutar el análisis para cargar las distribuciones."
        )
        return

    numeric = sum(1 for detail in details if detail.profile.inferred_type == "numeric")
    datetime_columns = sum(
        1 for detail in details if detail.profile.inferred_type == "datetime"
    )
    categorical = len(details) - numeric - datetime_columns
    with_missing = sum(1 for detail in details if detail.profile.missing_count > 0)
    constant = sum(1 for detail in details if is_constant(detail.profile))
    high_cardinality = sum(
        1 for detail in details if is_high_cardinality(detail.profile)
    )
    empty = sum(1 for detail in details if detail.profile.inferred_type == "empty")

    section_title(
        "Resumen general",
        "Conteo y distribución por tipo, faltantes y constantes.",
    )
    kpi_grid(
        [
            ("Columnas", f"{len(details):,}", f"{result.rows:,} registros", "neutral", "view_column"),
            ("Numéricas", f"{numeric:,}", "Distribución y cuartiles", "neutral", "function"),
            ("Categóricas", f"{categorical:,}", "Texto, booleano o vacías", "neutral", "label"),
            ("Fechas", f"{datetime_columns:,}", "Rango y períodos", "neutral", "calendar_month"),
            (
                "Con faltantes",
                f"{with_missing:,}",
                "Columnas con celdas vacías",
                "warn" if with_missing else "good",
                "data_alert",
            ),
            (
                "Constantes",
                f"{constant:,}",
                "Un único valor no vacío",
                "warn" if constant else "good",
                "tune",
            ),
        ],
        per_row=6,
    )
    st.caption(
        f"Alta cardinalidad: {high_cardinality:,} columnas · "
        f"Vacías: {empty:,}."
    )

    protect_min_max = result.rows < 10
    table = profile_table(details, result)
    all_types = sorted(table["tipo_inferido"].dropna().unique().tolist())
    selected_types = st.multiselect(
        "Filtrar por tipo",
        options=all_types,
        default=all_types,
        format_func=type_label,
    )
    busqueda = st.text_input("Buscar columna", placeholder="Nombre de columna...")
    flags = st.columns(4)
    solo_faltantes = flags[0].checkbox("Solo con faltantes")
    solo_constantes = flags[1].checkbox("Solo constantes")
    solo_alta = flags[2].checkbox("Solo alta cardinalidad")
    sort_column = flags[3].selectbox(
        "Ordenar por",
        options=[column for column in table.columns if column != "tipo_inferido"],
        index=0,
    )
    ascendente = st.radio(
        "Dirección",
        ["Ascendente", "Descendente"],
        horizontal=True,
    )

    filtered = filter_profiles(
        table,
        tipos=selected_types,
        busqueda=busqueda,
        solo_faltantes=solo_faltantes,
        solo_constantes=solo_constantes,
        solo_alta_cardinalidad=solo_alta,
    )
    filtered = sort_profiles(filtered, sort_column, ascendente == "Ascendente")
    display_columns = [
        "columna",
        "tipo",
        "registros",
        "faltantes",
        "porcentaje_faltantes",
        "unicos",
        "minimo",
        "maximo",
        "media",
        "mediana",
        "desviacion_estandar",
    ]
    display = filtered.drop(columns=["tipo_inferido"]).reindex(columns=display_columns)
    st.dataframe(display, hide_index=True, width="stretch")
    if protect_min_max:
        st.caption(
            "Mínimo y máximo ocultos porque el dataset tiene menos de 10 filas. "
            "Media y mediana siguen visibles."
        )
    st.caption(
        f"{len(filtered)} de {len(table)} columnas. Los filtros y el orden "
        "solo afectan a la vista; no modifican el resultado ni el archivo."
    )

    st.divider()
    render_extended_diagnostics(result)
    st.divider()

    selected_name = st.selectbox(
        "Selecciona una columna para el detalle",
        options=[detail.profile.name for detail in details],
    )
    detail = next(
        item for item in details if item.profile.name == selected_name
    )
    st.subheader(selected_name)
    kpi_grid(_detail_metrics(detail), per_row=4)

    if detail.kind == "numeric":
        _numeric_view(detail, protect_min_max)
    elif detail.kind == "categorical":
        _categorical_view(detail)
    elif detail.kind == "datetime":
        _datetime_view(detail)
    else:
        _empty_view(detail)

    with st.expander("Incidencias asignadas a esta columna"):
        frame = _findings_for_column(result, selected_name)
        if frame.empty:
            st.success("No hay incidencias asignadas a esta columna.")
        else:
            frame["severidad"] = frame["severidad"].map(severity_label)
            frame["categoria"] = frame["categoria"].map(category_label)
            st.dataframe(frame, hide_index=True, width="stretch")
            st.caption(
                "Las incidencias son hallazgos del motor. Marcar algo como "
                "revisado no corrige el dato; esa lógica corresponde a la "
                "fase de incidencias."
            )