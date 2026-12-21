"""Smoke test for the Streamlit dashboard using Streamlit's AppTest."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample_data" / "clean_dataset.csv"


def test_app_runs_and_analyzes_clean_csv(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("dqt.storage.history.HISTORY_DB", tmp_path / "history.db")

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception
    assert any(title.value == "Data Quality Toolkit" for title in at.title)

    content = SAMPLE.read_bytes()
    at.file_uploader[0].set_value([("clean_dataset.csv", content, "text/csv")])
    at.run()

    run_button = next(button for button in at.button if button.label == "Ejecutar análisis")
    run_button.click().run()

    assert not at.exception
    metric_labels = {metric.label for metric in at.metric}
    assert {"Filas", "Columnas", "Datos faltantes", "Incidencias"} <= metric_labels
    assert len(at.dataframe) >= 2