"""Reusable Streamlit presentation components for the dashboard."""

from __future__ import annotations

import html
from datetime import datetime

import streamlit as st

from ..models import QualityResult
from ..reporting.excel_exporter import build_excel_bytes
from ..reporting.html_exporter import build_html


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def page_header(
    title: str,
    subtitle: str,
    *,
    badge: str | None = None,
    badge_tone: str = "neutral",
) -> None:
    """Render the top application bar."""

    badge_html = ""
    if badge:
        badge_html = (
            f'<span class="dqt-badge dqt-badge-{_e(badge_tone)}">{_e(badge)}</span>'
        )
    st.markdown(
        f"""
        <div class="dqt-header">
          <div class="dqt-header-text">
            <h2>{_e(title)}</h2>
            <p>{_e(subtitle)}</p>
          </div>
          {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def kpi_card(
    label: str,
    value: str,
    note: str = "",
    *,
    tone: str = "neutral",
) -> str:
    """Return one KPI card as HTML."""

    return f"""
    <div class="dqt-kpi dqt-kpi-{_e(tone)}">
      <div class="dqt-kpi-label">{_e(label)}</div>
      <div class="dqt-kpi-value">{_e(value)}</div>
      <div class="dqt-kpi-note">{_e(note)}</div>
    </div>
    """


def kpi_grid(
    items: list[tuple[str, str, str, str]],
    *,
    per_row: int = 3,
) -> None:
    """Render KPI cards in a responsive grid."""

    for start in range(0, len(items), per_row):
        columns = st.columns(per_row)
        for column, item in zip(columns, items[start : start + per_row]):
            label, value, note, tone = item
            column.markdown(kpi_card(label, value, note, tone=tone), unsafe_allow_html=True)


def placeholder(section: str, detail: str, next_step: str) -> None:
    """Render a clear, non-functional placeholder for a deferred section."""

    st.markdown(
        f"""
        <div class="dqt-placeholder">
          <div class="dqt-placeholder-icon">○</div>
          <h3>{_e(section)}</h3>
          <p>{_e(detail)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.info(next_step)


def downloads(result: QualityResult) -> None:
    """Render the existing HTML/Excel export actions."""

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
    st.caption(
        "Los reportes incluyen metadatos, perfiles e incidencias; no muestran "
        "valores de celdas por defecto."
    )