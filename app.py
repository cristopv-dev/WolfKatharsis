"""Local Streamlit dashboard for the Data Quality Toolkit."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from dqt.application.analyze import analyze_source
from dqt.config import APP_NAME, APP_VERSION, MAX_FILE_BYTES
from dqt.errors import DataQualityError
from dqt.ingestion.excel_reader import excel_sheet_names
from dqt.models import score_band
from dqt.reporting.excel_exporter import build_excel_bytes
from dqt.reporting.html_exporter import build_html
from dqt.reporting.report_builder import (
    components_to_dataframe,
    findings_to_dataframe,
    profiles_to_dataframe,
)
from dqt.storage.history import HistoryError, HistoryStore

st.set_page_config(
    page_title=f"{APP_NAME} {APP_VERSION}",
    page_icon="📊",
    layout="wide",
)

st.markdown(
    """
    <style>
      .block-container { max-width: 1250px; padding-top: 2rem; }
      .stButton button { border-radius: 8px; }
      footer { visibility: hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)

SEVERITY_LABELS = {
    "high": "Alta",
    "medium": "Media",
    "low": "Baja",
    "info": "Información",
}

BAND_LABELS = {
    "excellent": "Excelente",
    "good": "Bueno",
    "fair": "Regular",
    "poor": "Deficiente",
    "critical": "Crítico",
}

CATEGORY_LABELS = {
    "missing": "Faltantes",
    "duplicates": "Duplicados",
    "data_type": "Tipos de datos",
    "consistency": "Formato",
    "constant": "Constantes",
}


def _source_key(file_name: str, sheet: str | None) -> str:
    return f"{file_name}:{sheet or ''}"


with st.sidebar:
    st.header("Análisis")
    uploaded = st.file_uploader("Selecciona un archivo CSV o XLSX", type=["csv", "xlsx"])

    sheet: str | None = None
    if uploaded is not None and uploaded.name.lower().endswith(".xlsx"):
        try:
            sheets = excel_sheet_names(uploaded.getvalue(), file_name=uploaded.name)
        except DataQualityError as exc:
            st.error(str(exc))
        except Exception:
            st.error("No se pudo leer las hojas del archivo Excel.")
        else:
            sheet = st.selectbox("Hoja", sheets, index=0)

    run_clicked = st.button(
        "Ejecutar análisis",
        type="primary",
        disabled=uploaded is None,
    )

    st.caption(f"Tamaño máximo: {MAX_FILE_BYTES / (1024 * 1024):.0f} MB")
    st.caption("Procesamiento local. Sin telemetría ni conexiones externas.")

    with st.expander("Historial reciente"):
        try:
            store = HistoryStore()
            records = store.recent(10)
            if not records:
                st.write("Sin registros.")
            else:
                labels = {
                    record.id: (
                        f"#{record.id} · {record.file_name} · "
                        f"{record.score:.1f} · {record.issues_count} incidencias"
                    )
                    for record in records
                }
                selected_id = st.selectbox(
                    "Selecciona un registro",
                    options=list(labels.keys()),
                    format_func=lambda record_id: labels[record_id],
                )
                if st.button("Eliminar registro seleccionado"):
                    if store.delete(selected_id):
                        st.success("Registro eliminado.")
                    else:
                        st.error("No se encontró el registro.")
                    st.rerun()
        except HistoryError as exc:
            st.warning(f"Historial no disponible: {exc}")

st.title(f"{APP_NAME}")
st.caption(
    "Perfilado local de CSV/XLSX, reglas explícitas de calidad y reportes "
    "descargables. Los archivos de entrada no se modifican."
)

result = None
source_key: str | None = None

if run_clicked and uploaded is not None:
    source_type = "xlsx" if uploaded.name.lower().endswith(".xlsx") else "csv"
    source_key = _source_key(uploaded.name, sheet)
    st.session_state["source_key"] = source_key

    with st.spinner("Analizando..."):
        try:
            result = analyze_source(
                uploaded.getvalue(),
                file_name=uploaded.name,
                source_type=source_type,
                sheet_name=sheet,
            )
            st.session_state["result"] = result
            try:
                HistoryStore().record(result)
                st.session_state.pop("history_notice", None)
            except HistoryError as history_exc:
                st.session_state["history_notice"] = str(history_exc)
        except DataQualityError as exc:
            st.session_state.pop("result", None)
            st.error(str(exc))
            st.stop()
        except Exception:
            st.session_state.pop("result", None)
            st.error(
                "Ocurrió un error inesperado al analizar el archivo. "
                "Revisa el formato e intenta nuevamente."
            )
            st.stop()

current_key = st.session_state.get("source_key")
result = st.session_state.get("result")

if uploaded is None:
    st.info("Carga un archivo CSV o XLSX desde el panel izquierdo para comenzar.")
elif result is None or current_key != _source_key(uploaded.name, sheet):
    st.info("Selecciona un archivo y pulsa «Ejecutar análisis» para ver el resultado.")
else:
    if "history_notice" in st.session_state:
        st.warning(
            "El análisis se completó, pero el historial no disponible: "
            f"{st.session_state['history_notice']}"
        )

    st.success("Análisis completado.")
    components = result.components

    st.subheader(
        f"Puntuación de calidad: {components.score:.1f}/100 — "
        f"{BAND_LABELS.get(score_band(components.score), '')}"
    )
    st.progress(components.score / 100.0)
    st.caption(
        "Puntuación heurística de triage. No es una certificación universal "
        "de calidad de datos."
    )

    metric_columns = st.columns(5)
    metric_columns[0].metric("Filas", f"{result.rows:,}")
    metric_columns[1].metric("Columnas", f"{result.columns:,}")
    metric_columns[2].metric(
        "Datos faltantes",
        f"{components.missing_ratio * 100:.2f}%",
    )
    metric_columns[3].metric(
        "Filas duplicadas adicionales",
        f"{components.duplicate_ratio * 100:.2f}%",
    )
    metric_columns[4].metric("Incidencias", f"{len(result.findings):,}")

    with st.expander("Cómo se calcula la puntuación", expanded=False):
        st.markdown(
            "Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C). "
            "N, T y C se calculan sobre celdas; D sobre filas. "
            "Cada categoría usa máscaras disjuntas para evitar doble conteo."
        )
        st.dataframe(components_to_dataframe(result), hide_index=True, width="stretch")
        st.caption(
            "Esta puntuación es una señal de triage, no una certificación. "
            "Revisa las incidencias y el contexto de negocio antes de actuar."
        )

    st.subheader("Calidad por columna")
    st.dataframe(
        profiles_to_dataframe(result),
        hide_index=True,
        width="stretch",
    )

    st.subheader("Incidencias detectadas")
    all_findings = list(result.findings)
    severity_options = ["high", "medium", "low", "info"]
    category_options = sorted({finding.category for finding in all_findings})

    selected_severities = st.multiselect(
        "Filtrar por severidad",
        options=severity_options,
        default=severity_options,
    )
    selected_categories = st.multiselect(
        "Filtrar por categoría",
        options=category_options,
        default=category_options,
    )

    filtered = [
        finding
        for finding in all_findings
        if (not selected_severities or finding.severity.value in selected_severities)
        and (not selected_categories or finding.category in selected_categories)
    ]

    if not filtered:
        st.info("No hay incidencias para los filtros seleccionados.")
    else:
        frame = findings_to_dataframe(result)
        if selected_severities:
            frame = frame[frame["severidad"].isin(selected_severities)]
        if selected_categories:
            frame = frame[frame["categoria"].isin(selected_categories)]
        st.dataframe(frame, hide_index=True, width="stretch")

        with st.expander("Detalle de una incidencia"):
            labels = {
                finding: (
                    f"{finding.code} — {finding.column or 'Dataset completo'} "
                    f"({SEVERITY_LABELS.get(finding.severity.value, finding.severity.value)})"
                )
                for finding in filtered
            }
            selected = st.selectbox(
                "Selecciona una incidencia",
                options=list(labels.keys()),
                format_func=lambda finding: labels[finding],
            )
            st.markdown(f"**Descripción:** {selected.description}")
            st.markdown(f"**Explicación:** {selected.explanation}")
            st.markdown(f"**Recomendación:** {selected.recommendation}")
            if selected.row_indices:
                shown = ", ".join(str(index) for index in selected.row_indices[:20])
                suffix = " …" if selected.rows_truncated else ""
                st.caption(
                    f"Filas mostradas (máximo 20 de {selected.affected_count}): "
                    f"{shown}{suffix}"
                )
            if selected.key_columns:
                st.caption(f"Columnas clave: {' + '.join(selected.key_columns)}")

    st.subheader("Descargar reportes")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    st.download_button(
        "Descargar reporte HTML",
        build_html(result).encode("utf-8"),
        file_name=f"dqt_report_{timestamp}.html",
        mime="text/html",
    )
    st.download_button(
        "Descargar reporte Excel",
        build_excel_bytes(result),
        file_name=f"dqt_report_{timestamp}.xlsx",
        mime=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )