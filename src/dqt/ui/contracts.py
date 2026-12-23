"""Contracts page: declarative validation of the current in-memory dataset."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from ..contracts import (
    ContractError,
    contract_from_mapping,
    contract_template,
    validate_contract,
    violations_to_dataframe,
)
from ..models import QualityResult
from .components import page_header


def render_contracts(
    result: QualityResult | None,
    frame: pd.DataFrame | None = None,
) -> None:
    """Render the declarative contracts workspace.

    ``frame`` is the current in-memory DataFrame. It is never written to
    history, logs or exports by this page.
    """

    page_header(
        "Contratos",
        "Valida el análisis actual contra reglas declarativas de negocio.",
        badge="No destructivo",
        badge_tone="neutral",
        context="El contrato no modifica datos ni el Quality Score.",
    )

    if result is None:
        st.info(
            "Todavía no hay un análisis disponible. Ve a «Analizar datos», "
            "sube un archivo CSV/XLSX y ejecuta el análisis."
        )
        return
    if frame is None:
        st.warning(
            "No hay datos en memoria para validar el contrato. "
            "Vuelve a ejecutar el análisis."
        )
        return

    st.caption(
        "Pega un JSON con reglas `not_null`, `unique`, `min`, `max`, "
        "`allowed_values`, `regex` o `type`. Los errores bloquean la validación; "
        "las advertencias se muestran pero no la marcan como fallida."
    )

    if "contract_json" not in st.session_state:
        st.session_state["contract_json"] = json.dumps(
            contract_template(),
            ensure_ascii=False,
            indent=2,
        )

    if st.button("Cargar plantilla de ejemplo"):
        st.session_state["contract_json"] = json.dumps(
            contract_template(),
            ensure_ascii=False,
            indent=2,
        )
        st.rerun()

    contract_json = st.text_area(
        "JSON del contrato",
        key="contract_json",
        height=340,
        placeholder=(
            '{\n  "name": "Mi contrato",\n  "rules": [\n'
            '    {"column": "id", "rule": "not_null"}\n  ]\n}'
        ),
    )
    submitted = st.button("Validar contrato", type="primary")

    if not submitted:
        return

    try:
        contract = contract_from_mapping(json.loads(contract_json))
        result_contract = validate_contract(frame, contract)
    except ContractError as exc:
        st.error(f"Contrato inválido: {exc}")
        return
    except Exception as exc:
        st.error(f"No se pudo validar el contrato: {exc}")
        return

    if result_contract.passed:
        st.success(
            f"Contrato «{result_contract.contract_name}» pasó con "
            f"{result_contract.checked_rules} reglas."
        )
    else:
        st.warning(
            f"Contrato «{result_contract.contract_name}» con "
            f"{result_contract.errors} error(es) y "
            f"{result_contract.warnings} advertencia(s)."
        )

    columns = st.columns(4)
    columns[0].metric("Reglas", f"{result_contract.checked_rules:,}")
    columns[1].metric("Errores", f"{result_contract.errors:,}")
    columns[2].metric("Advertencias", f"{result_contract.warnings:,}")
    columns[3].metric("Informaciones", f"{result_contract.infos:,}")

    violations = violations_to_dataframe(result_contract)
    if violations.empty:
        st.success("No hay violaciones que mostrar.")
    else:
        st.dataframe(violations, hide_index=True, width="stretch")
        st.caption(
            "Solo se muestran conteos y metadatos de la regla; no valores de "
            "celda. La validación no altera el dataset ni el historial."
        )