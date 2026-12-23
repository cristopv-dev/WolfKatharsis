"""Transformations page: build a plan, preview it, then apply it on a copy."""

from __future__ import annotations

import json
from datetime import datetime

import pandas as pd
import streamlit as st

from ..audit.store import AuditStore
from ..operations.registry import list_operations
from ..pipeline import (
    Approval,
    PlanStatus,
    apply_plan,
    cancel_plan,
    create_plan,
)
from ..preview import build_preview
from .components import page_header


def _plan_template() -> dict:
    return {
        "name": "Limpiar texto (ejemplo)",
        "operations": [
            {
                "operation_id": "trim_whitespace",
                "params": {"columns": ["customer"]},
            }
        ],
    }


def _operation_rows() -> list[dict]:
    rows = []
    for spec in list_operations():
        rows.append(
            {
                "id": spec.id,
                "operación": spec.name,
                "riesgo": spec.risk,
                "reversible": "Sí" if spec.reversible else "No",
                "descripción": spec.description,
            }
        )
    return rows


def _preview_rows(preview) -> list[dict]:
    rows = []
    for item in preview.operations:
        rows.append(
            {
                "operación": item.name,
                "id": item.operation_id,
                "riesgo": item.risk,
                "reversible": "Sí" if item.reversible else "No",
                "filas afectadas": item.affected_rows,
                "celdas afectadas": item.affected_cells,
                "cambios de columna": len(item.column_changes),
            }
        )
    return rows


def _column_change_rows(preview) -> list[dict]:
    return [
        {
            "columna anterior": change.old,
            "columna nueva": change.new,
            "motivos": ", ".join(change.reasons),
        }
        for change in preview.column_changes
    ]


def _example_rows(preview) -> list[dict]:
    return [
        {
            "operación": example.operation_id,
            "fila": example.row_index,
            "columna": example.column,
            "antes": example.before,
            "después": example.after,
        }
        for example in preview.examples
    ]


def _audit_rows(store: AuditStore) -> list[dict]:
    rows = []
    for record in store.records():
        rows.append(
            {
                "audit_id": record.audit_id,
                "plan": record.plan_name,
                "estado": record.status,
                "operaciones": len(record.operations),
                "filas antes": record.rows_before,
                "filas después": record.rows_after,
                "celdas antes": record.cells_before,
                "celdas después": record.cells_after,
                "error": record.error or "",
            }
        )
    return rows


def render_transforms(
    result,
    frame: pd.DataFrame | None,
) -> None:
    """Render the transformation workspace.

    The page never exports or overwrites files. Applying a plan returns a new
    in-memory DataFrame; the original ``frame`` remains untouched.
    """

    page_header(
        "Transformaciones",
        "Define un plan, previsualiza cambios exactos y aplica sobre una copia.",
        badge="Sobre copia",
        badge_tone="good",
        context="El original no se modifica y no se generan archivos.",
    )

    if result is None or frame is None:
        st.info(
            "Todavía no hay datos en memoria. Ejecuta un análisis en «Analizar datos» "
            "o carga un dataset de prueba para poder construir un plan."
        )
        return

    st.caption(
        "Las operaciones son deterministas y deben declararse explícitamente. "
        "Ninguna anomalía se corrige automáticamente. La exportación está fuera de esta fase."
    )

    if "transform_plan_json" not in st.session_state:
        st.session_state["transform_plan_json"] = json.dumps(
            _plan_template(),
            ensure_ascii=False,
            indent=2,
        )

    with st.expander("Catálogo de operaciones", expanded=True):
        st.dataframe(
            pd.DataFrame(_operation_rows()),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "Las operaciones no reversibles indican que la copia no puede volver "
            "al estado anterior por sí sola; el frame original permanece intacto."
        )

    st.markdown("### 1. Plan y previsualización")
    plan_json = st.text_area(
        "JSON del plan",
        key="transform_plan_json",
        height=260,
        placeholder=(
            '{\n  "name": "Mi plan",\n  "operations": [\n'
            '    {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}\n'
            "  ]\n}"
        ),
    )
    create_clicked = st.button(
        "Crear plan y previsualizar",
        type="primary",
    )
    if create_clicked:
        try:
            plan = create_plan(json.loads(plan_json))
            preview = build_preview(plan, frame)
        except Exception as exc:
            st.session_state["transform_plan"] = None
            st.session_state["transform_preview"] = None
            st.session_state["transform_after"] = None
            st.session_state["transform_last_result"] = None
            st.error(f"No se pudo crear o validar el plan: {exc}")
            st.rerun()
        else:
            st.session_state["transform_plan"] = plan
            st.session_state["transform_preview"] = preview
            st.session_state["transform_after"] = None
            st.session_state["transform_last_result"] = None
            st.rerun()

    plan = st.session_state.get("transform_plan")

    if plan is None:
        st.info("Crea un plan para ver su previsualización.")
        return

    if plan.status == PlanStatus.DRAFT:
        preview = st.session_state.get("transform_preview")
        if preview is None:
            st.info("El plan existe, pero aún no hay una previsualización generada.")
            return

        if preview.error is not None:
            st.error(f"La previsualización falló: {preview.error}")
            if preview.validation.errors:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "código": issue.code,
                                "mensaje": issue.message,
                                "operación": issue.operation_index,
                            }
                            for issue in preview.validation.errors
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
            return

        st.success(
            f"Plan «{plan.name}»: {len(plan.operations)} operación(es), "
            f"{preview.affected_rows} fila(s) y {preview.affected_cells} celda(s) "
            "potencialmente afectadas."
        )
        if preview.warnings:
            for warning in preview.warnings:
                st.warning(warning)

        st.markdown("#### Impacto por operación")
        st.dataframe(
            pd.DataFrame(_preview_rows(preview)),
            hide_index=True,
            width="stretch",
        )

        column_changes = _column_change_rows(preview)
        if column_changes:
            st.markdown("#### Cambios de nombres de columna")
            st.dataframe(
                pd.DataFrame(column_changes),
                hide_index=True,
                width="stretch",
            )

        examples = _example_rows(preview)
        if examples:
            st.markdown("#### Ejemplos antes/después")
            st.dataframe(
                pd.DataFrame(examples),
                hide_index=True,
                width="stretch",
            )
            st.caption(
                "Ejemplos limitados para inspección. El preview no modificó el original "
                "ni generó archivos."
            )

        st.markdown("### 2. Aprobación y ejecución sobre copia")
        approved_by = st.text_input(
            "Nombre para aprobar",
            key="transform_approved_by",
            placeholder="Tu nombre o identificador",
        )
        confirmed = st.checkbox(
            "Aprobé la ejecución sobre una copia; el original no se modificará.",
            key="transform_confirmed",
        )
        can_apply = bool(approved_by.strip() and confirmed)
        apply_clicked = st.button(
            "Aplicar sobre copia",
            type="primary",
            disabled=not can_apply,
        )
        cancel_clicked = st.button("Cancelar plan")

        if cancel_clicked:
            st.session_state["transform_plan"] = cancel_plan(plan)
            st.session_state["transform_preview"] = None
            st.session_state["transform_after"] = None
            st.session_state["transform_last_result"] = None
            st.rerun()

        if apply_clicked:
            store = st.session_state.setdefault("transform_audit_store", AuditStore())
            try:
                result = apply_plan(
                    plan,
                    frame,
                    Approval(
                        plan_id=plan.plan_id,
                        content_hash=plan.content_hash,
                        approved_by=approved_by.strip(),
                        approved_at=datetime.now(),
                        preview_hash=preview.preview_hash,
                        frame_fingerprint=preview.frame_fingerprint,
                    ),
                    audit_store=store,
                )
            except Exception as exc:
                st.error(f"No se pudo aplicar el plan: {exc}")
                st.session_state["transform_plan"] = plan
                st.session_state["transform_preview"] = None
                st.session_state["transform_after"] = None
                st.session_state["transform_last_result"] = None
                st.rerun()
            else:
                st.session_state["transform_plan"] = result.plan
                st.session_state["transform_preview"] = None
                st.session_state["transform_after"] = result.frame
                st.session_state["transform_last_result"] = result
                st.rerun()
    elif plan.status == PlanStatus.APPLIED:
        st.success("Plan aplicado sobre una copia.")
        after = st.session_state.get("transform_after")
        if after is not None:
            st.write(
                f"Original: {len(frame):,} filas × {frame.shape[1]:,} columnas · "
                f"Copia: {len(after):,} filas × {after.shape[1]:,} columnas."
            )
            st.caption("El DataFrame original no se modificó.")
        last = st.session_state.get("transform_last_result")
        if last is not None:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "validación posterior": "pasada" if last.validation.passed else "falló",
                            "errores": "; ".join(last.validation.errors),
                        }
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
    elif plan.status == PlanStatus.FAILED:
        st.error("Este plan falló y no puede ejecutarse. Creá un plan nuevo si necesitás reintentar.")
    else:
        st.warning("Este plan fue cancelado y no puede aplicarse.")

    st.markdown("### Auditoría")
    store = st.session_state.setdefault("transform_audit_store", AuditStore())
    rows = _audit_rows(store)
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "La auditoría guarda identificadores, metadatos de operaciones y "
            "conteos agregados; no guarda valores de celdas ni muestras."
        )
    else:
        st.info("Aún no hay ejecuciones auditadas.")