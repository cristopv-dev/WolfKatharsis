"""Smoke tests for the Streamlit dashboard using Streamlit's AppTest."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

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


def test_app_runs_on_dashboard() -> None:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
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


def test_app_placeholder_section_is_clear(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Incidencias")

    text = _text(at)
    assert "en preparación" in text.lower()
    assert "Incidencias" in text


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