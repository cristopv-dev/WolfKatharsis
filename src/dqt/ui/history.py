"""Streamlit page for historical analysis, comparisons and evolution."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from ..history.comparison import (
    compare_analyses,
    dataset_label,
    evolution_series,
)
from ..storage.history import HistoryError, HistoryStore, HistoryRecord
from .components import kpi_grid, page_header
from .labels import category_label, severity_label
from .theme import section_title


def _record_frame(records: list[HistoryRecord]) -> pd.DataFrame:
    rows = [
        {
            "ID": record.id,
            "Fecha": record.analyzed_at.replace("T", " ")[:19],
            "Archivo": record.file_name,
            "Hoja": record.sheet or "—",
            "Filas": record.rows,
            "Columnas": record.columns,
            "Score": f"{record.score:.2f}",
            "Incidencias": record.issues_count,
            "Versión": (
                "sin hash"
                if not record.content_hash
                else record.content_hash[:12]
            ),
            "Motor": record.engine_version or "—",
        }
        for record in records
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "ID",
            "Fecha",
            "Archivo",
            "Hoja",
            "Filas",
            "Columnas",
            "Score",
            "Incidencias",
            "Versión",
            "Motor",
        ],
    )


def _finding_frame(findings: tuple) -> pd.DataFrame:
    rows = [
        {
            "Código": finding.code,
            "Regla": finding.rule_name,
            "Categoría": category_label(finding.category),
            "Columna": finding.column or "Dataset completo",
            "Severidad": severity_label(finding.severity),
            "Afectados": finding.affected_count,
            "Columnas clave": " + ".join(finding.key_columns) or "—",
            "Fingerprint": finding.fingerprint[:12],
        }
        for finding in findings
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "Código",
            "Regla",
            "Categoría",
            "Columna",
            "Severidad",
            "Afectados",
            "Columnas clave",
            "Fingerprint",
        ],
    )


def _component_frame(result) -> pd.DataFrame:
    rows = [
        {
            "Dimensión": change.label,
            "Análisis A": (
                "—" if change.left is None else f"{change.left:.4f}"
            ),
            "Análisis B": (
                "—" if change.right is None else f"{change.right:.4f}"
            ),
            "Cambio B − A": (
                "—" if change.delta is None else f"{change.delta:+.4f}"
            ),
            "Estado": change.direction,
        }
        for change in result.components
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "Dimensión",
            "Análisis A",
            "Análisis B",
            "Cambio B − A",
            "Estado",
        ],
    )


def _render_comparison(store: HistoryStore, records: list[HistoryRecord]) -> None:
    if len(records) < 2:
        st.info("Se necesitan al menos dos análisis para comparar.")
        return

    options = {
        record.id: (
            f"#{record.id} · {record.file_name} · "
            f"{record.analyzed_at[:19]} · {record.score:.2f}"
        )
        for record in records
    }
    ids = list(options)
    left_id = st.selectbox(
        "Análisis A",
        options=ids,
        index=0,
        format_func=lambda analysis_id: options[analysis_id],
    )
    right_id = st.selectbox(
        "Análisis B",
        options=ids,
        index=min(1, len(ids) - 1),
        format_func=lambda analysis_id: options[analysis_id],
    )
    left = store.get(left_id)
    right = store.get(right_id)
    if left is None or right is None:
        st.error("No se pudo cargar uno de los análisis seleccionados.")
        return

    result = compare_analyses(left, right)
    if not result.scope.allowed:
        st.error(result.scope.reason)
        st.caption(
            "La comparación solo es válida dentro del mismo dataset/versión "
            "o versiones modificadas del mismo archivo/hoja."
        )
        return

    st.success(result.scope.reason)
    st.caption(
        f"A: {left.record.file_name} · {left.record.analyzed_at[:19]} · "
        f"{left.record.rows:,} filas · {left.record.columns:,} columnas"
    )
    st.caption(
        f"B: {right.record.file_name} · {right.record.analyzed_at[:19]} · "
        f"{right.record.rows:,} filas · {right.record.columns:,} columnas"
    )
    kpi_grid(
        [
            ("Quality Score A", f"{result.score_left:.2f}", "Análisis base", "neutral", "compare_arrows"),
            ("Quality Score B", f"{result.score_right:.2f}", "Análisis actual", "neutral", "compare_arrows"),
            ("Cambio B − A", f"{result.score_delta:+.2f}", "Positivo: mejoría", "good" if result.score_delta >= 0 else "bad", "trending_up"),
            ("Nuevas en B", str(result.counts["new"]), "No estaban en A", "bad", "new_releases"),
            ("Resueltas en B", str(result.counts["resolved"]), "Estaban en A y no en B", "neutral", "check_circle"),
            ("Persistentes", str(result.counts["persistent"]), "Presentes en ambos", "neutral", "sync"),
        ],
        per_row=3,
    )
    section_title(
        "Dimensiones de calidad",
        "Cambios por componente; «sin datos» significa que un análisis no guardaba ese componente.",
    )
    st.caption(
        "Las proporciones son peor cuando son mayores; el Quality Score es "
        "mejor cuando es mayor. «sin datos» significa que un análisis no "
        "guardaba ese componente."
    )
    st.dataframe(
        _component_frame(result),
        hide_index=True,
        width="stretch",
    )

    st.subheader("Incidencias")
    kpi_grid(
        [
            ("Nuevas en B", str(result.counts["new"]), "No estaban en A", "bad"),
            ("Resueltas en B", str(result.counts["resolved"]), "Estaban en A y no en B", "neutral"),
            ("Persistentes", str(result.counts["persistent"]), "Presentes en ambos", "neutral"),
            (
                "Persistentes con cambio",
                str(result.counts["changed_persistent"]),
                "Severidad o cantidad afectada",
                "warn",
            ),
        ],
        per_row=4,
    )

    for title, findings, empty in (
        ("Incidencias nuevas en B", result.new, "No hay incidencias nuevas."),
        ("Incidencias resueltas", result.resolved, "No hay incidencias resueltas."),
        ("Incidencias persistentes", result.persistent, "No hay incidencias persistentes."),
    ):
        st.subheader(title)
        if findings:
            st.dataframe(_finding_frame(findings), hide_index=True, width="stretch")
        else:
            st.info(empty)

    if result.changed_persistent:
        st.subheader("Persistentes con cambios de severidad o cantidad")
        st.dataframe(
            _finding_frame(result.changed_persistent),
            hide_index=True,
            width="stretch",
        )


def _render_evolution(records: list[HistoryRecord]) -> None:
    series = evolution_series(records)
    if not series:
        st.info(
            "No hay datasets con al menos dos análisis. Ejecuta el mismo "
            "archivo o una versión modificada para ver la evolución."
        )
        return

    options = {
        item.family: (
            f"{dataset_label(item.records[0])} · "
            f"{len(item.records)} análisis"
        )
        for item in series
    }
    selected_family = st.selectbox(
        "Conjunto de datos",
        options=[item.family for item in series],
        format_func=lambda family: options[family],
    )
    item = next(candidate for candidate in series if candidate.family == selected_family)
    frame = pd.DataFrame(
        {
            "Fecha": pd.to_datetime(
                [record.analyzed_at for record in item.records]
            ),
            "Score": [record.score for record in item.records],
            "Incidencias": [record.issues_count for record in item.records],
            "Versión": [
                "sin hash"
                if not record.content_hash
                else record.content_hash[:12]
                for record in item.records
            ],
        }
    )

    st.subheader("Evolución del Quality Score")
    score_chart = (
        alt.Chart(frame)
        .mark_line(point=True)
        .encode(
            x=alt.X("Fecha:T", title="Fecha"),
            y=alt.Y("Score:Q", title="Quality Score"),
            tooltip=[
                alt.Tooltip("Fecha:T", title="Fecha"),
                alt.Tooltip("Score:Q", title="Score"),
                alt.Tooltip("Versión:N", title="Versión"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(score_chart, width="stretch")

    st.subheader("Incidencias por análisis")
    issues_chart = (
        alt.Chart(frame)
        .mark_line(point=True)
        .encode(
            x=alt.X("Fecha:T", title="Fecha"),
            y=alt.Y("Incidencias:Q", title="Incidencias"),
            tooltip=[
                alt.Tooltip("Fecha:T", title="Fecha"),
                alt.Tooltip("Incidencias:Q", title="Incidencias"),
                alt.Tooltip("Versión:N", title="Versión"),
            ],
        )
        .properties(height=260)
    )
    st.altair_chart(issues_chart, width="stretch")

    st.caption(
        "La evolución se agrupa por archivo/hoja. Versiones con distinto hash "
        "se muestran como puntos separados; no se mezclan datasets distintos."
    )
    st.dataframe(frame, hide_index=True, width="stretch")


def render_delete_confirmation(
    store: HistoryStore,
    records: list[HistoryRecord],
    *,
    prefix: str,
    button_label: str,
) -> None:
    """Render a delete control bound to the currently selected record.

    The confirmation key includes the selected ID so changing the selection
    always starts from an unchecked state. After a successful deletion both
    the selected ID and every confirmation key for this control are cleared.
    """

    if not records:
        st.info("No hay registros históricos que eliminar.")
        return

    options = {
        record.id: (
            f"#{record.id} · {record.file_name} · "
            f"{record.analyzed_at[:19]} · {record.score:.2f}"
        )
        for record in records
    }
    selected_key = f"{prefix}_selected"
    selected_id = st.selectbox(
        "Registro a eliminar",
        options=list(options),
        format_func=lambda analysis_id: options[analysis_id],
        key=selected_key,
    )
    st.warning(
        "Eliminar un registro también borra sus incidencias agregadas. "
        "Esta acción no se puede deshacer."
    )
    confirm_key = f"{prefix}_confirm_{selected_id}"
    confirm = st.checkbox(
        "Confirmo que deseo eliminar este registro histórico",
        key=confirm_key,
    )
    if st.button(button_label, disabled=not confirm, key=f"{prefix}_delete_button"):
        if store.delete(selected_id):
            st.session_state.pop(selected_key, None)
            for key in list(st.session_state):
                if key.startswith(f"{prefix}_confirm_"):
                    st.session_state.pop(key, None)
            st.success("Registro eliminado.")
            st.rerun()
        else:
            st.error("No se pudo eliminar el registro.")


def _render_delete(store: HistoryStore, records: list[HistoryRecord]) -> None:
    render_delete_confirmation(
        store,
        records,
        prefix="history_delete",
        button_label="Eliminar registro",
    )


def render_history() -> None:
    """Render the historical analysis section."""

    page_header(
        "Historial",
        "Consulta análisis anteriores, compara versiones y observa la evolución "
        "de la calidad sin conservar datos originales.",
        badge="Local · SQLite",
        badge_tone="neutral",
    )

    try:
        store = HistoryStore()
        prune = store.prune_expired_for_policy()
        records = store.recent(limit=1000)
        total = store.count()
    except HistoryError as exc:
        st.error(f"No se pudo abrir el historial: {exc}")
        return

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
        st.info(
            "Aún no hay análisis históricos. Ejecuta un análisis en "
            "«Analizar datos» para comenzar."
        )
        return

    scores = [record.score for record in records]
    datasets = {(record.file_name, record.sheet) for record in records}
    kpi_grid(
        [
            ("Análisis guardados", str(total), f"Mostrando últimos {len(records)}", "neutral", "history"),
            ("Score promedio", f"{sum(scores) / len(scores):.2f}", "De la vista mostrada", "neutral", "speed"),
            ("Datasets/hojas", str(len(datasets)), "Archivo + hoja", "neutral", "table_view"),
            ("Último análisis", records[0].file_name, records[0].analyzed_at[:19], "good", "update"),
            (
                "Archivos distintos",
                str(len({record.file_name for record in records})),
                "Base para comparar versiones",
                "info",
                "folder",
            ),
        ],
        per_row=5,
    )
    if total > len(records):
        st.caption(
            f"Se muestran los {len(records)} análisis más recientes de "
            f"{total} guardados."
        )

    history_tab, comparison_tab, evolution_tab, delete_tab = st.tabs(
        ["Historial", "Comparar análisis", "Evolución", "Eliminar registro"]
    )

    with history_tab:
        st.subheader("Todos los análisis recientes")
        st.dataframe(
            _record_frame(records),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "La tabla guarda metadatos y agregados; no contiene archivos "
            "originales, valores de celdas ni muestras."
        )

    with comparison_tab:
        _render_comparison(store, records)

    with evolution_tab:
        _render_evolution(records)

    with delete_tab:
        _render_delete(store, records)