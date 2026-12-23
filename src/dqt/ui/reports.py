"""Report generation and export preview page."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..models import QualityResult
from ..reporting.report_builder import (
    components_to_dataframe,
    findings_to_dataframe,
    profiles_to_dataframe,
)
from .components import downloads
from .theme import empty_state, kpi_grid, page_header, section_title


def _severity_counts(result: QualityResult) -> dict[str, int]:
    counts = {"high": 0, "medium": 0, "low": 0, "info": 0}
    for finding in result.findings:
        counts[finding.severity.value] = counts.get(finding.severity.value, 0) + 1
    return counts


def _profile_table(result: QualityResult) -> pd.DataFrame:
    frame = profiles_to_dataframe(result)
    if frame.empty:
        return frame
    return frame[
        [
            "columna",
            "tipo_inferido",
            "filas",
            "vacios",
            "porcentaje_vacios",
            "unicos",
        ]
    ].copy()


def render_reportes(result: QualityResult | None) -> None:
    """Render the reporting workspace with preview and export actions."""

    page_header(
        "Reportes",
        "Genera una vista previa ejecutiva o técnica y exporta HTML/Excel "
        "sin modificar el archivo original.",
        badge="HTML / XLSX" if result is not None else "Sin análisis",
        badge_tone="neutral" if result is not None else "warn",
    )

    if result is None:
        empty_state(
            "No hay un análisis para reportar",
            "Ejecuta un análisis en «Analizar datos» o carga un dataset de "
            "prueba para habilitar la vista previa y las exportaciones.",
            "Vuelve a «Analizar datos» y pulsa «Ejecutar análisis».",
        )
        return

    components = result.components
    severity_counts = _severity_counts(result)
    total_issues = len(result.findings)
    completeness = max(0.0, 1.0 - components.missing_ratio)
    validity = max(0.0, 1.0 - components.invalid_type_ratio)
    consistency = max(0.0, 1.0 - components.consistency_ratio)

    st.markdown(
        f"""
        <div class="dqt-banner">
          <p class="dqt-banner-title">Informe de {result.file_name}</p>
          <p>
            Hoja: {result.sheet or "—"} · {result.rows:,} filas × {result.columns:,}
            columnas · Generado: {result.generated_at:%Y-%m-%d %H:%M}
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    kpi_grid(
        [
            ("Score", f"{components.score:.1f}/100", "Sin cambios en la fórmula", "good"),
            ("Filas", f"{result.rows:,}", "Dataset analizado", "neutral"),
            ("Columnas", f"{result.columns:,}", "Perfilado del motor", "neutral"),
            (
                "Incidencias",
                f"{total_issues:,}",
                f"{severity_counts.get('high', 0)} críticas",
                "bad" if total_issues else "good",
            ),
        ],
        per_row=4,
    )

    section_title("Vista previa del reporte", "Resumen ejecutivo y datos de cobertura.")
    left, right = st.columns(2)
    with left:
        st.markdown("**Calidad por dimensión**")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Dimensión": "Sin faltantes", "Porcentaje": f"{completeness:.2%}"},
                    {"Dimensión": "Validez de tipos", "Porcentaje": f"{validity:.2%}"},
                    {
                        "Dimensión": "Consistencia de formato",
                        "Porcentaje": f"{consistency:.2%}",
                    },
                ]
            ),
            hide_index=True,
            width="stretch",
        )
    with right:
        st.markdown("**Severidades**")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Severidad": "Alta", "Incidencias": severity_counts.get("high", 0)},
                    {"Severidad": "Media", "Incidencias": severity_counts.get("medium", 0)},
                    {"Severidad": "Baja", "Incidencias": severity_counts.get("low", 0)},
                    {"Severidad": "Información", "Incidencias": severity_counts.get("info", 0)},
                ]
            ),
            hide_index=True,
            width="stretch",
        )

    section_title("Resumen de incidencias", "Hallazgos del motor y columnas más afectadas.")
    findings = findings_to_dataframe(result)
    if findings.empty:
        st.success("Este análisis no generó incidencias.")
    else:
        st.dataframe(
            findings[["codigo", "regla", "categoria", "severidad", "columna", "afectadas"]]
            .rename(
                columns={
                    "codigo": "Código",
                    "regla": "Regla",
                    "categoria": "Categoría",
                    "severidad": "Severidad",
                    "columna": "Columna",
                    "afectadas": "Afectadas",
                }
            ),
            hide_index=True,
            width="stretch",
        )

    section_title(
        "Síntesis técnica de perfilado",
        "Metadatos de columnas; no se incluyen valores de celdas.",
    )
    profiles = _profile_table(result)
    if profiles.empty:
        st.info("El análisis no incluye columnas para el anexo técnico.")
    else:
        st.dataframe(profiles, hide_index=True, width="stretch")

    st.caption(
        "Los exportadores incluyen metadatos, perfiles e incidencias. "
        "No exportan valores de celdas ni muestras originales."
    )

    section_title("Exportación", "Elige el formato y descarga el archivo en una nueva ruta.")
    st.markdown("**Secciones**")
    st.checkbox("Resumen de score", value=True)
    st.checkbox("Resumen de incidencias", value=True)
    st.checkbox("Resumen de perfilado", value=True)
    st.checkbox(
        "Anexo de muestras afectadas",
        value=False,
        disabled=True,
    )
    st.caption(
        "El anexo de muestras no está disponible para proteger datos; "
        "la exportación usa metadatos y agregados."
    )

    downloads(result)
    st.caption(
        "Los botones descargan una copia nueva con marca de tiempo; no "
        "sobrescriben el archivo original ni modifican el dataset."
    )