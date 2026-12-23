"""Streamlit components for history database management: detection, backup, migration, verification."""

from __future__ import annotations

import os
import streamlit as st

from pathlib import Path

from ..config import DATA_DIR
from ..storage.migration import (
    BackupError,
    DetectionResult,
    LegacyCandidate,
    MigrationError,
    MigrationResult,
    VerificationError,
    VerificationResult,
    backup_history,
    detect_legacy_histories,
    is_migratable,
    migrate_history,
    verify_migration,
)
from .theme import empty_state, note, page_header, section_title


def _format_bytes(size: int) -> str:
    """Format bytes as human-readable string."""
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size = size // 1024
    return f"{size:.1f} TB"


def _render_legacy_candidate(candidate: LegacyCandidate, idx: int) -> None:
    """Render a single legacy candidate card."""
    status_color = "good" if candidate.valid else "bad"
    status_text = "Válido" if candidate.valid else "Inválido"
    migratable = is_migratable(candidate)

    with st.container():
        st.markdown(f"**{idx}. {candidate.path}**")
        col1, col2, col3 = st.columns(3)
        col1.metric("Tipo", candidate.source_type)
        col2.metric("Estado", status_text, delta=None, delta_color="off")
        col3.metric("Migrable", "Sí" if migratable else "No")

        if candidate.reason:
            st.caption(f"Motivo: {candidate.reason}")

        cols = st.columns(4)
        cols[0].metric("Análisis", candidate.record_count)
        cols[1].metric("Hallazgos", candidate.findings_count)
        cols[2].metric("Config.", candidate.settings_count)
        cols[3].metric("Tamaño", _format_bytes(candidate.size_bytes))

        if candidate.last_analyzed_at:
            st.caption(f"Última actividad: {candidate.last_analyzed_at}")

        st.divider()


def _render_detection_section() -> None:
    """Render the legacy history detection section."""
    section_title(
        "Detección de historiales legados",
        "Identifica bases de datos DQT en ubicaciones históricas conocidas. "
        "Solo lectura; no modifica ningún almacenamiento.",
    )

    if st.button("Escanear ubicaciones históricas", type="primary", key="detect_history_btn"):
        with st.spinner("Escaneando..."):
            try:
                result: DetectionResult = detect_legacy_histories(DATA_DIR)
                st.session_state["detection_result"] = result
            except Exception as exc:
                st.error(f"Error en detección: {exc}")
                st.session_state.pop("detection_result", None)

    result: DetectionResult | None = st.session_state.get("detection_result")

    if result is not None:
        note(
            f"Historial actual: {result.current_history_path}",
            tone="info",
        )

        if not result.candidates:
            empty_state(
                "Sin candidatos",
                "No se encontraron historiales legados en las ubicaciones conocidas.",
                "Si tienes un historial en otra ubicación, usa 'Backup' o 'Migración' directamente.",
            )
            return

        st.subheader(f"Candidatos encontrados ({len(result.candidates)})")

        valid_count = sum(1 for c in result.candidates if c.valid)
        migratable_count = sum(1 for c in result.candidates if is_migratable(c))
        st.caption(f"{valid_count} válidos · {migratable_count} migrables · {len(result.candidates)} totales")

        for i, candidate in enumerate(result.candidates, 1):
            _render_legacy_candidate(candidate, i)


def _render_backup_section() -> None:
    """Render the backup section."""
    section_title(
        "Backup de historial",
        "Crea una copia consistente y verificada de una base de historial DQT. "
        "El origen no se modifica. El backup se verifica con integrity_check y comparación de contenido.",
    )

    source_input = st.text_input(
        "Ruta del historial a respaldar",
        value=str(DATA_DIR / "history.db"),
        help="Ruta absoluta o relativa al archivo history.db",
        key="backup_source_input",
    )

    backup_dir_input = st.text_input(
        "Directorio de backup (opcional)",
        placeholder="Mismo directorio que el origen",
        help="Si se deja vacío, el backup se guarda junto al origen",
        key="backup_dir_input",
    )

    if st.button("Crear backup", type="primary", key="create_backup_btn"):
        source_path_str = source_input.strip()
        if not source_path_str:
            st.error("Debe especificar la ruta del historial de origen.")
            return

        backup_dir_str = backup_dir_input.strip() if backup_dir_input.strip() else None

        with st.spinner("Creando backup verificado..."):
            try:
                backup_path = backup_history(
                    Path(source_path_str),
                    backup_dir=Path(backup_dir_str) if backup_dir_str else None,
                )
                st.success(f"Backup creado exitosamente: {backup_path}")
                st.info(f"Tamaño: {_format_bytes(backup_path.stat().st_size)}")
            except BackupError as exc:
                st.error(f"Error en backup: {exc}")
            except VerificationError as exc:
                st.error(f"Verificación falló: {exc}")
            except Exception as exc:
                st.error(f"Error inesperado: {exc}")


def _render_migration_section() -> None:
    """Render the migration section with explicit confirmation."""
    section_title(
        "Migración de historial",
        "Traslada un historial desde una ubicación antigua a la actual. "
        "Operación transaccional: backup obligatorio, verificación pre-commit, rollback ante fallo. "
        "Nunca sobrescribe un destino con datos.",
    )

    col_src, col_dst = st.columns(2)
    with col_src:
        source_path = st.text_input(
            "Historial de origen",
            placeholder="ej. C:\\Users\\...\\history.db",
            help="Ruta completa al historial de origen",
            key="migrate_source_input",
        )
    with col_dst:
        dest_path = st.text_input(
            "Historial de destino",
            value=str(DATA_DIR / "history.db"),
            help="Ruta completa al historial de destino (actual)",
            key="migrate_dest_input",
        )

    backup_dir = st.text_input(
        "Directorio de backup (opcional)",
        placeholder="Mismo directorio que el origen",
        key="migrate_backup_dir_input",
    )

    # Show summary before confirmation
    if source_path and dest_path:
        st.info(
            f"**Resumen:**\n"
            f"- Origen: `{source_path}`\n"
            f"- Destino: `{dest_path}`\n"
            f"- Backup: `{backup_dir or 'mismo directorio que origen'}`\n"
            f"- ⚠️ Se creará backup obligatorio antes de migrar\n"
            f"- ⚠️ El destino NO debe contener datos previos"
        )

    # Confirmation workflow
    confirm_key = "migrate_confirm_checkbox"
    execute_key = "migrate_execute_btn"

    if st.button("Preparar migración", type="secondary", key="migrate_prepare_btn"):
        source_path_str = source_path.strip()
        dest_path_str = dest_path.strip()
        if not source_path_str or not dest_path_str:
            st.error("Debe especificar origen y destino.")
            return
        st.session_state[confirm_key] = True
        st.session_state["migrate_params"] = {
            "source": source_path_str,
            "dest": dest_path_str,
            "backup_dir": backup_dir.strip() if backup_dir.strip() else None,
        }
        st.rerun()

    if st.session_state.get(confirm_key, False):
        st.warning(
            "**Confirma la migración**\n\n"
            "Esta operación:\n"
            "1. Crea un backup verificado del origen\n"
            "2. Migra transaccionalmente analyses, findings y settings\n"
            "3. Verifica equivalencia completa antes de confirmar\n"
            "4. Hace rollback automático si algo falla\n\n"
            "El historial original NO se elimina. El backup se conserva."
        )
        confirmed = st.checkbox(
            "Confirmo que deseo realizar esta migración",
            key=confirm_key,
            value=True,
        )

        if st.button(
            "Ejecutar migración",
            type="primary",
            disabled=not confirmed,
            key=execute_key,
        ):
            params = st.session_state.get("migrate_params", {})
            with st.spinner("Migrando..."):
                try:
                    result: MigrationResult = migrate_history(
                        Path(params["source"]),
                        Path(params["dest"]),
                        backup_dir=Path(params["backup_dir"]) if params.get("backup_dir") else None,
                    )
                    st.session_state["migration_result"] = result
                    st.session_state[confirm_key] = False
                    st.rerun()
                except MigrationError as exc:
                    st.error(f"Migración fallida: {exc}")
                    st.session_state[confirm_key] = False
                except Exception as exc:
                    st.error(f"Error inesperado: {exc}")
                    st.session_state[confirm_key] = False

    # Show result
    migration_result: MigrationResult | None = st.session_state.get("migration_result")
    if migration_result is not None:
        if migration_result.success:
            st.success("Migración completada exitosamente")
            cols = st.columns(3)
            cols[0].metric("Analyses", migration_result.records_migrated)
            cols[1].metric("Findings", migration_result.findings_migrated)
            cols[2].metric("Settings", migration_result.settings_migrated)
            if migration_result.backup_path:
                st.info(f"Backup guardado en: {migration_result.backup_path}")
        else:
            st.error(f"Migración fallida: {migration_result.error}")

        if st.button("Limpiar resultado", key="clear_migration_result"):
            st.session_state.pop("migration_result", None)
            st.rerun()


def _render_verification_section() -> None:
    """Render the migration verification section."""
    section_title(
        "Verificación de migración",
        "Comprueba la integridad y equivalencia completa entre origen y destino. "
        "No modifica ninguna de las dos bases.",
    )

    col_src, col_dst = st.columns(2)
    with col_src:
        source_path = st.text_input(
            "Historial de origen",
            placeholder="ej. C:\\Users\\...\\legacy.db",
            key="verify_source_input",
        )
    with col_dst:
        dest_path = st.text_input(
            "Historial de destino",
            placeholder="ej. C:\\Users\\...\\current.db",
            key="verify_dest_input",
        )

    if st.button("Verificar migración", type="primary", key="verify_migration_btn"):
        source_path_str = source_path.strip()
        dest_path_str = dest_path.strip()
        if not source_path_str or not dest_path_str:
            st.error("Debe especificar origen y destino.")
            return

        with st.spinner("Verificando..."):
            try:
                result: VerificationResult = verify_migration(Path(source_path_str), Path(dest_path_str))
                st.session_state["verification_result"] = result
            except Exception as exc:
                st.error(f"Error en verificación: {exc}")
                st.session_state.pop("verification_result", None)

    result: VerificationResult | None = st.session_state.get("verification_result")
    if result is not None:
        if result.success:
            st.success("✓ Verificación EXITOSA: origen y destino son equivalentes")
        else:
            st.error("✗ Verificación FALLIDA: origen y destino difieren")
            if result.error:
                st.caption(f"Detalle: {result.error}")

        cols = st.columns(3)
        cols[0].metric("Integridad origen", result.source_integrity)
        cols[1].metric("Integridad destino", result.dest_integrity)
        cols[2].metric("Esquema compatible", "Sí" if result.schema_compatible else "No")

        cols2 = st.columns(4)
        cols2[0].metric("Contenido equivalente", "Sí" if result.content_equivalent else "No")
        cols2[1].metric("IDs preservados", "Sí" if result.ids_preserved else "No")
        cols2[2].metric("Analyses", "Sí" if result.analyses_match else "No")
        cols2[3].metric("Findings", "Sí" if result.findings_match else "No")

        st.caption(f"Settings: {'Sí' if result.settings_match else 'No'}")

        if st.button("Limpiar resultado", key="clear_verification_result"):
            st.session_state.pop("verification_result", None)
            st.rerun()


def render_history_management() -> None:
    """Render the complete history management workspace."""
    page_header(
        "Gestión de Historiales",
        "Detección, backup, migración y verificación de bases de historial SQLite.",
        badge="Local · SQLite",
        badge_tone="neutral",
    )

    tab_detect, tab_backup, tab_migrate, tab_verify = st.tabs(
        ["Detectar", "Backup", "Migrar", "Verificar"]
    )

    with tab_detect:
        _render_detection_section()

    with tab_backup:
        _render_backup_section()

    with tab_migrate:
        _render_migration_section()

    with tab_verify:
        _render_verification_section()