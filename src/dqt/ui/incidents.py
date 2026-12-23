"""Streamlit page for exploring and prioritizing quality incidents."""

from __future__ import annotations

from collections import Counter

import altair as alt
import pandas as pd
import streamlit as st

from ..incidents.logic import (
    NO_COLUMN_LABEL,
    SEVERITY_ORDER,
    Incident,
    IncidentState,
    build_incidents,
    filter_incidents,
    incident_stats,
    sort_incidents,
    states_for,
    toggle_incident_state,
)
from ..models import QualityResult
from .components import kpi_grid, page_header
from .labels import category_label, severity_label, severity_options
from .theme import section_title, severity_bar

STATE_LABELS = {
    IncidentState.PENDING.value: "Pendiente",
    IncidentState.REVIEWED.value: "Revisada",
}


def _bar(
    data: pd.DataFrame,
    *,
    color: object,
    tooltip: list[alt.Tooltip],
    height: int = 300,
) -> alt.Chart:
    chart = alt.Chart(data).mark_bar(cursor="pointer")
    return chart.encode(
        x=alt.X("incidencias:Q", title="Incidencias"),
        y=alt.Y("etiqueta:N", sort="-x", title=None),
        color=color,
        tooltip=tooltip,
    ).properties(height=height)


def _severity_data(incidents: list[Incident]) -> pd.DataFrame:
    counts = Counter(
        incident.finding.severity.value
        for incident in incidents
    )
    rows = [
        {
            "severidad": severity,
            "etiqueta": severity_label(severity),
            "incidencias": counts.get(severity, 0),
        }
        for severity in SEVERITY_ORDER
        if counts.get(severity, 0) > 0
    ]
    return pd.DataFrame(rows, columns=["severidad", "etiqueta", "incidencias"])


def _category_data(incidents: list[Incident]) -> pd.DataFrame:
    counts = Counter(incident.finding.category for incident in incidents)
    affected = Counter()
    for incident in incidents:
        affected[incident.finding.category] += incident.finding.affected_count
    rows = [
        {
            "categoria": category,
            "etiqueta": category_label(category),
            "incidencias": count,
            "afectados_suma": affected.get(category, 0),
        }
        for category, count in sorted(
            counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]
    return pd.DataFrame(
        rows,
        columns=["categoria", "etiqueta", "incidencias", "afectados_suma"],
    )


def _column_data(incidents: list[Incident]) -> pd.DataFrame:
    counts = Counter(
        incident.finding.column or NO_COLUMN_LABEL for incident in incidents
    )
    affected = Counter()
    for incident in incidents:
        affected[incident.finding.column or NO_COLUMN_LABEL] += incident.finding.affected_count
    rows = [
        {
            "columna": column,
            "etiqueta": column,
            "incidencias": count,
            "afectados_suma": affected.get(column, 0),
        }
        for column, count in sorted(
            counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]
    return pd.DataFrame(
        rows,
        columns=["columna", "etiqueta", "incidencias", "afectados_suma"],
    )


def _severity_chart(incidents: list[Incident]) -> alt.Chart | None:
    data = _severity_data(incidents)
    if data.empty:
        return None
    domain = [row["severidad"] for row in data.to_dict("records")]
    return _bar(
        data,
        color=alt.Color(
            "severidad:N",
            scale=alt.Scale(domain=domain, range=["#b44a3f", "#b7791f", "#2f6fbe", "#5b6770"]),
            legend=None,
        ),
        tooltip=[
            alt.Tooltip("etiqueta:N", title="Severidad"),
            alt.Tooltip("incidencias:Q", title="Incidencias"),
        ],
    )


def _category_chart(incidents: list[Incident]) -> alt.Chart | None:
    data = _category_data(incidents)
    if data.empty:
        return None
    return _bar(
        data,
        color=alt.value("#2f6fbe"),
        tooltip=[
            alt.Tooltip("etiqueta:N", title="Categoría"),
            alt.Tooltip("incidencias:Q", title="Incidencias"),
            alt.Tooltip("afectados_suma:Q", title="Afectados (suma de hallazgos)"),
        ],
    )


def _column_chart(incidents: list[Incident]) -> alt.Chart | None:
    data = _column_data(incidents)
    if data.empty:
        return None
    return _bar(
        data,
        color=alt.value("#2b7a9b"),
        tooltip=[
            alt.Tooltip("etiqueta:N", title="Columna"),
            alt.Tooltip("incidencias:Q", title="Incidencias"),
            alt.Tooltip("afectados_suma:Q", title="Afectados (suma de hallazgos)"),
        ],
    )


def _ensure_states(result: QualityResult) -> dict[str, str]:
    """Keep states for the current analysis and reset them for a new one."""

    result_key = (
        f"{result.file_name}|{result.sheet or ''}|{result.generated_at.isoformat()}"
    )
    if st.session_state.get("incident_result_key") != result_key:
        st.session_state["incident_states"] = {}
        st.session_state["incident_result_key"] = result_key
    return st.session_state.setdefault("incident_states", {})


def _incidents_frame(
    incidents: list[Incident],
    states: dict[str, IncidentState],
) -> pd.DataFrame:
    rows = [
        {
            "ID": incident.id,
            "Severidad": severity_label(incident.finding.severity),
            "Categoría": category_label(incident.finding.category),
            "Regla": incident.finding.rule_name,
            "Columna": incident.finding.column or NO_COLUMN_LABEL,
            "Registros afectados": incident.finding.affected_count,
            "Estado": STATE_LABELS.get(
                states.get(incident.id, IncidentState.PENDING).value, "Pendiente"
            ),
        }
        for incident in incidents
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "ID",
            "Severidad",
            "Categoría",
            "Regla",
            "Columna",
            "Registros afectados",
            "Estado",
        ],
    )


def _render_detail(
    incident: Incident,
    states: dict[str, IncidentState],
) -> None:
    finding = incident.finding
    state = states.get(incident.id, IncidentState.PENDING)

    columns = st.columns(4)
    columns[0].metric("ID", incident.id)
    columns[1].metric("Severidad", severity_label(finding.severity))
    columns[2].metric("Categoría", category_label(finding.category))
    columns[3].metric("Registros afectados", finding.affected_count)

    st.markdown(f"**Regla:** {finding.rule_name}")
    st.markdown(f"**Columna:** {finding.column or 'Dataset completo'}")
    st.markdown(f"**Estado:** {STATE_LABELS.get(state.value, 'Pendiente')}")

    st.markdown("### Qué se detectó")
    st.write(finding.description)
    st.markdown("### Por qué puede afectar la calidad")
    st.write(finding.explanation)
    st.markdown("### Recomendación")
    st.write(finding.recommendation)

    with st.expander("Información técnica"):
        st.write(f"**Código:** {finding.code}")
        st.write(f"**Regla:** {finding.rule_name}")
        st.write(f"**Filas conservadas en el resultado:** {len(finding.row_indices)}")
        if finding.rows_truncated:
            st.warning(
                "La lista de índices está truncada por el motor; se muestran "
                "los primeros registros disponibles."
            )
        if finding.key_columns:
            st.write(f"**Columnas clave:** {', '.join(finding.key_columns)}")
        st.caption(
            "El código de la incidencia es también el identificador de la regla; "
            "no se inventaron identificadores adicionales."
        )

    with st.expander("Registros afectados"):
        if finding.row_indices:
            st.caption(
                "El resultado incluye posiciones 0-based de fila. No se muestran "
                "valores de celda ni se exportan datos originales."
            )
            frame = pd.DataFrame(
                {"Índice de fila (0-based)": list(finding.row_indices)}
            )
            st.dataframe(frame, hide_index=True, width="stretch")
            suffix = (
                f" Se muestran {len(finding.row_indices)} de "
                f"{finding.affected_count} registros."
            )
            st.caption(suffix)
        else:
            st.info(
                "Esta incidencia no incluye índices de fila en el resultado. "
                "No se inventan filas ni valores."
            )


def render_incidents(result: QualityResult | None) -> None:
    """Render the Incidencias section from an existing analysis result."""

    page_header(
        "Incidencias",
        "Consulta, exploración, priorización y estado de revisión de los problemas detectados.",
        badge="Sesión" if result is not None else "Sin análisis",
        badge_tone="neutral" if result is not None else "warn",
        context=(
            f"{len(result.findings):,} hallazgos · "
            f"{result.file_name}"
            if result is not None
            else None
        ),
    )

    if result is None:
        st.info(
            "Primero ejecuta un análisis en «Analizar datos» o carga un dataset "
            "de prueba para ver las incidencias."
        )
        return

    states = _ensure_states(result)
    incidents = build_incidents(result)
    if not incidents:
        st.success("Este análisis no generó incidencias.")
        return

    with st.expander("Filtros y búsqueda", expanded=True):
        columns = st.columns(4)
        selected_severities = columns[0].multiselect(
            "Severidad",
            options=severity_options(),
            default=severity_options(),
            format_func=severity_label,
        )
        selected_categories = columns[1].multiselect(
            "Categoría",
            options=sorted(
                {incident.finding.category for incident in incidents}
            ),
            default=sorted(
                {incident.finding.category for incident in incidents}
            ),
            format_func=category_label,
        )
        column_options = sorted(
            {incident.finding.column or NO_COLUMN_LABEL for incident in incidents}
        )
        selected_columns = columns[2].multiselect(
            "Columna",
            options=column_options,
            default=column_options,
        )
        selected_states = columns[3].multiselect(
            "Estado",
            options=[IncidentState.PENDING.value, IncidentState.REVIEWED.value],
            default=[IncidentState.PENDING.value, IncidentState.REVIEWED.value],
            format_func=lambda value: STATE_LABELS.get(value, value),
        )
        query = st.text_input(
            "Buscar por ID, código, regla, columna o texto",
            placeholder="Ejemplo: promo_date, MISSING_VALUES",
        )
        sort_column = st.selectbox(
            "Ordenar por",
            ["Severidad", "Registros afectados", "Columna", "ID"],
        )
        ascending = st.radio(
            "Dirección",
            ["Ascendente", "Descendente"],
            horizontal=True,
        )
        st.caption(
            "Los filtros actualizan KPIs, gráficos y tabla. No vuelven a ejecutar "
            "el análisis ni modifican los datos originales."
        )

    filtered = filter_incidents(
        incidents,
        severities=selected_severities,
        categories=selected_categories,
        columns=selected_columns,
        states=selected_states,
        state_map=states,
        query=query,
    )
    sort_key = {
        "Severidad": "severity",
        "Registros afectados": "affected",
        "Columna": "column",
        "ID": "id",
    }[sort_column]
    sorted_incidents = sort_incidents(
        filtered,
        sort_key=sort_key,
        ascending=ascending == "Ascendente",
    )
    states_map = states_for(incidents, states)

    if not sorted_incidents:
        st.warning("No hay incidencias que coincidan con los filtros actuales.")
        st.caption("Limpia los filtros o cambia la búsqueda para volver al listado.")
        return

    stats = incident_stats(sorted_incidents)
    section_title(
        "Resumen de la vista actual",
        "KPIs calculados sobre el conjunto filtrado; sin recalcular el análisis.",
    )
    affected_note = (
        f"{stats['findings_with_row_indices']} de {len(sorted_incidents)} incidencias "
        "con índices; sin duplicar filas."
        if stats["findings_with_row_indices"]
        else "El resultado no conserva índices de fila para esta vista."
    )
    kpi_grid(
        [
            (
                "Total de incidencias",
                str(stats["total"]),
                f"{len(incidents)} en el análisis completo",
                "neutral",
                "error_outline",
            ),
            (
                "Alta / crítica",
                str(stats["high"]),
                "Severidad alta del motor",
                "bad",
                "warning",
            ),
            (
                "Media",
                str(stats["medium"]),
                "Severidad media",
                "warn",
                "report_problem",
            ),
            (
                "Baja",
                str(stats["low"]),
                "Severidad baja",
                "neutral",
                "info",
            ),
            (
                "Registros afectados únicos",
                str(stats["unique_affected_rows"]) if stats["unique_affected_rows"] else "—",
                affected_note,
                "neutral",
                "table_rows",
            ),
        ],
        per_row=5,
    )
    st.caption(
        f"Información: {stats['info']} · "
        f"{len(sorted_incidents)} de {len(incidents)} incidencias coinciden "
        "con los filtros."
    )

    section_title(
        "Distribución por severidad",
        "Proporción de hallazgos en la vista filtrada.",
    )
    severity_bar(
        {
            "high": stats["high"],
            "medium": stats["medium"],
            "low": stats["low"],
            "info": stats["info"],
        },
        total=stats["total"],
    )

    left, right = st.columns(2)
    with left:
        st.subheader("Incidencias por categoría")
        category_chart = _category_chart(sorted_incidents)
        if category_chart is None:
            st.info("No hay datos para esta vista.")
        else:
            st.altair_chart(category_chart, width="stretch")
    with right:
        st.subheader("Incidencias por columna")
        column_chart = _column_chart(sorted_incidents)
        if column_chart is None:
            st.info("No hay datos para esta vista.")
        else:
            st.altair_chart(column_chart, width="stretch")

    category_data = _category_data(sorted_incidents)
    if not category_data.empty:
        st.caption(
            "La suma de «afectados» puede duplicar filas entre incidencias; "
            "el KPI usa índices de fila únicos."
        )
        st.dataframe(
            category_data.rename(
                columns={
                    "etiqueta": "Categoría",
                    "incidencias": "Incidencias",
                    "afectados_suma": "Registros afectados (suma)",
                }
            ),
            hide_index=True,
            width="stretch",
        )

    labels = {
        incident: (
            f"{incident.id} · {severity_label(incident.finding.severity)} · "
            f"{incident.finding.column or 'Dataset completo'}"
        )
        for incident in sorted_incidents
    }
    selected = st.selectbox(
        "Selecciona una incidencia",
        options=list(labels),
        format_func=lambda incident: labels[incident],
    )

    left, right = st.columns([2.5, 1.4])
    with left:
        st.markdown('<span class="dqt-toolbar-title">Tabla de incidencias</span>', unsafe_allow_html=True)
        st.caption(
            f"{len(sorted_incidents)} de {len(incidents)} incidencias coinciden "
            "con los filtros."
        )
        st.dataframe(
            _incidents_frame(sorted_incidents, states_map),
            hide_index=True,
            width="stretch",
        )
    with right:
        _render_detail(selected, states_map)
        st.markdown("<div class='dqt-warning-box'>"
                    "<strong>Revisada ≠ corregida.</strong> Marcar una incidencia "
                    "como revisada registra validación analítica; no corrige ni "
                    "modifica el archivo original. Corregidas en origen: 0. "
                    "</div>",
                    unsafe_allow_html=True)
        toggle_clicked = st.button(
            "Marcar como revisada"
            if states_map[selected.id] == IncidentState.PENDING
            else "Volver a pendiente",
            key=f"toggle-{selected.id}",
        )
    if toggle_clicked:
        st.session_state["incident_states"] = toggle_incident_state(
            states, selected.id
        )
        st.rerun()