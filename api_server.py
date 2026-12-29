"""FastAPI backend for the local WolfKatharsis data quality engine."""

from __future__ import annotations

import io
import json
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from dqt.application.analyze import analyze_source_with_dataset
from dqt.config import APP_NAME, APP_VERSION, MAX_FILE_BYTES
from dqt.demo_data import build_demo_dataset, demo_csv_bytes, demo_filename
from dqt.errors import DataQualityError
from dqt.incidents.logic import build_incidents
from dqt.operations.registry import list_operations
from dqt.reporting.excel_exporter import to_excel_bytes
from dqt.reporting.html_exporter import build_html
from dqt.storage.history import HistoryError, HistoryStore

app = FastAPI(title=APP_NAME, version=APP_VERSION)


@app.middleware("http")
async def _no_cache_index(request: Request, call_next: Any) -> Response:
    response = await call_next(request)
    if request.url.path in ("/", "/index.html"):
        response.headers["Cache-Control"] = "no-store, must-revalidate"
    return response

# In-memory session state (strictly local, single-user desktop tool)
_STATE: dict[str, Any] = {
    "result": None,
    "frame": None,
    "raw_frame": None,
    "demo_active": False,
    "schema_mapping": {},
    "schema_overrides": [],
    "ambiguous_columns": [],
    "analysis_revision": 0,
}


def _extract_column_samples(frame: Any, col_name: str, limit: int = 5) -> list[str]:
    """Return up to `limit` distinct non-null string samples strictly for UI display."""
    if frame is None or col_name not in frame.columns:
        return []
    seen: list[str] = []
    for val in frame[col_name].dropna().tolist():
        s = str(val).strip()
        if not s or s.lower() in {"nan", "none", "null", "n/a", "na"}:
            continue
        if s not in seen:
            seen.append(s)
        if len(seen) >= limit:
            break
    return seen


def _detect_ambiguous_columns(raw_frame: Any, schema_mapping: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Build UI-only list of ambiguous columns from schema_mapping details."""
    if raw_frame is None or not schema_mapping:
        return []
    details = schema_mapping.get("details") or schema_mapping.get("columns") or []
    ambiguous: list[dict[str, Any]] = []
    cols = [str(c) for c in raw_frame.columns]
    for item in details:
        if not isinstance(item, dict):
            continue
        reason = str(item.get("reason") or "")
        src = str(item.get("source") or item.get("column") or "")
        if not src or src not in cols:
            continue
        candidates = list(item.get("candidates") or [])
        is_ambig = bool(
            item.get("ambiguous")
            or reason in ("low_margin", "collision", "below_threshold_partial", "ambiguous")
            or (
                item.get("mapped_to") is None
                and len(candidates) >= 1
                and float(item.get("score") or 0.0) >= 0.30
            )
        )
        if not is_ambig:
            continue
        ambiguous.append(
            {
                "column_index": cols.index(src),
                "source": src,
                "reason": reason or "ambiguous",
                "candidates": candidates[:2],
                "samples": _extract_column_samples(raw_frame, src, limit=5),
            }
        )
    return ambiguous


def _serialize_result(
    result: Any,
    *,
    demo_active: bool = False,
    schema_mapping: dict[str, Any] | None = None,
) -> dict[str, Any]:
    incidents = build_incidents(result)
    comp = result.components

    findings_out = []
    for inc in incidents:
        f = inc.finding
        findings_out.append(
            {
                "id": inc.id,
                "code": f.code,
                "rule": f.rule_name,
                "category": f.category,
                "column": f.column or "(todas)",
                "severity": f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                "affected_count": int(f.affected_count),
                "description": f.description,
                "explanation": f.explanation,
                "recommendation": f.recommendation,
                "row_indices": list(f.row_indices[:50]) if f.row_indices else [],
                "rows_truncated": bool(getattr(f, "rows_truncated", False)),
                "key_columns": list(f.key_columns) if f.key_columns else [],
            }
        )

    profiles_out = []
    for p in result.column_profiles:
        profiles_out.append(
            {
                "name": p.name,
                "inferred_type": p.inferred_type,
                "row_count": int(p.row_count),
                "missing_count": int(p.missing_count),
                "missing_percent": round(float(p.missing_percent), 2),
                "unique_count": int(p.unique_count),
                "cardinality": round(float(p.cardinality), 4) if p.cardinality is not None else None,
                "min_value": None if p.min_value is None else str(p.min_value),
                "max_value": None if p.max_value is None else str(p.max_value),
                "mean": None if p.mean is None else round(float(p.mean), 4),
                "median": None if p.median is None else round(float(p.median), 4),
                "std": None if p.std is None else round(float(p.std), 4),
            }
        )

    return {
        "file_name": result.file_name,
        "source_type": result.source_type,
        "sheet": result.sheet,
        "rows": int(result.rows),
        "columns": int(result.columns),
        "generated_at": result.generated_at.isoformat(),
        "demo_active": demo_active,
        "schema_mapping": schema_mapping or {},
        "analysis_revision": int(_STATE.get("analysis_revision") or 0),
        "ambiguous_columns": list(_STATE.get("ambiguous_columns") or []),
        "schema_overrides": list(_STATE.get("schema_overrides") or []),
        "components": {
            "score": round(float(comp.score), 2),
            "missing_ratio": round(float(comp.missing_ratio), 4),
            "duplicate_ratio": round(float(comp.duplicate_ratio), 4),
            "invalid_type_ratio": round(float(comp.invalid_type_ratio), 4),
            "consistency_ratio": round(float(comp.consistency_ratio), 4),
        },
        "findings": findings_out,
        "column_profiles": profiles_out,
    }


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION}


@app.post("/api/shutdown")
def shutdown(request: Request) -> dict[str, str]:
    import os
    import threading
    from urllib.parse import urlparse

    expected = os.environ.get("WOLFKATHARSIS_SHUTDOWN_TOKEN", "")
    provided = request.headers.get("x-shutdown-token", "")
    if not expected or provided != expected:
        raise HTTPException(status_code=403, detail="Invalid or missing shutdown token.")

    origin = request.headers.get("origin")
    if origin:
        parsed_origin = urlparse(origin)
        if parsed_origin.hostname not in ("127.0.0.1", "localhost"):
            raise HTTPException(status_code=403, detail="External origin rejected.")

    host_header = request.headers.get("host", "").split(":")[0].lower()
    if host_header and host_header not in ("127.0.0.1", "localhost", "testserver"):
        raise HTTPException(status_code=403, detail="Non-local host rejected.")

    threading.Timer(0.15, lambda: os._exit(0)).start()
    return {"status": "shutting_down"}


@app.get("/api/result")
def get_result() -> dict[str, Any]:
    if _STATE["result"] is None:
        return {"has_result": False}
    return {
        "has_result": True,
        **_serialize_result(
            _STATE["result"],
            demo_active=bool(_STATE["demo_active"]),
            schema_mapping=_STATE.get("schema_mapping"),
        ),
    }


@app.post("/api/demo/{kind}")
def load_demo(kind: str) -> dict[str, Any]:
    if kind not in ("dirty", "clean"):
        raise HTTPException(status_code=400, detail="kind debe ser 'dirty' o 'clean'")
    frame = build_demo_dataset(kind)  # type: ignore[arg-type]
    file_name = demo_filename(kind, "csv")
    try:
        result, dataset = analyze_source_with_dataset(
            demo_csv_bytes(frame),
            file_name=file_name,
            source_type="csv",
        )
    except DataQualityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _STATE["result"] = result
    _STATE["frame"] = dataset.frame
    _STATE["raw_frame"] = dataset.frame.copy(deep=True)
    _STATE["demo_active"] = True
    _STATE["schema_mapping"] = dataset.schema_mapping
    _STATE["schema_overrides"] = []
    _STATE["ambiguous_columns"] = _detect_ambiguous_columns(dataset.frame, dataset.schema_mapping)
    _STATE["analysis_revision"] = int(_STATE.get("analysis_revision") or 0) + 1
    try:
        HistoryStore().record(result)
    except HistoryError:
        pass
    return {
        "has_result": True,
        **_serialize_result(
            result,
            demo_active=True,
            schema_mapping=dataset.schema_mapping,
        ),
    }


@app.post("/api/analyze")
async def analyze_upload(
    request: Request,
    file: UploadFile = File(...),
    sheet: str | None = None,
) -> dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Archivo sin nombre.")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in (".csv", ".xlsx"):
        raise HTTPException(status_code=400, detail="Solo se admiten archivos .csv o .xlsx.")
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            request_size = int(content_length)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="La cabecera Content-Length no es válida.",
            ) from exc
        if request_size > MAX_FILE_BYTES + 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail="El archivo supera el límite de tamaño permitido.",
            )
    raw = await file.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="El archivo supera el límite de tamaño permitido.",
        )
    source_type = "xlsx" if suffix == ".xlsx" else "csv"
    try:
        result, dataset = analyze_source_with_dataset(
            raw,
            file_name=file.filename,
            source_type=source_type,
            sheet_name=sheet or None,
        )
    except DataQualityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _STATE["result"] = result
    _STATE["frame"] = dataset.frame
    _STATE["raw_frame"] = dataset.frame.copy(deep=True)
    _STATE["demo_active"] = False
    _STATE["schema_mapping"] = dataset.schema_mapping
    _STATE["schema_overrides"] = []
    _STATE["ambiguous_columns"] = _detect_ambiguous_columns(dataset.frame, dataset.schema_mapping)
    _STATE["analysis_revision"] = int(_STATE.get("analysis_revision") or 0) + 1
    try:
        HistoryStore().record(result)
    except HistoryError:
        pass
    return {
        "has_result": True,
        **_serialize_result(
            result,
            demo_active=False,
            schema_mapping=dataset.schema_mapping,
        ),
    }


@app.get("/api/operations")
def get_operations() -> list[dict[str, Any]]:
    ops = []
    for spec in list_operations():
        ops.append(
            {
                "id": spec.id,
                "name": spec.name,
                "description": spec.description,
                "risk": spec.risk,
                "reversible": bool(spec.reversible),
                "recovery": spec.recovery,
            }
        )
    return ops


def _dimensions(result: Any) -> dict[str, float]:
    comp = result.components
    return {
        "completeness": round(max(0.0, 1.0 - float(comp.missing_ratio)) * 100.0, 2),
        "uniqueness": round(max(0.0, 1.0 - float(comp.duplicate_ratio)) * 100.0, 2),
        "validity": round(max(0.0, 1.0 - float(comp.invalid_type_ratio)) * 100.0, 2),
        "consistency": round(max(0.0, 1.0 - float(comp.consistency_ratio)) * 100.0, 2),
    }


@app.post("/api/analyze/resolve-schema")
def resolve_schema(payload: dict[str, Any]) -> dict[str, Any]:
    from dqt.application.analyze import analyze_dataset
    from dqt.ingestion.local_schema_mapper import FIELD_ALIASES
    from dqt.models import Dataset

    raw_frame = _STATE.get("raw_frame")
    result = _STATE.get("result")
    if raw_frame is None or result is None:
        raise HTTPException(status_code=404, detail="No hay un dataset cargado.")

    try:
        column_index = int(payload["column_index"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="column_index debe ser un entero válido.") from exc

    cols = [str(c) for c in raw_frame.columns]
    if column_index < 0 or column_index >= len(cols):
        raise HTTPException(status_code=400, detail="column_index fuera de rango.")

    source = str(payload.get("source") or "")
    if cols[column_index] != source:
        raise HTTPException(
            status_code=400,
            detail=f"source {source!r} no coincide con la columna en column_index={column_index} ({cols[column_index]!r}).",
        )

    decision = str(payload.get("decision") or "")
    allowed_fields = set(FIELD_ALIASES.keys()) | {"keep_unmapped"}
    if decision not in allowed_fields:
        raise HTTPException(
            status_code=400,
            detail=f"decision inválida: {decision!r}. Debe ser un campo canónico permitido o 'keep_unmapped'.",
        )

    override = {
        "column_index": column_index,
        "source": source,
        "decision": decision,
        "candidates": [str(c) for c in (payload.get("candidates") or [])][:5],
        "reason": str(payload.get("reason") or "manual_review"),
    }

    # Replace any prior override for the same column_index so decisions can be changed.
    overrides: list[dict[str, Any]] = [
        ov for ov in (_STATE.get("schema_overrides") or [])
        if int(ov.get("column_index", -1)) != column_index
    ]
    overrides.append(override)
    _STATE["schema_overrides"] = overrides

    # Rebuild active frame from raw_frame applying all overrides (no mutation of raw_frame).
    rename_map: dict[str, str] = {}
    for ov in overrides:
        if ov["decision"] != "keep_unmapped":
            rename_map[ov["source"]] = ov["decision"]
    rebuilt = raw_frame.copy(deep=True).rename(columns=rename_map)

    ds = Dataset(
        frame=rebuilt,
        file_name=result.file_name,
        source_type=result.source_type,
        sheet=result.sheet,
    )
    new_result = analyze_dataset(ds)
    _STATE["frame"] = rebuilt
    _STATE["result"] = new_result
    _STATE["analysis_revision"] = int(_STATE.get("analysis_revision") or 0) + 1

    return {
        "has_result": True,
        **_serialize_result(
            new_result,
            demo_active=bool(_STATE.get("demo_active")),
            schema_mapping=_STATE.get("schema_mapping"),
        ),
    }


@app.post("/api/clean/suggest")
def suggest_clean() -> dict[str, Any]:
    from dqt.cleaning import suggest_plan_from_result
    from dqt.rules.declarative import plan_with_schema

    frame = _STATE["frame"]
    result = _STATE["result"]
    if frame is None or result is None:
        raise HTTPException(status_code=404, detail="No hay un dataset cargado.")
    plan = suggest_plan_from_result(result, frame)
    plan["schema_mapping"] = _STATE.get("schema_mapping", {})
    plan["schema_overrides"] = list(_STATE.get("schema_overrides") or [])
    if result.sheet:
        plan["sheet_name"] = result.sheet
    return plan_with_schema(plan)


@app.post("/api/clean/script")
def export_clean_script(payload: dict[str, Any]) -> dict[str, str]:
    from dqt.cleaning import generate_python_script
    from dqt.rules.declarative import plan_with_schema

    result = _STATE["result"]
    file_name = result.file_name if result is not None else "input.csv"
    payload.setdefault("schema_mapping", _STATE.get("schema_mapping", {}))
    payload.setdefault("schema_overrides", list(_STATE.get("schema_overrides") or []))
    if result is not None and result.sheet:
        payload.setdefault("sheet_name", result.sheet)
    # Defensive: ensure the declarative schema is always in the plan so the
    # generated script applies range/dedup/email rules even if the client
    # (e.g. the React frontend) dropped the `declarative` key.
    if "declarative" not in payload:
        payload = plan_with_schema(payload)
    try:
        return {"script": generate_python_script(payload, input_file=file_name)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/clean/preview")
def preview_clean(payload: dict[str, Any]) -> dict[str, Any]:
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import run_plan_on_copy
    from dqt.models import Dataset
    from dqt.rules.declarative import plan_with_schema

    frame = _STATE["frame"]
    result = _STATE["result"]
    if frame is None or result is None:
        raise HTTPException(status_code=404, detail="No hay un dataset cargado.")

    if "convert_column" in payload and "convert_rules" not in payload:
        raise HTTPException(
            status_code=400,
            detail="Formato de payload antiguo ('convert_column'). Recarga el frontend (Ctrl+Shift+R) para usar 'convert_rules' multi-columna.",
        )

    # Defensive: ensure the declarative schema is always in the plan so
    # range/dedup/email rules are applied even if the client dropped `declarative`.
    if "declarative" not in payload:
        payload = plan_with_schema(payload)

    try:
        after, stats = run_plan_on_copy(frame, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    score_before = round(float(result.components.score), 2)
    dims_before = _dimensions(result)
    findings_before = len(result.findings)

    audit_cols = set(stats["columns_added"])
    eval_frame = after.drop(columns=[c for c in after.columns if c in audit_cols])

    try:
        ds = Dataset(
            frame=eval_frame,
            file_name=result.file_name,
            source_type=result.source_type,
            sheet=result.sheet,
        )
        new_result = analyze_dataset(ds)
        score_after = round(float(new_result.components.score), 2)
        dims_after = _dimensions(new_result)
        findings_after = len(new_result.findings)
        remaining_codes = [
            {
                "code": f.code,
                "column": f.column or "(todas)",
                "severity": f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                "description": f.description,
            }
            for f in new_result.findings
        ]
    except Exception:
        score_after = score_before
        dims_after = dims_before
        findings_after = findings_before
        remaining_codes = []

    return {
        "score_before": score_before,
        "score_after": score_after,
        "delta_score": round(score_after - score_before, 2),
        "dimensions_before": dims_before,
        "dimensions_after": dims_after,
        "findings_before": findings_before,
        "findings_after": findings_after,
        "findings_resolved": max(0, findings_before - findings_after),
        "remaining_findings": remaining_codes,
        "cells_changed": stats["cells_changed"],
        "rows_affected": stats["rows_affected"],
        "rows_removed": stats["rows_removed"],
        "rows_after": stats.get("rows_after"),
        "removed_row_indices": stats.get("removed_row_indices", []),
        "steps": stats.get("steps", []),
        "columns_added": stats["columns_added"],
        "columns_removed": stats["columns_removed"],
        "conversion_errors": stats["conversion_errors"][:50],
        "quarantine": stats.get("quarantine", []),
        "declarative_applied": stats.get("declarative_applied", False),
        "diff_rows": stats["diff_rows"][:50],
    }


@app.post("/api/clean/apply")
def apply_clean(payload: dict[str, Any]) -> dict[str, Any]:
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import run_plan_on_copy
    from dqt.models import Dataset
    from dqt.rules.declarative import plan_with_schema

    frame = _STATE["frame"]
    result = _STATE["result"]
    if frame is None or result is None:
        raise HTTPException(status_code=404, detail="No hay un dataset cargado.")

    score_before = round(float(result.components.score), 2)
    if "convert_column" in payload and "convert_rules" not in payload:
        raise HTTPException(
            status_code=400,
            detail="Formato de payload antiguo ('convert_column'). Recarga el frontend (Ctrl+Shift+R) para usar 'convert_rules' multi-columna.",
        )

    # Defensive: ensure the declarative schema is always in the plan.
    if "declarative" not in payload:
        payload = plan_with_schema(payload)

    try:
        after, stats = run_plan_on_copy(frame, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_cols = set(stats["columns_added"])
    eval_frame = after.drop(columns=[c for c in after.columns if c in audit_cols])
    ds = Dataset(
        frame=eval_frame,
        file_name=result.file_name,
        source_type=result.source_type,
        sheet=result.sheet,
    )
    new_result = analyze_dataset(ds)
    _STATE["frame"] = after
    _STATE["result"] = new_result
    return {
        "has_result": True,
        "score_before": score_before,
        "score_after": round(float(new_result.components.score), 2),
        "rows_affected": stats["rows_affected"],
        "rows_removed": stats["rows_removed"],
        "rows_after": stats.get("rows_after"),
        "removed_row_indices": stats.get("removed_row_indices", []),
        "steps": stats.get("steps", []),
        "conversion_errors": len(stats["conversion_errors"]),
        "quarantine": stats.get("quarantine", []),
        "declarative_applied": stats.get("declarative_applied", False),
        **_serialize_result(new_result, demo_active=bool(_STATE["demo_active"])),
    }


@app.get("/api/export/html")
def export_html() -> Response:
    result = _STATE["result"]
    if result is None:
        raise HTTPException(status_code=404, detail="No hay un análisis cargado.")
    content = build_html(result)
    return Response(
        content=content,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="dqt_report.html"'},
    )


@app.get("/api/export/excel")
def export_excel() -> Response:
    result = _STATE["result"]
    if result is None:
        raise HTTPException(status_code=404, detail="No hay un análisis cargado.")
    content = to_excel_bytes(result)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="dqt_report.xlsx"'},
    )


@app.get("/api/export/cleaned")
def export_cleaned_csv(delimiter: Literal[",", ";"] = ",") -> Response:
    import csv as _csv

    frame = _STATE["frame"]
    result = _STATE["result"]
    if frame is None or result is None:
        raise HTTPException(status_code=404, detail="No hay un dataset cargado.")
    if delimiter not in (",", ";"):
        raise HTTPException(status_code=400, detail="El delimitador CSV debe ser ',' o ';'.")
    stem = Path(result.file_name).stem
    export_frame = frame.copy(deep=True)
    for column_index in range(export_frame.shape[1]):
        export_frame.iloc[:, column_index] = export_frame.iloc[:, column_index].map(
            lambda value: (
                f"'{value}"
                if isinstance(value, str)
                and value.lstrip("\ufeff \t\r\n").startswith(("=", "+", "-", "@"))
                else value
            )
        )
    csv_bytes = export_frame.to_csv(
        index=False,
        sep=delimiter,
        quoting=_csv.QUOTE_MINIMAL,
        lineterminator="\n",
    ).encode("utf-8-sig")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="cleaned_{stem}.csv"'},
    )


@app.get("/api/history")
def get_history() -> list[dict[str, Any]]:
    try:
        store = HistoryStore()
        records = store.recent(limit=50)
    except HistoryError:
        return []
    return [
        {
            "id": r.id,
            "file_name": r.file_name,
            "source_type": r.source_type,
            "sheet": r.sheet,
            "rows": r.rows,
            "columns": r.columns,
            "score": round(float(r.score), 2),
            "issues_count": r.issues_count,
            "analyzed_at": r.analyzed_at,
        }
        for r in records
    ]


# Serve built React frontend if available (supports PyInstaller frozen mode)
import sys as _sys

_BASE_DIR = (
    Path(getattr(_sys, "_MEIPASS", Path(_sys.executable).resolve().parent))
    if getattr(_sys, "frozen", False)
    else Path(__file__).parent
)
_DIST = _BASE_DIR / "frontend" / "dist"
if _DIST.exists():
    app.mount("/", StaticFiles(directory=str(_DIST), html=True), name="frontend")
