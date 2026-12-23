"""Presentation for extended diagnostics.

The page consumes the current in-memory analysis and never re-reads the source.
All values shown are aggregates or structural coordinates, never cell contents.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..models import QualityResult


def _missing_table(diagnostics) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Columnas": ", ".join(combination.columns) or "(sin columnas)",
                "Filas": combination.count,
            }
            for combination in diagnostics.missing.top_combinations
        ],
        columns=["Columnas", "Filas"],
    )


def _unicode_table(diagnostics) -> pd.DataFrame:
    rows = [
        {
            "columna": profile.name,
            "espacios_inflados": profile.leading_trailing_whitespace,
            "espacios_repetidos": profile.repeated_whitespace,
            "espacio_no_separable": profile.non_breaking_spaces,
            "invisibles_formato": profile.invisible_or_format_chars,
            "control": profile.control_characters,
            "nfkc": profile.needs_nfkc,
            "celdas_con_problemas": profile.cells_with_issues,
        }
        for profile in diagnostics.unicode
        if profile.cells_with_issues
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "columna",
            "espacios_inflados",
            "espacios_repetidos",
            "espacio_no_separable",
            "invisibles_formato",
            "control",
            "nfkc",
            "celdas_con_problemas",
        ],
    )


def _mad_table(result: QualityResult) -> pd.DataFrame:
    rows = [
        {
            "columna": detail.profile.name,
            "mediana": detail.profile.median,
            "mad": detail.profile.mad,
            "atipicos_mad": detail.profile.mad_outlier_count,
            "atipicos_iqr": detail.profile.outlier_count,
        }
        for detail in result.column_details
        if detail.profile.inferred_type == "numeric"
        and detail.profile.mad is not None
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "columna",
            "mediana",
            "mad",
            "atipicos_mad",
            "atipicos_iqr",
        ],
    )


def _correlation_table(diagnostics) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "column_a": pair.column_a,
                "column_b": pair.column_b,
                "coeficiente": pair.coefficient,
                "pares_no_faltantes": pair.paired_values,
            }
            for pair in diagnostics.dependencies.correlations
        ],
        columns=["column_a", "column_b", "coeficiente", "pares_no_faltantes"],
    )


def _dependency_table(diagnostics) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "determinante": item.determinant,
                "dependiente": item.dependent,
                "cobertura": item.coverage,
                "violaciones": item.violations,
                "valores_determinante": item.determinant_values,
            }
            for item in diagnostics.dependencies.functional_dependencies
        ],
        columns=[
            "determinante",
            "dependiente",
            "cobertura",
            "violaciones",
            "valores_determinante",
        ],
    )


def render_extended_diagnostics(result: QualityResult) -> None:
    """Render extended diagnostics for the current analysis."""

    diagnostics = result.diagnostics
    if diagnostics is None:
        st.warning(
            "El análisis actual no incluye diagnóstico extendido. "
            "Vuelve a ejecutar el análisis."
        )
        return

    st.subheader("Diagnóstico extendido")
    st.caption(
        "Evidencia agregada para revisión manual. No modifica el dataset, "
        "no cambia el Quality Score y no muestra valores de celda."
    )

    st.markdown("### Patrones de nulos")
    columns = st.columns(4)
    columns[0].metric(
        "Filas completas",
        f"{diagnostics.missing.complete_rows:,}",
        f"de {diagnostics.missing.rows:,}",
    )
    columns[1].metric(
        "Filas con algún faltante",
        f"{diagnostics.missing.rows_any_missing:,}",
        f"{diagnostics.missing.rows_any_missing / diagnostics.missing.rows:.1%}"
        if diagnostics.missing.rows
        else "0.0%",
    )
    columns[2].metric(
        "Filas con todo faltante",
        f"{diagnostics.missing.rows_all_missing:,}",
    )
    columns[3].metric(
        "Columnas siempre vacías",
        f"{diagnostics.missing.columns_all_missing:,}",
    )
    table = _missing_table(diagnostics)
    if table.empty:
        st.success("No hay patrones de nulos que mostrar.")
    else:
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption(
            "Las combinaciones se agrupan por columnas faltantes; el top 10 "
            "más frecuente se muestra. No se conservan valores de celda."
        )

    st.markdown("### Unicode y espacios")
    unicode_table = _unicode_table(diagnostics)
    if unicode_table.empty:
        st.success("No se detectaron problemas de espacios/Unicode en las columnas de texto.")
    else:
        st.dataframe(unicode_table, hide_index=True, width="stretch")
        st.caption(
            "Conteos por columna. `nfkc` indica celdas cuya representación "
            "cambiaría con normalización NFKC; no se aplica automáticamente."
        )

    st.markdown("### Dispersión robusta (MAD)")
    mad_table = _mad_table(result)
    if mad_table.empty:
        st.info("No hay columnas numéricas con datos suficientes para calcular MAD.")
    else:
        st.dataframe(mad_table, hide_index=True, width="stretch")
        st.caption(
            "MAD = mediana(|x - mediana|). El conteo usa z modificado "
            "0,6745 × (x - mediana) / MAD > 3,5. Es una señal exploratoria; "
            "no corrige ni elimina valores."
        )

    st.markdown("### Dependencias candidatas")
    correlations = _correlation_table(diagnostics)
    dependencies = _dependency_table(diagnostics)
    if correlations.empty and dependencies.empty:
        st.info("No se detectaron correlaciones fuertes ni dependencias funcionales candidatas.")
    else:
        if not correlations.empty:
            st.markdown("**Correlaciones fuertes (|r| ≥ 0,9)**")
            st.dataframe(correlations, hide_index=True, width="stretch")
        if not dependencies.empty:
            st.markdown("**Dependencias funcionales candidatas**")
            st.dataframe(dependencies, hide_index=True, width="stretch")
        st.caption(
            "La correlación no implica causalidad. Una dependencia funcional es "
            "una hipótesis a validar con negocio; no prueba que una columna sea clave."
        )

    st.markdown("### Estructura Excel")
    excel = diagnostics.excel
    if excel is None:
        st.caption(
            "El análisis actual es CSV o no proviene de una hoja XLSX; "
            "la estructura de libro no aplica."
        )
        return

    metrics = st.columns(4)
    metrics[0].metric("Hoja", excel.sheet)
    metrics[1].metric("Dimensión", f"{excel.max_row:,} × {excel.max_column:,}")
    metrics[2].metric("Celdas combinadas", f"{excel.merged_range_count:,}")
    metrics[3].metric(
        "Posibles filas de título",
        f"{excel.possible_title_rows:,}",
    )
    st.caption(
        "Encabezados vacíos: "
        f"{len(excel.blank_headers)} · duplicados: "
        f"{len(excel.duplicate_headers)} · filas separadoras: "
        f"{len(excel.separator_rows)} · posibles varias tablas: "
        f"{'Sí' if excel.possible_multiple_tables else 'No'}."
    )
    for note in excel.notes:
        st.write(f"- {note}")
    if excel.merged_ranges:
        ranges = pd.DataFrame(
            [
                {
                    "desde_fila": item[0],
                    "desde_columna": item[1],
                    "hasta_fila": item[2],
                    "hasta_columna": item[3],
                }
                for item in excel.merged_ranges
            ],
            columns=[
                "desde_fila",
                "desde_columna",
                "hasta_fila",
                "hasta_columna",
            ],
        )
        st.dataframe(ranges, hide_index=True, width="stretch")
        st.caption(
            "Solo las primeras 20 combinaciones combinadas se listan; el "
            "conteo total puede ser mayor."
        )