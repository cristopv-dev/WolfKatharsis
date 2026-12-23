"""Smoke tests for the Streamlit dashboard using Streamlit's AppTest."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from dqt.application.analyze import analyze_source
from dqt.storage.history import HistoryStore

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample_data" / "clean_dataset.csv"


def _app(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("dqt.storage.history.HISTORY_DB", tmp_path / "history.db")
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()


def _go_to(at, page: str) -> None:
    radio = next(widget for widget in at.radio if widget.label == "Navegación")
    radio.set_value(page)
    at.run()
    assert not at.exception


def _click_demo(at, kind: str = "dirty") -> None:
    if kind != "dirty":
        selector = next(widget for widget in at.selectbox if widget.label == "Dataset")
        selector.set_value(kind)
        at.run()

    button = next(
        widget
        for widget in at.button
        if widget.label == "Cargar y analizar datos de prueba"
    )
    button.click().run()
    assert not at.exception


def _text(at) -> str:
    elements = []
    for collection in (
        at.markdown,
        at.title,
        at.subheader,
        at.caption,
        at.info,
        at.success,
        at.warning,
    ):
        elements.extend(element.value for element in collection)
    return "\n".join(elements)


def _by_key(widgets, key: str):
    return next(widget for widget in widgets if getattr(widget, "key", None) == key)


def _delete_flow_follows_selection(at, prefix: str, store, a_id: int, b_id: int) -> None:
    select = _by_key(at.selectbox, f"{prefix}_selected")
    select.set_value(a_id)
    at.run()
    checkbox_a = _by_key(
        at.checkbox, f"{prefix}_confirm_{a_id}"
    )
    button = _by_key(at.button, f"{prefix}_delete_button")
    assert button.disabled

    checkbox_a.set_value(True)
    at.run()
    checkbox_a = _by_key(at.checkbox, f"{prefix}_confirm_{a_id}")
    button = _by_key(at.button, f"{prefix}_delete_button")
    assert not button.disabled

    select = _by_key(at.selectbox, f"{prefix}_selected")
    select.set_value(b_id)
    at.run()
    select = _by_key(at.selectbox, f"{prefix}_selected")
    checkbox_b = _by_key(at.checkbox, f"{prefix}_confirm_{b_id}")
    button = _by_key(at.button, f"{prefix}_delete_button")
    assert checkbox_b.value is False
    assert button.disabled
    assert len(store.recent()) == 2

    checkbox_b.set_value(True)
    at.run()
    button = _by_key(at.button, f"{prefix}_delete_button")
    assert not button.disabled
    button.click().run()

    assert not at.exception
    assert [record.id for record in store.recent()] == [a_id]
    checkbox_a = _by_key(at.checkbox, f"{prefix}_confirm_{a_id}")
    button = _by_key(at.button, f"{prefix}_delete_button")
    assert checkbox_a.value is False
    assert button.disabled


def test_app_runs_on_dashboard(tmp_path: Path, monkeypatch) -> None:
    """Test that the dashboard loads without errors on first use.
    
    Uses tmp_path and monkeypatch to isolate from the real .data/history.db.
    """
    at = _app(tmp_path, monkeypatch)
    assert not at.exception
    assert "Data Quality Toolkit" in _text(at)
    assert "Sin análisis" in _text(at)


def test_app_analyze_upload_and_results(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")

    content = SAMPLE.read_bytes()
    at.file_uploader[0].set_value([("clean_dataset.csv", content, "text/csv")])
    at.run()

    run_button = next(button for button in at.button if button.label == "Ejecutar análisis")
    run_button.click().run()

    assert not at.exception
    text = _text(at)
    assert "Análisis completado" in text
    assert "Resumen del análisis" in text
    assert "Calidad por columna" in text
    assert "Incidencias detectadas" in text


def test_app_demo_dirty_shows_dashboard_charts(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _click_demo(at, "dirty")

    text = _text(at)
    assert "Quality Score" in text
    assert "Incidencias por severidad" in text
    assert "Incidencias por categoría" in text
    assert "Valores faltantes por columna" in text
    assert "Distribución de tipos de datos" in text
    assert "Componentes del Quality Score" in text
    assert "datos_sucios_sintetico_demo.csv" in text


def test_app_demo_clean_shows_dashboard(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _click_demo(at, "clean")

    text = _text(at)
    assert "Quality Score" in text
    assert "100.0/100" in text
    assert "datos_limpios_sintetico_demo.csv" in text


def test_app_incidencias_without_result_explains_next_step(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Incidencias")

    text = _text(at)
    assert "Primero ejecuta un análisis" in text
    assert "en preparación" not in text.lower()


def test_app_incidencias_clean_shows_no_incidents(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _click_demo(at, "clean")
    _go_to(at, "Incidencias")

    assert "no generó incidencias" in _text(at)
    assert len(HistoryStore().recent()) == 1


def test_app_incidencias_filters_and_state_persist(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _click_demo(at, "dirty")
    _go_to(at, "Incidencias")

    text = _text(at)
    assert "Total de incidencias" in text
    assert "Registros afectados únicos" in text

    severity = next(item for item in at.multiselect if item.label == "Severidad")
    severity.set_value(["Alta"])
    at.run()

    assert "2 de 11 incidencias" in _text(at)
    selector = next(
        item for item in at.selectbox if item.label == "Selecciona una incidencia"
    )
    selector.set_value(selector.options[0])
    at.run()

    next(
        button for button in at.button if button.label == "Marcar como revisada"
    ).click().run()
    assert "Revisada" in _text(at)

    _go_to(at, "Data Profiling")
    _go_to(at, "Incidencias")
    assert "Revisada" in _text(at)
    assert len(HistoryStore().recent()) == 1

    next(
        button for button in at.button if button.label == "Volver a pendiente"
    ).click().run()
    assert "Pendiente" in _text(at)
    assert len(HistoryStore().recent()) == 1


def test_app_switching_pages_does_not_reanalyze(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")
    at.file_uploader[0].set_value([("clean_dataset.csv", SAMPLE.read_bytes(), "text/csv")])
    at.run()

    run_button = next(button for button in at.button if button.label == "Ejecutar análisis")
    run_button.click().run()
    assert not at.exception
    assert len(HistoryStore().recent()) == 1

    _go_to(at, "Dashboard")
    _go_to(at, "Data Profiling")
    _go_to(at, "Analizar datos")

    assert len(HistoryStore().recent()) == 1
    assert "Análisis completado" in _text(at)


def test_app_incident_filters_update_the_table(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")
    at.file_uploader[0].set_value(
        [("dirty_dataset.csv", (ROOT / "sample_data/dirty_dataset.csv").read_bytes(), "text/csv")]
    )
    at.run()
    next(button for button in at.button if button.label == "Ejecutar análisis").click().run()
    assert not at.exception

    severity = next(item for item in at.multiselect if item.label == "Filtrar por severidad")
    category = next(item for item in at.multiselect if item.label == "Filtrar por categoría")
    severity.set_value(["Alta"])
    category.set_value(["Faltantes"])
    at.run()

    incidents = next(
        dataframe
        for dataframe in at.dataframe
        if "codigo" in dataframe.value.columns
    )
    assert len(incidents.value) == 1
    assert incidents.value.iloc[0]["categoria"] == "Faltantes"
    assert incidents.value.iloc[0]["severidad"] == "Alta"
    assert len(HistoryStore().recent()) == 1


def test_app_history_page_lists_and_compares(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    store = HistoryStore(tmp_path / "history.db")
    store.record(
        analyze_source(
            (ROOT / "sample_data/dirty_dataset.csv").read_bytes(),
            file_name="dirty.csv",
            source_type="csv",
        )
    )
    modified = pd.read_csv(ROOT / "sample_data/dirty_dataset.csv")
    modified.loc[modified.index[0], "city"] = "ZZZ Test"
    store.record(
        analyze_source(
            modified.to_csv(index=False).encode("utf-8"),
            file_name="dirty.csv",
            source_type="csv",
        )
    )

    _go_to(at, "Historial")
    text = _text(at)
    assert "Análisis guardados" in text
    assert "Historial" in text
    assert "Dimensiones de calidad" in text
    assert "Incidencias nuevas en B" in text
    assert "Evolución del Quality Score" in text


def test_app_history_delete_requires_confirmation(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    store = HistoryStore(tmp_path / "history.db")
    store.record(
        analyze_source(
            (ROOT / "sample_data/dirty_dataset.csv").read_bytes(),
            file_name="dirty.csv",
            source_type="csv",
        )
    )

    _go_to(at, "Historial")
    checkbox = next(
        item for item in at.checkbox
        if item.label == "Confirmo que deseo eliminar este registro histórico"
    )
    delete_button = next(
        button for button in at.button if button.label == "Eliminar registro"
    )
    assert delete_button.disabled
    checkbox.set_value(True)
    at.run()
    delete_button = next(
        button for button in at.button if button.label == "Eliminar registro"
    )
    assert not delete_button.disabled
    delete_button.click().run()
    assert not at.exception
    assert len(HistoryStore().recent()) == 0
    assert "Aún no hay análisis históricos" in _text(at)


def test_app_reportes_page_exports_with_real_result(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _click_demo(at, "dirty")
    _go_to(at, "Reportes")

    text = _text(at)
    assert "Síntesis técnica" in text
    assert any(
        "Exportar reporte HTML" in (label or "")
        for label in [getattr(btn, "label", "") for btn in at.download_button]
    )
    assert any(
        "Exportar libro Excel (.xlsx)" in (label or "")
        for label in [getattr(btn, "label", "") for btn in at.download_button]
    )
    assert any("Anexo de muestras" in (label or "") for label in [c.label for c in at.checkbox])
    assert "no muestran valores de celdas" in text or "no incluyen muestras" in text


def test_app_configuration_page_saves_session_preferences(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Configuración")

    text = _text(at)
    assert "Reglas de calidad activas" in text
    assert "Umbrales de referencia" in text
    assert any(
        button.label == "Guardar preferencias de sesión" for button in at.button
    )
    next(
        button
        for button in at.button
        if button.label == "Guardar preferencias de sesión"
    ).click().run()
    assert "Preferencias guardadas en esta sesión" in _text(at)


def test_app_history_does_not_reanalyze(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")
    at.file_uploader[0].set_value(
        [("dirty_dataset.csv", (ROOT / "sample_data/dirty_dataset.csv").read_bytes(), "text/csv")]
    )
    at.run()
    next(button for button in at.button if button.label == "Ejecutar análisis").click().run()
    assert not at.exception
    assert len(HistoryStore().recent()) == 1

    _go_to(at, "Historial")
    _go_to(at, "Analizar datos")
    assert len(HistoryStore().recent()) == 1


def test_app_history_page_cancel_keeps_records(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    store = HistoryStore(tmp_path / "history.db")
    store.record(
        analyze_source(
            SAMPLE.read_bytes(),
            file_name="clean.csv",
            source_type="csv",
        )
    )
    store.record(
        analyze_source(
            (ROOT / "sample_data/dirty_dataset.csv").read_bytes(),
            file_name="dirty.csv",
            source_type="csv",
        )
    )

    _go_to(at, "Historial")
    checkbox = next(
        item
        for item in at.checkbox
        if item.label == "Confirmo que deseo eliminar este registro histórico"
    )
    delete_button = next(
        button
        for button in at.button
        if button.label == "Eliminar registro"
    )
    assert delete_button.disabled
    assert len(store.recent()) == 2

    checkbox.set_value(False)
    at.run()
    delete_button = next(
        button
        for button in at.button
        if button.label == "Eliminar registro"
    )
    assert delete_button.disabled
    assert len(store.recent()) == 2


def test_app_excel_sheet_analysis(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")

    book = ROOT / "sample_data" / "mixed_dataset.xlsx"
    content = book.read_bytes()
    at.file_uploader[0].set_value(
        [("mixed_dataset.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]
    )
    at.run()

    sheet = next(widget for widget in at.selectbox if widget.label == "Hoja")
    sheet.set_value("Clientes")
    at.run()

    run_button = next(button for button in at.button if button.label == "Ejecutar análisis")
    run_button.click().run()

    assert not at.exception
    assert "Análisis completado" in _text(at)


def test_app_sidebar_history_delete_requires_confirmation(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    store = HistoryStore(tmp_path / "history.db")
    first = store.record(
        analyze_source(
            SAMPLE.read_bytes(),
            file_name="clean.csv",
            source_type="csv",
        )
    )
    second = store.record(
        analyze_source(
            (ROOT / "sample_data/dirty_dataset.csv").read_bytes(),
            file_name="dirty.csv",
            source_type="csv",
        )
    )
    at.run()

    assert any(
        item.label == "Confirmo que deseo eliminar este registro histórico"
        for item in at.checkbox
    )
    checkbox = next(
        item
        for item in at.checkbox
        if item.label == "Confirmo que deseo eliminar este registro histórico"
    )
    delete_button = next(
        button
        for button in at.button
        if button.label == "Eliminar registro seleccionado"
    )
    assert delete_button.disabled
    assert len(store.recent()) == 2

    checkbox.set_value(False)
    at.run()
    delete_button = next(
        button
        for button in at.button
        if button.label == "Eliminar registro seleccionado"
    )
    assert delete_button.disabled
    assert len(store.recent()) == 2

    checkbox = next(
        item
        for item in at.checkbox
        if item.label == "Confirmo que deseo eliminar este registro histórico"
    )
    checkbox.set_value(True)
    at.run()
    delete_button = next(
        button
        for button in at.button
        if button.label == "Eliminar registro seleccionado"
    )
    assert not delete_button.disabled
    delete_button.click().run()

    assert not at.exception
    assert len(store.recent()) == 1
    assert store.recent()[0].id == first


def test_app_sidebar_delete_confirmation_follows_selected_record(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    store = HistoryStore(tmp_path / "history.db")
    a = store.record(
        analyze_source(
            SAMPLE.read_bytes(),
            file_name="clean.csv",
            source_type="csv",
        )
    )
    b = store.record(
        analyze_source(
            (ROOT / "sample_data/dirty_dataset.csv").read_bytes(),
            file_name="dirty.csv",
            source_type="csv",
        )
    )
    at.run()

    _delete_flow_follows_selection(at, "sidebar_delete", store, a, b)


def test_app_history_delete_confirmation_follows_selected_record(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    store = HistoryStore(tmp_path / "history.db")
    a = store.record(
        analyze_source(
            SAMPLE.read_bytes(),
            file_name="clean.csv",
            source_type="csv",
        )
    )
    b = store.record(
        analyze_source(
            (ROOT / "sample_data/dirty_dataset.csv").read_bytes(),
            file_name="dirty.csv",
            source_type="csv",
        )
    )

    _go_to(at, "Historial")
    _delete_flow_follows_selection(at, "history_delete", store, a, b)


def test_app_history_page_prunes_expired_records(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    store = HistoryStore(tmp_path / "history.db")
    store.set_retention_days(30)
    old = replace(
        analyze_source(
            SAMPLE.read_bytes(),
            file_name="clean.csv",
            source_type="csv",
        ),
        generated_at=datetime.now(timezone.utc) - timedelta(days=31),
    )
    store.record(old)

    _go_to(at, "Historial")

    assert not at.exception
    assert store.count() == 0
    assert "Limpieza de retención" in _text(at)


def test_app_configuration_persists_retention(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Configuración")

    retention = next(
        widget
        for widget in at.selectbox
        if widget.label == "Retención de historial local"
    )
    retention.set_value("30 días")
    save = next(
        button
        for button in at.button
        if button.label == "Guardar preferencias de sesión"
    )
    save.click().run()

    assert not at.exception
    assert HistoryStore(tmp_path / "history.db").get_retention_days() == 30
    assert "La retención también se guarda localmente" in _text(at)