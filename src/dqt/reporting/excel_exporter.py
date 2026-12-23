"""Excel report export with formula-injection protection."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

import pandas as pd

from ..config import REPORTS_DIR
from ..models import QualityResult, score_band
from .report_builder import (
    components_to_dataframe,
    findings_to_dataframe,
    min_max_protection_notice,
    profiles_to_dataframe,
)

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_text(value: object) -> object:
    """Prefix text that Excel could interpret as a formula."""

    if isinstance(value, str) and value[:1] in FORMULA_PREFIXES:
        return "'" + value
    return value


def _sanitize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    cleaned = frame.copy()
    cleaned.columns = [_safe_text(str(column)) for column in cleaned.columns]
    for column in cleaned.columns:
        cleaned[column] = cleaned[column].map(
            lambda value: _safe_text(value) if isinstance(value, str) else value
        )
    return cleaned


def _write_sheet(
    writer: pd.ExcelWriter,
    frame: pd.DataFrame,
    sheet_name: str,
) -> None:
    _sanitize_frame(frame).to_excel(writer, sheet_name=sheet_name, index=False)


def _summary_frame(result: QualityResult) -> pd.DataFrame:
    components = result.components
    severity_counts = {"high": 0, "medium": 0, "low": 0, "info": 0}
    category_counts: dict[str, int] = {}
    for finding in result.findings:
        severity_counts[finding.severity.value] = (
            severity_counts.get(finding.severity.value, 0) + 1
        )
        category_counts[finding.category] = category_counts.get(finding.category, 0) + 1

    rows = [
        ("Archivo", result.file_name, "Nombre del archivo analizado"),
        ("Origen", result.source_type.upper(), "csv o xlsx"),
        ("Hoja", result.sheet or "", "Hoja seleccionada (Excel)"),
        ("Generado", result.generated_at.isoformat(), "Timestamp de generación"),
        ("Filas", result.rows, "Registros analizados"),
        ("Columnas", result.columns, "Columnas analizadas"),
    ]
    protection_notice = min_max_protection_notice(result)
    if protection_notice:
        rows.append(("Protección de min/max", "Oculto", protection_notice))
    rows.extend(
        [
            ("Puntuación", f"{components.score:.4f}", "0-100, heurística de triage"),
            ("Banda", _band_label(components.score), "Etiqueta comunicativa"),
            ("N - faltantes", f"{components.missing_ratio:.8f}", "Proporción sobre celdas"),
            ("D - duplicados", f"{components.duplicate_ratio:.8f}", "Proporción sobre filas"),
            ("T - tipos inválidos", f"{components.invalid_type_ratio:.8f}", "Proporción sobre celdas"),
            ("C - formato", f"{components.consistency_ratio:.8f}", "Proporción sobre celdas"),
            ("Penalización N", f"{components.missing_penalty:.8f}", "0.40 × N"),
            ("Penalización D", f"{components.duplicate_penalty:.8f}", "0.30 × D"),
            ("Penalización T", f"{components.invalid_type_penalty:.8f}", "0.20 × T"),
            ("Penalización C", f"{components.consistency_penalty:.8f}", "0.10 × C"),
            ("Incidencias totales", len(result.findings), "Resultados de todas las reglas"),
            ("Severidad alta", severity_counts["high"], "Cantidad de hallazgos"),
            ("Severidad media", severity_counts["medium"], "Cantidad de hallazgos"),
            ("Severidad baja", severity_counts["low"], "Cantidad de hallazgos"),
            ("Severidad información", severity_counts["info"], "Cantidad de hallazgos"),
        ]
    )
    for category, count in sorted(category_counts.items()):
        rows.append((f"Categoría: {category}", count, "Cantidad de hallazgos"))

    return pd.DataFrame(rows, columns=["metodo", "valor", "detalle"])


def _band_label(score: float) -> str:
    return {
        "excellent": "Excelente",
        "good": "Bueno",
        "fair": "Regular",
        "poor": "Deficiente",
        "critical": "Crítico",
    }.get(score_band(score), score_band(score))


def to_excel_bytes(result: QualityResult) -> bytes:
    """Build an XLSX workbook in memory with three differentiated sheets."""

    summary = _summary_frame(result)
    profiles = profiles_to_dataframe(result)
    findings = findings_to_dataframe(result)

    buffer = io.BytesIO()
    try:
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            _write_sheet(writer, summary, "Resumen")
            _write_sheet(writer, profiles, "Perfilado")
            _write_sheet(writer, findings, "Incidencias")
    except Exception as exc:
        from ..errors import ExportError

        raise ExportError(f"No se pudo generar el Excel: {exc}") from exc

    return buffer.getvalue()


def build_excel_bytes(result: QualityResult) -> bytes:
    """Backward-compatible alias used by the interface."""

    return to_excel_bytes(result)


def _unique_path(directory: Path, base_name: str, suffix: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = directory / f"{base_name}_{timestamp}{suffix}"
    counter = 1
    while path.exists():
        path = directory / f"{base_name}_{timestamp}_{counter}{suffix}"
        counter += 1
    return path


def export_excel(
    result: QualityResult,
    output_dir: str | Path | None = None,
    file_name: str | None = None,
) -> Path:
    """Write an Excel report and return its path."""

    directory = Path(output_dir) if output_dir is not None else REPORTS_DIR
    stem = Path(file_name).stem if file_name else "report"
    output = _unique_path(directory, f"dqt_report_{stem}", ".xlsx")
    try:
        output.write_bytes(to_excel_bytes(result))
    except OSError as exc:
        from ..errors import ExportError

        raise ExportError(f"No se pudo escribir el reporte Excel: {exc}") from exc
    return output