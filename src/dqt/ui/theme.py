"""Shared visual language for the Streamlit interface.

The tokens and component markup follow the approved Stitch designs: a light,
restrained navy/blue analytical identity, white cards, subtle borders, clear
typographic hierarchy and semantic colors for statuses.
"""

from __future__ import annotations

import html
from typing import Iterable

import streamlit as st

PRIMARY = "#002444"
PRIMARY_CONTAINER = "#1B3A5C"
PRIMARY_SOFT = "#EAF1FF"
ON_PRIMARY_SOFT = "#001C38"
SECONDARY = "#555F6F"
TERTIARY = "#436084"
SUCCESS = "#166534"
SUCCESS_SOFT = "#DCFCE7"
ON_SUCCESS_SOFT = "#14532D"
WARNING = "#92400E"
WARNING_SOFT = "#FEF3C7"
ON_WARNING_SOFT = "#78350F"
ERROR = "#BA1A1A"
ERROR_SOFT = "#FFDAD6"
ON_ERROR_SOFT = "#93000A"
INFO = "#1D4ED8"
INFO_SOFT = "#DBEAFE"
ON_INFO_SOFT = "#1E3A8A"
BACKGROUND = "#FAF9FC"
SURFACE = "#FFFFFF"
SURFACE_LOW = "#F4F3F6"
SURFACE_VARIANT = "#DFE2EB"
OUTLINE = "#73777F"
OUTLINE_VARIANT = "#C3C6CF"
ON_SURFACE = "#1A1C1E"
ON_SURFACE_VARIANT = "#43474E"

_FONT_BODY = '"Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif'
_FONT_DISPLAY = '"Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif'
_FONT_MONO = '"Cascadia Mono", Consolas, "Courier New", monospace'


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def inject_css() -> None:
    """Install the design tokens and Streamlit component overrides."""

    st.markdown(
        f"""
        <style>
          :root {{
            --dqt-primary: {PRIMARY};
            --dqt-primary-container: {PRIMARY_CONTAINER};
            --dqt-primary-soft: {PRIMARY_SOFT};
            --dqt-on-primary-soft: {ON_PRIMARY_SOFT};
            --dqt-secondary: {SECONDARY};
            --dqt-tertiary: {TERTIARY};
            --dqt-success: {SUCCESS};
            --dqt-success-soft: {SUCCESS_SOFT};
            --dqt-warning: {WARNING};
            --dqt-warning-soft: {WARNING_SOFT};
            --dqt-error: {ERROR};
            --dqt-error-soft: {ERROR_SOFT};
            --dqt-info: {INFO};
            --dqt-info-soft: {INFO_SOFT};
            --dqt-background: {BACKGROUND};
            --dqt-surface: {SURFACE};
            --dqt-surface-low: {SURFACE_LOW};
            --dqt-surface-variant: {SURFACE_VARIANT};
            --dqt-outline: {OUTLINE};
            --dqt-outline-variant: {OUTLINE_VARIANT};
            --dqt-on-surface: {ON_SURFACE};
            --dqt-on-surface-variant: {ON_SURFACE_VARIANT};
          }}

          .stApp {{
            background: var(--dqt-background);
            font-family: {_FONT_BODY};
            color: var(--dqt-on-surface);
          }}
          .block-container {{
            max-width: 1440px !important;
            padding-top: 1.1rem !important;
            padding-bottom: 2rem !important;
          }}
          h1, h2, h3, h4, h5, h6 {{
            font-family: {_FONT_DISPLAY};
            color: var(--dqt-on-surface);
          }}
          p, li, label {{
            font-family: {_FONT_BODY};
          }}
          footer {{ visibility: hidden; }}

          .dqt-header {{
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 20px;
            padding: 20px 24px;
            margin: 0 0 16px 0;
            background: var(--dqt-surface);
            border: 1px solid var(--dqt-outline-variant);
            border-radius: 12px;
            box-shadow: 0 4px 16px rgba(26, 28, 30, 0.045);
          }}
          .dqt-header-main {{ min-width: 0; }}
          .dqt-eyebrow {{
            color: var(--dqt-secondary);
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            margin: 0 0 4px;
          }}
          .dqt-header h2 {{
            margin: 0;
            font-size: 24px;
            line-height: 30px;
            letter-spacing: -0.25px;
            font-weight: 600;
          }}
          .dqt-header p {{
            margin: 6px 0 0;
            color: var(--dqt-on-surface-variant);
            font-size: 14px;
            line-height: 20px;
            max-width: 900px;
          }}
          .dqt-header-side {{
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
            justify-content: flex-end;
          }}

          .dqt-badge {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 6px 10px;
            border-radius: 6px;
            font-size: 12px;
            line-height: 16px;
            font-weight: 600;
            white-space: nowrap;
            border: 1px solid transparent;
          }}
          .dqt-badge-neutral {{ background: var(--dqt-surface-low); color: var(--dqt-on-surface-variant); border-color: var(--dqt-outline-variant); }}
          .dqt-badge-good {{ background: var(--dqt-success-soft); color: var(--dqt-on-success-soft); }}
          .dqt-badge-warn {{ background: var(--dqt-warning-soft); color: var(--dqt-on-warning-soft); }}
          .dqt-badge-bad {{ background: var(--dqt-error-soft); color: var(--dqt-on-error-soft); }}
          .dqt-badge-info {{ background: var(--dqt-info-soft); color: var(--dqt-on-info-soft); }}

          .dqt-card {{
            background: var(--dqt-surface);
            border: 1px solid var(--dqt-outline-variant);
            border-radius: 12px;
            padding: 18px;
            box-shadow: 0 4px 16px rgba(26, 28, 30, 0.04);
          }}
          .dqt-card-title {{
            margin: 0 0 4px;
            font-size: 16px;
            line-height: 22px;
            font-weight: 600;
          }}
          .dqt-card-subtitle {{
            margin: 0 0 12px;
            color: var(--dqt-on-surface-variant);
            font-size: 12px;
            line-height: 16px;
          }}

          .dqt-kpi {{
            background: var(--dqt-surface);
            border: 1px solid var(--dqt-outline-variant);
            border-top: 4px solid var(--dqt-secondary);
            border-radius: 10px;
            padding: 16px;
            min-height: 126px;
            box-shadow: 0 4px 14px rgba(26, 28, 30, 0.045);
          }}
          .dqt-kpi-good {{ border-top-color: var(--dqt-success); }}
          .dqt-kpi-warn {{ border-top-color: #B7791F; }}
          .dqt-kpi-bad {{ border-top-color: var(--dqt-error); }}
          .dqt-kpi-info {{ border-top-color: var(--dqt-info); }}
          .dqt-kpi-neutral {{ border-top-color: var(--dqt-secondary); }}
          .dqt-kpi-top {{
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 8px;
          }}
          .dqt-kpi-label {{
            color: var(--dqt-on-surface-variant);
            font-size: 11px;
            line-height: 16px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
          }}
          .dqt-kpi-icon {{
            color: var(--dqt-primary);
            font-size: 20px;
            line-height: 20px;
          }}
          .dqt-kpi-value {{
            color: var(--dqt-on-surface);
            font-family: {_FONT_DISPLAY};
            font-size: 28px;
            line-height: 34px;
            font-weight: 700;
            margin-top: 8px;
            font-variant-numeric: tabular-nums;
          }}
          .dqt-kpi-note {{
            color: var(--dqt-on-surface-variant);
            font-size: 12px;
            line-height: 16px;
            margin-top: 6px;
          }}

          .dqt-section-title {{
            margin: 22px 0 10px;
            font-size: 18px;
            line-height: 24px;
            font-weight: 600;
          }}
          .dqt-section-subtitle {{
            margin: -4px 0 12px;
            color: var(--dqt-on-surface-variant);
            font-size: 12px;
            line-height: 16px;
          }}

          .dqt-empty {{
            background: var(--dqt-surface);
            border: 1px dashed var(--dqt-outline-variant);
            border-radius: 12px;
            padding: 24px;
            margin: 12px 0 16px;
          }}
          .dqt-empty-title {{
            margin: 8px 0 4px;
            font-size: 16px;
            line-height: 22px;
            font-weight: 600;
          }}
          .dqt-empty p {{
            margin: 0;
            color: var(--dqt-on-surface-variant);
            font-size: 13px;
            line-height: 20px;
          }}

          .dqt-banner {{
            background: var(--dqt-primary-soft);
            border: 1px solid #C9D9EC;
            border-radius: 12px;
            padding: 16px 18px;
            margin: 0 0 16px;
          }}
          .dqt-banner-title {{
            margin: 0;
            font-size: 16px;
            line-height: 22px;
            font-weight: 600;
            color: var(--dqt-on-primary-soft);
          }}
          .dqt-banner p {{
            margin: 4px 0 0;
            color: var(--dqt-on-primary-soft);
            font-size: 13px;
            line-height: 19px;
          }}

          .dqt-toolbar {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            flex-wrap: wrap;
            margin: 0 0 10px;
          }}
          .dqt-toolbar-title {{
            margin: 0;
            font-size: 16px;
            line-height: 22px;
            font-weight: 600;
          }}
          .dqt-toolbar-caption {{
            color: var(--dqt-on-surface-variant);
            font-size: 12px;
            line-height: 16px;
          }}

          .dqt-progress {{
            height: 8px;
            border-radius: 999px;
            background: var(--dqt-surface-variant);
            overflow: hidden;
            margin: 8px 0 12px;
          }}
          .dqt-progress > div {{
            height: 100%;
            border-radius: 999px;
            background: var(--dqt-primary);
          }}

          .dqt-severity-bar {{
            display: flex;
            width: 100%;
            height: 12px;
            border-radius: 999px;
            overflow: hidden;
            background: var(--dqt-surface-variant);
            margin: 10px 0 8px;
          }}
          .dqt-severity-bar span {{ display: block; height: 100%; }}
          .dqt-legend {{
            display: flex;
            gap: 16px;
            flex-wrap: wrap;
            font-size: 12px;
            color: var(--dqt-on-surface-variant);
          }}
          .dqt-legend span {{ display: inline-flex; align-items: center; gap: 6px; }}
          .dqt-dot {{ width: 9px; height: 9px; border-radius: 2px; display: inline-block; }}

          .dqt-note {{
            background: var(--dqt-info-soft);
            border: 1px solid #B7D0FE;
            border-radius: 10px;
            padding: 12px 14px;
            color: var(--dqt-on-info-soft);
            font-size: 13px;
            line-height: 19px;
            margin: 10px 0 14px;
          }}
          .dqt-warning-box {{
            background: var(--dqt-warning-soft);
            border: 1px solid #F3D9A4;
            border-radius: 10px;
            padding: 12px 14px;
            color: var(--dqt-on-warning-soft);
            font-size: 13px;
            line-height: 19px;
            margin: 10px 0 14px;
          }}

          .dqt-sidebar-brand {{
            color: var(--dqt-on-surface);
            font-family: {_FONT_DISPLAY};
            font-size: 17px;
            line-height: 22px;
            font-weight: 700;
            padding: 4px 2px 12px;
          }}
          [data-testid="stSidebar"] {{
            background: #F4F3F6;
            border-right: 1px solid var(--dqt-outline-variant);
          }}
          [data-testid="stSidebar"] .stRadio label {{
            padding: 9px 10px;
            border-radius: 8px;
            font-size: 14px;
          }}
          [data-testid="stSidebar"] .stRadio label:hover {{
            background: var(--dqt-surface);
          }}

          .stButton button {{
            border-radius: 8px;
            font-weight: 600;
          }}
          .stTextInput input, .stTextArea textarea, .stSelectbox div[data-basex="SelectboxInput"] {{
            border-radius: 8px;
          }}
          [data-testid="stDataFrame"] {{
            border: 1px solid var(--dqt-outline-variant);
            border-radius: 10px;
            overflow: hidden;
          }}
          [data-testid="stDataFrame"] iframe {{
            border: 0;
          }}
          [data-testid="stTabs"] [role="tab"] {{
            border-radius: 8px;
            font-weight: 600;
          }}
          [data-testid="stProgress"] > div {{
            background: var(--dqt-surface-variant);
          }}
          [data-testid="stProgress"] > div > div {{
            background: var(--dqt-primary);
          }}

          @media (max-width: 900px) {{
            .dqt-header {{ flex-direction: column; }}
            .dqt-header-side {{ justify-content: flex-start; }}
            .dqt-kpi {{ min-height: 112px; }}
          }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(
    title: str,
    subtitle: str,
    *,
    badge: str | None = None,
    badge_tone: str = "neutral",
    context: str | None = None,
) -> None:
    """Render the shared page header with breadcrumb-like eyebrow and badge."""

    badge_html = ""
    if badge:
        badge_html = (
            f'<span class="dqt-badge dqt-badge-{_e(badge_tone)}">{_e(badge)}</span>'
        )
    context_html = ""
    if context:
        context_html = f'<span class="dqt-toolbar-caption">{_e(context)}</span>'
    st.markdown(
        f"""
        <div class="dqt-header">
          <div class="dqt-header-main">
            <div class="dqt-eyebrow">Data Quality Toolkit / {_e(title)}</div>
            <h2>{_e(title)}</h2>
            <p>{_e(subtitle)}</p>
          </div>
          <div class="dqt-header-side">
            {context_html}
            {badge_html}
          </div>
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
    icon: str = "",
) -> str:
    """Return one KPI card in the Stitch visual language."""

    icon_html = (
        f'<span class="material-symbols-outlined dqt-kpi-icon" aria-hidden="true">{_e(icon)}</span>'
        if icon
        else ""
    )
    return f"""
    <div class="dqt-kpi dqt-kpi-{_e(tone)}">
      <div class="dqt-kpi-top">
        <span class="dqt-kpi-label">{_e(label)}</span>
        {icon_html}
      </div>
      <div class="dqt-kpi-value">{_e(value)}</div>
      <div class="dqt-kpi-note">{_e(note)}</div>
    </div>
    """


def kpi_grid(
    items: list[tuple],
    *,
    per_row: int = 4,
) -> None:
    """Render KPI cards.

    Items may be 4-tuples ``(label, value, note, tone)`` or 5-tuples with an
    icon as the final element.
    """

    for start in range(0, len(items), per_row):
        columns = st.columns(per_row)
        for column, item in zip(columns, items[start : start + per_row]):
            if len(item) == 5:
                label, value, note, tone, icon = item
            else:
                label, value, note, tone = item
                icon = ""
            column.markdown(
                kpi_card(label, value, note, tone=tone, icon=icon),
                unsafe_allow_html=True,
            )


def badge(text: str, tone: str = "neutral") -> str:
    """Return a small status badge."""

    return (
        f'<span class="dqt-badge dqt-badge-{_e(tone)}">{_e(text)}</span>'
    )


def empty_state(
    title: str,
    detail: str,
    next_step: str | None = None,
) -> None:
    """Render a consistent empty state."""

    st.markdown(
        f"""
        <div class="dqt-empty">
          <div class="dqt-empty-title">{_e(title)}</div>
          <p>{_e(detail)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if next_step:
        st.info(next_step)


def note(text: str, *, tone: str = "info") -> None:
    """Render an inline informational or warning note."""

    if tone == "warning":
        st.markdown(f'<div class="dqt-warning-box">{_e(text)}</div>', unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="dqt-note">{_e(text)}</div>', unsafe_allow_html=True)


def section_title(title: str, subtitle: str | None = None) -> None:
    """Render a section heading with an optional subtitle."""

    subtitle_html = (
        f'<div class="dqt-section-subtitle">{_e(subtitle)}</div>' if subtitle else ""
    )
    st.markdown(
        f'<div class="dqt-section-title">{_e(title)}</div>{subtitle_html}',
        unsafe_allow_html=True,
    )


def severity_bar(
    counts: dict[str, int],
    *,
    total: int | None = None,
) -> None:
    """Render a horizontal severity distribution bar from real counts."""

    from .labels import severity_label

    total = int(total or sum(counts.values()))
    if total <= 0:
        st.caption("Sin incidencias para representar.")
        return
    colors = {
        "high": "#B44A3F",
        "medium": "#B7791F",
        "low": "#2F6FBE",
        "info": "#5B6770",
    }
    segments = []
    legend = []
    for severity in ("high", "medium", "low", "info"):
        count = int(counts.get(severity, 0))
        if count <= 0:
            continue
        width = count / total * 100
        segments.append(
            f'<span style="width:{width:.4f}%;background:{colors[severity]}"></span>'
        )
        legend.append(
            f'<span><span class="dqt-dot" style="background:{colors[severity]}"></span>'
            f"{severity_label(severity)} ({count})</span>"
        )
    st.markdown(
        f'<div class="dqt-severity-bar">{"".join(segments)}</div>'
        f'<div class="dqt-legend">{"".join(legend)}</div>',
        unsafe_allow_html=True,
    )