"""Local Streamlit dashboard for the Data Quality Toolkit."""

from __future__ import annotations

import html

import altair as alt
import pandas as pd
import streamlit as st

from dqt.application.analyze import analyze_source, analyze_source_with_dataset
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
from dqt.storage.history import HistoryError, HistoryStore, HistoryRecord
from dqt.ui.charts import (
    category_chart,
    components_chart,
    missing_chart,
    severity_chart,
    types_chart,
)
from dqt.ui.components import downloads, kpi_grid, page_header, placeholder
from dqt.ui.theme import inject_css, section_title
from dqt.ui.reports import render_reportes
from dqt.ui.configuration import render_configuration
from dqt.ui.profiling import render_data_profiling
from dqt.ui.contracts import render_contracts
from dqt.ui.transforms import render_transforms
from dqt.ui.incidents import render_incidents
from dqt.ui.history import render_delete_confirmation, render_history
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

inject_css()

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
    st.session_state["source_frame"] = frame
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


def _dashboard_kpis(result) -> list[tuple]:
    components = result.components
    missing_cells = sum(profile.missing_count for profile in result.column_profiles)
    score = components.score
    if score >= 90:
        tone = "good"
    elif score >= 75:
        tone = "warn"
    else:
        tone = "bad"
    return [
        (
            "Quality Score",
            f"{score:.1f}/100",
            score_band_label(score),
            tone,
            "verified",
        ),
        (
            "Registros",
            f"{result.rows:,}",
            f"{result.columns:,} columnas",
            "neutral",
            "table_rows",
        ),
        (
            "Columnas",
            f"{result.columns:,}",
            f"{result.rows:,} registros",
            "neutral",
            "view_column",
        ),
        (
            "Valores faltantes",
            f"{missing_cells:,}",
            f"{components.missing_ratio * 100:.2f}% de las celdas",
            "warn" if missing_cells else "good",
            "data_alert",
        ),
        (
            "Incidencias",
            f"{len(result.findings):,}",
            "Hallazgos del motor de reglas",
            "bad" if result.findings else "good",
            "report_problem",
        ),
    ]


def _history_for(result, limit: int = 100) -> list[HistoryRecord]:
    """Return history records for the current file/sheet, newest first."""

    try:
        store = HistoryStore()
        store.prune_expired_for_policy()
        records = store.recent(limit=limit)
    except HistoryError:
        return []
    return [
        record
        for record in records
        if record.file_name == result.file_name
        and record.sheet == result.sheet
    ]


def _history_frame(records: list[HistoryRecord]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Fecha": record.analyzed_at.replace("T", " ")[:19],
                "Archivo": record.file_name,
                "Hoja": record.sheet or "—",
                "Filas": record.rows,
                "Columnas": record.columns,
                "Score": f"{record.score:.2f}",
                "Incidencias": record.issues_count,
            }
            for record in records
        ],
        columns=[
            "Fecha",
            "Archivo",
            "Hoja",
            "Filas",
            "Columnas",
            "Score",
            "Incidencias",
        ],
    )


def _render_quality_distribution(result) -> None:
    components = result.components
    rows = [
        ("Sin faltantes", max(0.0, 1.0 - components.missing_ratio)),
        ("Sin duplicados", max(0.0, 1.0 - components.duplicate_ratio)),
        ("Validez de tipos", max(0.0, 1.0 - components.invalid_type_ratio)),
        ("Consistencia de formato", max(0.0, 1.0 - components.consistency_ratio)),
    ]
    for label, value in rows:
        st.markdown(
            f'<div class="dqt-toolbar">'
            f'<span class="dqt-toolbar-title">{html.escape(label)}</span>'
            f'<span class="dqt-toolbar-caption">{value:.2%}</span>'
            f"</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="dqt-progress"><div style="width:{value * 100:.4f}%"></div></div>',
            unsafe_allow_html=True,
        )


def _render_history_trend(result) -> None:
    records = _history_for(result, limit=100)
    if len(records) < 2:
        st.info(
            "La tendencia necesita al menos dos análisis del mismo archivo/hoja. "
            "Se registrará en el historial a partir del siguiente análisis."
        )
        return
    records = list(reversed(records[-6:]))
    frame = pd.DataFrame(
        {
            "Fecha": pd.to_datetime([record.analyzed_at for record in records]),
            "Score": [record.score for record in records],
            "Incidencias": [record.issues_count for record in records],
        }
    )
    chart = (
        alt.Chart(frame)
        .mark_line(point=True)
        .encode(
            x=alt.X("Fecha:T", title="Fecha"),
            y=alt.Y("Score:Q", title="Quality Score"),
            tooltip=[
                alt.Tooltip("Fecha:T", title="Fecha"),
                alt.Tooltip("Score:Q", title="Score"),
                alt.Tooltip("Incidencias:Q", title="Incidencias"),
            ],
        )
        .properties(height=280)
    )
    st.altair_chart(chart, width="stretch")


def _render_recent_analyses(result) -> None:
    records = _history_for(result, limit=20)
    if not records:
        st.info("Todavía no hay análisis anteriores de este archivo/hoja.")
        return
    st.dataframe(_history_frame(list(reversed(records))), hide_index=True, width="stretch")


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
        context=(
            f"{result.rows:,} × {result.columns:,} · "
            f"{result.sheet or 'CSV'} · "
            f"{result.generated_at:%d %b %Y, %H:%M}"
        ),
    )
    demo = bool(st.session_state.get("demo_active"))
    st.markdown(
        f"""
        <div class="dqt-banner">
          <p class="dqt-banner-title">Panorama general del último análisis</p>
          <p>
            Dataset: <strong>{html.escape(result.file_name)}</strong>
            · Hoja: {html.escape(result.sheet or "—")}
            · Fuente: {html.escape(result.source_type.upper())}
            · Generado: {result.generated_at:%Y-%m-%d %H:%M:%S}
            {"· Datos sintéticos" if demo else ""}
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    kpi_grid(_dashboard_kpis(result), per_row=5)
    st.caption(
        f"Fuente: {result.source_type.upper()}"
        + (f" · Hoja: {result.sheet}" if result.sheet else "")
        + (" · Datos sintéticos" if demo else "")
    )

    section_title(
        "Distribución de calidad",
        "Proporción sin penalización por dimensión, derivada del motor.",
    )
    _render_quality_distribution(result)

    left, right = st.columns(2)
    with left:
        st.subheader("Incidencias por severidad")
        chart = severity_chart(result)
        if chart is None:
            st.info("No hay incidencias para mostrar por severidad.")
        else:
            st.altair_chart(chart, width="stretch")
    with right:
        st.subheader("Incidencias por categoría")
        chart = category_chart(result)
        if chart is None:
            st.info("No hay incidencias para mostrar por categoría.")
        else:
            st.altair_chart(chart, width="stretch")

    left, right = st.columns(2)
    with left:
        st.subheader("Valores faltantes por columna")
        chart = missing_chart(result)
        if chart is None:
            st.info("No hay valores faltantes en este análisis.")
        else:
            st.altair_chart(chart, width="stretch")
    with right:
        st.subheader("Distribución de tipos de datos")
        chart = types_chart(result)
        if chart is None:
            st.info("No hay columnas para clasificar por tipo.")
        else:
            st.altair_chart(chart, width="stretch")

    section_title("Componentes del Quality Score", "Penalizaciones y proporciones del modelo.")
    st.altair_chart(components_chart(result), width="stretch")
    with st.expander("Tabla de componentes"):
        st.dataframe(components_to_dataframe(result), hide_index=True, width="stretch")
    st.caption(
        "Los gráficos usan el último análisis real. La puntuación es una señal "
        "heurística de triage, no una certificación."
    )

    section_title(
        "Tendencia del Score de calidad",
        "Últimos análisis del mismo archivo/hoja; no se mezclan datasets distintos.",
    )
    _render_history_trend(result)

    section_title(
        "Análisis recientes",
        "Historial local del mismo archivo/hoja.",
    )
    _render_recent_analyses(result)


def _render_summary(result) -> None:
    components = result.components
    st.subheader("Resumen del análisis")
    kpi_grid(_dashboard_kpis(result), per_row=5)
    if "history_notice" in st.session_state:
        st.warning(
            "El análisis se completó, pero el historial no está disponible: "
            f"{st.session_state['history_notice']}"
        )

    st.subheader("Vista previa del dataset")
    profiles = profiles_to_dataframe(result)
    if profiles.empty:
        st.info("El análisis no incluye perfiles de columna.")
    else:
        preview_columns = [
            "columna",
            "tipo_inferido",
            "filas",
            "vacios",
            "porcentaje_vacios",
            "unicos",
        ]
        st.dataframe(
            profiles[preview_columns]
            .rename(
                columns={
                    "columna": "Columna",
                    "tipo_inferido": "Tipo",
                    "filas": "Filas",
                    "vacios": "Nulos",
                    "porcentaje_vacios": "% Nulos",
                    "unicos": "Únicos",
                }
            ),
            hide_index=True,
            width="stretch",
        )
    st.caption(
        "La vista previa usa metadatos de columnas; no muestra valores de celdas. "
        "Las estadísticas se muestran solo cuando son apropiadas para el tipo."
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
        context="Procesamiento local · sin enviar datos a servidores",
    )

    st.markdown(
        """
        <div class="dqt-card">
          <div class="dqt-toolbar">
            <span class="dqt-toolbar-title">1. Selecciona un archivo local</span>
            <span class="dqt-toolbar-caption">CSV · XLSX · Máx. 50 MB</span>
          </div>
          <p class="dqt-card-subtitle">
            Arrastra y suelta tu archivo aquí o usa el selector. Los datos se
            procesan en memoria con Pandas y OpenPyXL.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    left, right = st.columns([3, 2])
    with left:
        uploaded = st.file_uploader(
            "Selecciona un archivo CSV o XLSX",
            type=["csv", "xlsx"],
        )
    with right:
        st.markdown('<div class="dqt-card">', unsafe_allow_html=True)
        st.markdown('<span class="dqt-toolbar-title">2. Archivo y hoja</span>', unsafe_allow_html=True)
        if uploaded is None:
            st.markdown(
                '<p class="dqt-card-subtitle">No hay un archivo cargado. '
                "Sube un CSV/XLSX para ver sus metadatos y ejecutar el análisis.</p>",
                unsafe_allow_html=True,
            )
        else:
            size = getattr(uploaded, "size", None)
            size_text = (
                f"{size / (1024 * 1024):.2f} MB"
                if isinstance(size, (int, float))
                else "tamaño desconocido"
            )
            kind = "Libro Excel" if uploaded.name.lower().endswith(".xlsx") else "CSV"
            st.markdown(
                f'<p class="dqt-toolbar-title">{html.escape(uploaded.name)}</p>'
                f'<p class="dqt-card-subtitle">{size_text} · {kind}</p>',
                unsafe_allow_html=True,
            )
            sheet: str | None = None
            if uploaded.name.lower().endswith(".xlsx"):
                try:
                    sheets = excel_sheet_names(
                        uploaded.getvalue(), file_name=uploaded.name
                    )
                except DataQualityError as exc:
                    st.error(str(exc))
                except Exception:
                    st.error("No se pudo leer las hojas del archivo Excel.")
                else:
                    sheet = st.selectbox("Hoja", sheets, index=0)
            else:
                st.caption("CSV: una única tabla.")
            st.caption("Fila de encabezados: 1 (automática).")
        run_clicked = st.button(
            "Ejecutar análisis",
            type="primary",
            disabled=uploaded is None,
        )
        st.markdown("</div>", unsafe_allow_html=True)

    if run_clicked and uploaded is not None:
        st.session_state["demo_active"] = False
        st.session_state.pop("demo_name", None)
        st.session_state.pop("demo_error", None)
        source_type = "xlsx" if uploaded.name.lower().endswith(".xlsx") else "csv"
        source_key = _source_key(uploaded.name, sheet)
        st.session_state["source_key"] = source_key
        with st.spinner("Analizando..."):
            try:
                result, dataset = analyze_source_with_dataset(
                    uploaded.getvalue(),
                    file_name=uploaded.name,
                    source_type=source_type,
                    sheet_name=sheet,
                )
                st.session_state["result"] = result
                st.session_state["source_frame"] = dataset.frame
                try:
                    HistoryStore().record(result)
                    st.session_state.pop("history_notice", None)
                except HistoryError as history_exc:
                    st.session_state["history_notice"] = str(history_exc)
            except DataQualityError as exc:
                st.session_state.pop("result", None)
                st.session_state.pop("source_frame", None)
                st.error(str(exc))
                st.stop()
            except Exception:
                st.session_state.pop("result", None)
                st.session_state.pop("source_frame", None)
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
    st.progress(
        result.components.score / 100.0,
        text=f"{result.components.score:.1f}/100 — "
        f"{score_band_label(result.components.score)}",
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
            "Contratos",
            "Transformaciones",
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

    with st.expander("Historial reciente", expanded=True):
        try:
            store = HistoryStore()
            prune = store.prune_expired_for_policy()
            records = store.recent(10)
            if prune.deleted:
                st.caption(
                    f"Limpieza de retención: eliminados {prune.deleted} registros "
                    f"con antigüedad mayor a {prune.policy_label}."
                )
            if prune.skipped_invalid:
                st.warning(
                    f"{prune.skipped_invalid} registros tienen una fecha ausente, "
                    "inválida o sin zona horaria y se conservaron para no borrar "
                    "datos por error."
                )
            if not records:
                st.write("Sin registros.")
            else:
                render_delete_confirmation(
                    store,
                    records,
                    prefix="sidebar_delete",
                    button_label="Eliminar registro seleccionado",
                )
        except HistoryError as exc:
            st.warning(f"Historial no disponible: {exc}")

if page == "Dashboard":
    render_dashboard()
elif page == "Analizar datos":
    _render_analyzer()
elif page == "Data Profiling":
    render_data_profiling(st.session_state.get("result"))
elif page == "Contratos":
    render_contracts(
        st.session_state.get("result"),
        st.session_state.get("source_frame"),
    )
elif page == "Transformaciones":
    render_transforms(
        st.session_state.get("result"),
        st.session_state.get("source_frame"),
    )
elif page == "Incidencias":
    render_incidents(st.session_state.get("result"))
elif page == "Historial":
    render_history()
elif page == "Reportes":
    render_reportes(st.session_state.get("result"))
elif page == "Configuración":
    render_configuration()
else:
    _render_placeholder(page)