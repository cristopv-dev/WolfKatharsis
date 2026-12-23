"""Configuration workspace for rules, thresholds, preferences and storage."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..config import APP_VERSION, MAX_FILE_MB, MAX_ROWS
from ..rules.engine import DEFAULT_RULES
from ..storage.history import (
    HistoryError,
    HistoryStore,
    retention_days_from_label,
)
from .labels import category_label, severity_label
from .theme import empty_state, note, page_header, section_title
from .history_management import render_history_management


DEFAULT_PREFERENCES = {
    "language": "Español (ES)",
    "csv_separator": "Detección automática",
    "retention": "90 días",
    "healthy_score": 85,
    "critical_score": 70,
    "max_missing_percent": 5,
    "max_duplicate_percent": 1,
}


def _rules_frame():
    rows = [
        {
            "Código": rule.code,
            "Regla": rule.name,
            "Categoría": category_label(rule.category),
            "Severidad": severity_label(rule.severity),
        }
        for rule in DEFAULT_RULES
    ]
    return pd.DataFrame(rows)


def render_configuration() -> None:
    """Render the configuration page and session preferences."""

    page_header(
        "Configuración",
        "Revisa las reglas del motor, umbrales de referencia, preferencias "
        "de sesión y almacenamiento local.",
        badge=f"v{APP_VERSION}",
        badge_tone="neutral",
    )

    section_title(
        "Reglas de calidad activas",
        "Las validaciones que ejecuta el motor sobre cada dataset.",
    )
    st.dataframe(_rules_frame(), hide_index=True, width="stretch")
    st.caption(
        "Las reglas y sus severidades están definidas en el motor. La interfaz "
        "no modifica todavía el conjunto de reglas ni sus umbrales internos."
    )

    section_title(
        "Umbrales de referencia",
        "Valores orientativos para interpretar la salud del dataset.",
    )
    with st.form("configuration_preferences"):
        left, middle, right = st.columns(3)
        language = left.selectbox(
            "Idioma de la interfaz",
            options=["Español (ES)", "English (EN)"],
            index=0,
        )
        separator = middle.selectbox(
            "Separador CSV predeterminado",
            options=["Detección automática", "Coma (,)", "Punto y coma (;)"],
            index=0,
        )
        retention = right.selectbox(
            "Retención de historial local",
            options=["30 días", "90 días", "Sin límite"],
            index=1,
        )

        thresholds_left, thresholds_middle, thresholds_right = st.columns(3)
        healthy_score = thresholds_left.number_input(
            "Score mínimo saludable (%)",
            min_value=0,
            max_value=100,
            value=DEFAULT_PREFERENCES["healthy_score"],
            step=1,
        )
        critical_score = thresholds_middle.number_input(
            "Umbral de alerta crítica (%)",
            min_value=0,
            max_value=100,
            value=DEFAULT_PREFERENCES["critical_score"],
            step=1,
        )
        max_missing = thresholds_right.number_input(
            "Máx. % nulos por columna",
            min_value=0,
            max_value=100,
            value=DEFAULT_PREFERENCES["max_missing_percent"],
            step=1,
        )

        submit = st.form_submit_button("Guardar preferencias de sesión")

    if submit:
        st.session_state["config_preferences"] = {
            "language": language,
            "csv_separator": separator,
            "retention": retention,
            "healthy_score": int(healthy_score),
            "critical_score": int(critical_score),
            "max_missing_percent": int(max_missing),
        }
        try:
            HistoryStore().set_retention_days(
                retention_days_from_label(retention)
            )
        except HistoryError as exc:
            st.error(f"No se pudo guardar la retención local: {exc}")
        else:
            st.success(
                "Preferencias guardadas en esta sesión. "
                "La retención también se guarda localmente."
            )

    preferences = st.session_state.get("config_preferences", DEFAULT_PREFERENCES)
    st.caption(
        "Los umbrales mostrados son referencia visual. El motor usa sus "
        "reglas y severidades por defecto; no se persiste todavía en el "
        "motor ni en disco."
    )

    section_title(
        "Preferencias guardadas",
        "Estado actual de la configuración. Los umbrales son solo referencia "
        "visual; la retención se persiste localmente.",
    )
    st.dataframe(
        pd.DataFrame(
            [
                {"Ajuste": "Idioma", "Valor": preferences["language"]},
                {"Ajuste": "Separador CSV", "Valor": preferences["csv_separator"]},
                {"Ajuste": "Retención", "Valor": preferences["retention"]},
                {
                    "Ajuste": "Score saludable",
                    "Valor": f"{preferences['healthy_score']}%",
                },
                {
                    "Ajuste": "Alerta crítica",
                    "Valor": f"{preferences['critical_score']}%",
                },
                {
                    "Ajuste": "Nulos máx.",
                    "Valor": f"{preferences['max_missing_percent']}%",
                },
            ]
        ),
        hide_index=True,
        width="stretch",
    )

    section_title(
        "Almacenamiento local",
        "Historial y límites de la aplicación.",
    )
    try:
        store = HistoryStore()
        prune = store.prune_expired_for_policy()
        total = store.count()
        note(
            f"Historial local: {total} análisis guardados. "
            f"Retención activa: {prune.policy_label}. "
            f"El motor limita archivos a {MAX_FILE_MB} MB y {MAX_ROWS:,} filas.",
            tone="info",
        )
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
    except HistoryError as exc:
        empty_state(
            "Historial no disponible",
            f"No se pudo leer el historial local: {exc}",
            "Revisa los permisos del directorio .data y vuelve a intentarlo.",
        )

    with st.expander("Restablecer preferencias de sesión"):
        st.write(
            "Vuelve a los valores iniciales de esta sesión. No elimina el "
            "historial ni los archivos originales; la retención persistida no "
            "se borra con este botón."
        )
        if st.button("Restablecer preferencias"):
            st.session_state.pop("config_preferences", None)
            st.success("Preferencias restablecidas en esta sesión.")

    st.divider()
    render_history_management()