"""Reusable Streamlit presentation components for the dashboard."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from ..models import QualityResult
from ..reporting.excel_exporter import build_excel_bytes
from ..reporting.html_exporter import build_html
from .theme import kpi_card, kpi_grid, page_header


def _e(value: object) -> str:
    import html

    return html.escape("" if value is None else str(value), quote=True)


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
        "Exportar reporte HTML",
        build_html(result).encode("utf-8"),
        file_name=f"dqt_report_{timestamp}.html",
        mime="text/html",
    )
    st.download_button(
        "Exportar libro Excel (.xlsx)",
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