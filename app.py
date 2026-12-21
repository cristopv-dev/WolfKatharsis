"""Local Streamlit dashboard for the Data Quality Toolkit."""

from __future__ import annotations

import streamlit as st

from dqt.application.analyze import analyze_source
from dqt.config import APP_NAME, APP_VERSION, MAX_FILE_BYTES
from dqt.demo_data import (
    DEMO_LABELS,
    build_demo_dataset,
    demo_csv_bytes,
    demo_excel_bytes,
    demo_filename,
)
from dqt.errors import DataQualityError
from dqt.ingestion.excel_reader import excel_sheet_names
from dqt.reporting.report_builder import (
    components_to_dataframe,
    findings_to_dataframe,
    profiles_to_dataframe,
)
from dqt.storage.history import HistoryError, HistoryStore
from dqt.ui.charts import (
    category_chart,
    components_chart,
    missing_chart,
    severity_chart,
    types_chart,
)
from dqt.ui.components import downloads, kpi_grid, page_header, placeholder
from dqt.ui.labels import (
    category_label,
    category_options,
    finding_label,
    score_band_label,
    severity_label,
    severity_options,
)

st.set_page_config(
    page_title=f"{APP_NAME} {APP_VERSION}",
    page_icon="📊",
    layout="wide",
)

st.markdown(
    """
    <style>
      .block-container { max-width: 1320px; padding-top: 1.5rem; }
      footer { visibility: hidden; }
      .dqt-header {
        display: flex; justify-content: space-between; align-items: center;
        gap: 18px; padding: 24px 28px; border-radius: 18px; margin-bottom: 18px;
        color: #ffffff;
        background: linear-gradient(135deg, #0d2137 0%, #1d5b88 55%, #2b7a9b 100%);
        box-shadow: 0 10px 28px rgba(13, 33, 55, 0.16);
      }
      .dqt-header-text h2 { margin: 0; font-size: 1.8rem; line-height: 1.15; }
      .dqt-header-text p { margin: 6px 0 0; opacity: 0.9; }
      .dqt-badge {
        display: inline-block; padding: 8px 13px; border-radius: 999px;
        font-size: 0.85rem; font-weight: 700; white-space: nowrap;
        background: rgba(255, 255, 255, 0.16); border: 1px solid rgba(255, 255, 255, 0.28);
      }
      .dqt-badge-good { background: rgba(27, 127, 90, 0.32); }
      .dqt-badge-warn { background: rgba(183, 121, 31, 0.34); }
      .dqt-badge-bad { background: rgba(180, 74, 63, 0.36); }
      .dqt-badge-neutral, .dqt-badge-info { background: rgba(255, 255, 255, 0.16); }
      .dqt-kpi {
        background: #ffffff; border: 1px solid #dbe3eb; border-radius: 14px;
        padding: 18px; min-height: 122px; box-shadow: 0 4px 14px rgba(15, 33, 55, 0.05);
      }
      .dqt-kpi-label {
        color: #5b6770; font-size: 0.78rem; text-transform: uppercase;
        letter-spacing: 0.04em; font-weight: 700;
      }
      .dqt-kpi-value { color: #1f2933; font-size: 1.9rem; font-weight: 700; margin-top: 8px; }
      .dqt-kpi-note { color: #5b6770; font-size: 0.84rem; margin-top: 6px; }
      .dqt-kpi-good { border-top: 4px solid #1b7f5a; }
      .dqt-kpi-warn { border-top: 4px solid #b7791f; }
      .dqt-kpi-bad { border-top: 4px solid #b44a3f; }
      .dqt-kpi-neutral { border-top: 4px solid #2f6fbe; }
      .dqt-sidebar-brand {
        color: #1f2933; font-size: 1.05rem; font-weight: 700; margin: 4px 0 10px;
      }
      .dqt-placeholder {
        background: #ffffff; border: 1px dashed #b9c6d2; border-radius: 16px;
        padding: 28px; margin: 12px 0 18px;
      }
      .dqt-placeholder-icon { font-size: 1.8rem; color: #2f6fbe; }
      .dqt-placeholder h3 { margin: 8px 0 6px; }
      .dqt-placeholder p { margin: 0; color: #5b6770; }
      .stButton button { border-radius: 9px; }
      [data-testid="stMetricLabel"] { color: #5b6770; }
    </style>
    """,
    unsafe_allow_html=True,
)

def _source_key(file_name: str, sheet: str | None) -> str:
    return f"{file_name}:{sheet or ''}"


def _load_demo(kind: str) -> None:
    """Load and analyze a synthetic demo dataset."""

    frame = build_demo_dataset(kind)  # type: ignore[arg-type]
    file_name = demo_filename(kind, "csv")
    try:
        result = analyze_source(
            demo_csv_bytes(frame),
            file_name=file_name,
            source_type="csv",
        )
    except Exception as exc:
        st.session_state.pop("result", None)
        st.session_state["demo_error"] = str(exc)
        st.error(f"No se pudo cargar el dataset de prueba: {exc}")
        st.stop()

    st.session_state["result"] = result
    st.session_state["source_key"] = _source_key(file_name, None)
    st.session_state["demo_active"] = True
    st.session_state["demo_name"] = file_name
    st.session_state.pop("demo_error", None)
    try:
        HistoryStore().record(result)
    except HistoryError as exc:
        st.session_state["history_notice"] = str(exc)


def _empty_dashboard() -> None:
    page_header(
        "Dashboard",
        "Visión general de la calidad de los datos analizados.",
        badge="Sin análisis",
        badge_tone="neutral",
    )
    st.info(
        "Todavía no hay un análisis disponible. Ve a «Analizar datos», sube un "
        "archivo CSV/XLSX y pulsa «Ejecutar análisis», o usa «Datos de prueba»."
    )
    st.markdown("### Qué verás aquí")
    left, middle, right = st.columns(3)
    left.markdown("**Indicadores**\n\nPuntuación, registros, columnas, faltantes, duplicados e incidencias.")
    middle.markdown("**Gráficos**\n\nSeveridad, categorías, faltantes por columna, tipos y componentes.")
    right.markdown("**Resultados reales**\n\nTodos los gráficos se alimentan del último análisis del motor.")


def _dashboard_kpis(result) -> list[tuple[str, str, str, str]]:
    components = result.components
    missing_cells = sum(profile.missing_count for profile in result.column_profiles)
    duplicate_rows = int(round(components.duplicate_ratio * result.rows))
    score = components.score
    if score >= 90:
        tone = "good"
    elif score >= 75:
        tone = "warn"
    else:
        tone = "bad"
    return [
        ("Quality Score", f"{score:.1f}/100", score_band_label(score), tone),
        ("Registros", f"{result.rows:,}", f"{result.columns:,} columnas", "neutral"),
        ("Columnas", f"{result.columns:,}", f"{result.rows:,} registros", "neutral"),
        (
            "Valores faltantes",
            f"{missing_cells:,}",
            f"{components.missing_ratio * 100:.2f}% de las celdas",
            "warn" if missing_cells else "good",
        ),
        (
            "Filas duplicadas",
            f"{duplicate_rows:,}",
            f"{components.duplicate_ratio * 100:.2f}% de filas adicionales",
            "warn" if duplicate_rows else "good",
        ),
        (
            "Incidencias",
            f"{len(result.findings):,}",
            "Hallazgos del motor de reglas",
            "bad" if result.findings else "good",
        ),
    ]


def render_dashboard() -> None:
    result = st.session_state.get("result")
    if result is None:
        _empty_dashboard()
        return

    components = result.components
    page_header(
        "Dashboard",
        f"Último análisis: {result.file_name}",
        badge=f"{components.score:.1f}/100 · {score_band_label(components.score)}",
        badge_tone=(
            "good"
            if components.score >= 90
            else "warn"
            if components.score >= 75
            else "bad"
        ),
    )
    kpi_grid(_dashboard_kpis(result), per_row=3)
    st.caption(
        f"Generado: {result.generated_at:%Y-%m-%d %H:%M:%S} · "
        f"Fuente: {result.source_type.upper()}"
        + (f" · Hoja: {result.sheet}" if result.sheet else "")
        + (" · Datos sintéticos" if st.session_state.get("demo_active") else "")
    )

    st.subheader("Paneles de calidad")
    left, right = st.columns(2)
    with left:
        st.markdown("#### Incidencias por severidad")
        chart = severity_chart(result)
        if chart is None:
            st.info("No hay incidencias para mostrar por severidad.")
        else:
            st.altair_chart(chart, width="stretch")
    with right:
        st.markdown("#### Incidencias por categoría")
        chart = category_chart(result)
        if chart is None:
            st.info("No hay incidencias para mostrar por categoría.")
        else:
            st.altair_chart(chart, width="stretch")

    left, right = st.columns(2)
    with left:
        st.markdown("#### Valores faltantes por columna")
        chart = missing_chart(result)
        if chart is None:
            st.info("No hay valores faltantes en este análisis.")
        else:
            st.altair_chart(chart, width="stretch")
    with right:
        st.markdown("#### Distribución de tipos de datos")
        chart = types_chart(result)
        if chart is None:
            st.info("No hay columnas para clasificar por tipo.")
        else:
            st.altair_chart(chart, width="stretch")

    st.markdown("#### Componentes del Quality Score")
    st.altair_chart(components_chart(result), width="stretch")
    with st.expander("Tabla de componentes"):
        st.dataframe(components_to_dataframe(result), hide_index=True, width="stretch")
    st.caption(
        "Los gráficos usan el último análisis real. La puntuación es una señal "
        "heurística de triage, no una certificación."
    )


def _render_summary(result) -> None:
    components = result.components
    st.subheader("Resumen del análisis")
    st.progress(
        components.score / 100.0,
        text=f"{components.score:.1f}/100 — {score_band_label(components.score)}",
    )
    kpi_grid(_dashboard_kpis(result), per_row=3)
    if "history_notice" in st.session_state:
        st.warning(
            "El análisis se completó, pero el historial no está disponible: "
            f"{st.session_state['history_notice']}"
        )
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


def _render_profiles(result) -> None:
    st.subheader("Calidad por columna")
    frame = profiles_to_dataframe(result)
    st.dataframe(frame, hide_index=True, width="stretch")
    st.caption(
        "Las estadísticas se muestran solo cuando son apropiadas para el tipo "
        "inferido. El perfilado usa el resultado del motor, no datos externos."
    )


def _render_incidents(result) -> None:
    st.subheader("Incidencias detectadas")
    all_findings = list(result.findings)
    if not all_findings:
        st.info("No hay incidencias para los filtros seleccionados.")
        return

    selected_severities = st.multiselect(
        "Filtrar por severidad",
        options=severity_options(),
        default=severity_options(),
        format_func=severity_label,
    )
    selected_categories = st.multiselect(
        "Filtrar por categoría",
        options=category_options(all_findings),
        default=category_options(all_findings),
        format_func=category_label,
    )

    filtered = [
        finding
        for finding in all_findings
        if (not selected_severities or finding.severity.value in selected_severities)
        and (not selected_categories or finding.category in selected_categories)
    ]
    if not filtered:
        st.info("No hay incidencias para los filtros seleccionados.")
        return

    frame = findings_to_dataframe(result)
    frame["severidad"] = frame["severidad"].map(severity_label)
    frame["categoria"] = frame["categoria"].map(category_label)
    selected_severity_labels = {severity_label(value) for value in selected_severities}
    selected_category_labels = {category_label(value) for value in selected_categories}
    frame = frame[
        frame["severidad"].isin(selected_severity_labels)
        & frame["categoria"].isin(selected_category_labels)
    ]
    st.dataframe(frame, hide_index=True, width="stretch")

    with st.expander("Detalle de una incidencia"):
        labels = {finding: finding_label(finding) for finding in filtered}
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


def _render_analyzer() -> None:
    page_header(
        "Analizar datos",
        "Sube un archivo CSV/XLSX, revisa la hoja y ejecuta el análisis local.",
        badge="CSV / XLSX",
        badge_tone="neutral",
    )
    uploaded = st.file_uploader("Selecciona un archivo CSV o XLSX", type=["csv", "xlsx"])
    sheet: str | None = None

    if uploaded is not None:
        size = getattr(uploaded, "size", None)
        size_text = f"{size / (1024 * 1024):.2f} MB" if isinstance(size, (int, float)) else "tamaño desconocido"
        st.info(f"**{uploaded.name}** · {size_text}")
        if uploaded.name.lower().endswith(".xlsx"):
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

    if run_clicked and uploaded is not None:
        st.session_state["demo_active"] = False
        st.session_state.pop("demo_name", None)
        st.session_state.pop("demo_error", None)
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

    result = st.session_state.get("result")
    if result is None:
        st.info(
            "Aún no hay un análisis. Sube un archivo y pulsa «Ejecutar análisis», "
            "o usa «Datos de prueba» en el panel lateral."
        )
        return

    current_key = _source_key(uploaded.name, sheet) if uploaded is not None else None
    if current_key is not None and current_key != st.session_state.get("source_key"):
        st.info(
            "Hay un archivo nuevo sin analizar. El resultado mostrado corresponde "
            "a un análisis anterior; pulsa «Ejecutar análisis» para actualizarlo."
        )

    st.success("Análisis completado.")
    st.caption(
        f"Fuente: {result.file_name}"
        + (f" · Hoja: {result.sheet}" if result.sheet else "")
        + (" · Datos sintéticos" if st.session_state.get("demo_active") else "")
    )
    tabs = st.tabs(["Resumen", "Por columna", "Incidencias", "Reportes"])
    with tabs[0]:
        _render_summary(result)
    with tabs[1]:
        _render_profiles(result)
    with tabs[2]:
        _render_incidents(result)
    with tabs[3]:
        st.subheader("Descargar reportes")
        downloads(result)


PLACEHOLDERS = {
    "Data Profiling": (
        "El perfilado detallado por columna y sus distribuciones estarán en esta sección.",
        "Ya puedes revisar el perfilado actual en «Analizar datos → Por columna».",
    ),
    "Incidencias": (
        "La página completa de incidencias, priorización y acciones recomendadas estará aquí.",
        "Las incidencias y filtros disponibles están en «Analizar datos → Incidencias».",
    ),
    "Historial": (
        "El historial completo con búsqueda, filtros y detalle por ejecución estará aquí.",
        "El historial reciente está disponible en el panel lateral.",
    ),
    "Reportes": (
        "El centro de reportes con plantillas, programación y exportaciones avanzadas estará aquí.",
        "Las exportaciones HTML/Excel actuales están en «Analizar datos → Reportes».",
    ),
    "Configuración": (
        "Ajustes de umbrales, reglas y preferencias de la plataforma estarán aquí.",
        "Esta entrega no incluye configuración persistida; el motor usa sus valores por defecto.",
    ),
}


def _render_placeholder(section: str) -> None:
    detail, next_step = PLACEHOLDERS.get(
        section,
        ("Esta sección está en preparación.", "Vuelve a «Dashboard» o «Analizar datos»."),
    )
    page_header(
        section,
        "Sección en preparación para la fase siguiente.",
        badge="Próximamente",
        badge_tone="warn",
    )
    placeholder(section, detail, next_step)


with st.sidebar:
    st.markdown(
        '<div class="dqt-sidebar-brand">Data Quality Toolkit</div>',
        unsafe_allow_html=True,
    )
    page = st.radio(
        "Navegación",
        [
            "Dashboard",
            "Analizar datos",
            "Data Profiling",
            "Incidencias",
            "Historial",
            "Reportes",
            "Configuración",
        ],
        label_visibility="collapsed",
    )
    st.caption("Local · sin telemetría")

    with st.expander("Datos de prueba", expanded=True):
        st.write("Datasets sintéticos para explorar la app sin subir un archivo.")
        demo_kind = st.selectbox(
            "Dataset",
            options=["dirty", "clean"],
            format_func=lambda kind: DEMO_LABELS.get(kind, kind),
        )
        frame = build_demo_dataset(demo_kind)  # type: ignore[arg-type]

        if st.button("Cargar y analizar datos de prueba", type="primary"):
            _load_demo(demo_kind)

        st.download_button(
            "Descargar CSV",
            demo_csv_bytes(frame),
            file_name=demo_filename(demo_kind, "csv"),
            mime="text/csv",
        )
        st.download_button(
            "Descargar XLSX",
            demo_excel_bytes(frame),
            file_name=demo_filename(demo_kind, "xlsx"),
            mime=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        st.caption("Los datos son sintéticos y no contienen información real.")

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

if page == "Dashboard":
    render_dashboard()
elif page == "Analizar datos":
    _render_analyzer()
else:
    _render_placeholder(page)