"""Automated anti-hardcoding tests for the dynamic cleaning engine."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

from dqt.application.analyze import analyze_dataset
from dqt.cleaning import generate_python_script, run_plan_on_copy, suggest_plan_from_result
from dqt.demo_data import build_demo_dataset
from dqt.models import Dataset


def _eval_without_audit_cols(df: pd.DataFrame, audit_cols: list[str], name: str):
    clean = df.drop(columns=[c for c in df.columns if c in set(audit_cols)])
    return analyze_dataset(Dataset(frame=clean, file_name=f"{name}.csv", source_type="csv", sheet=None))


def test_demo_dirty_improves_score_and_consistency() -> None:
    df = build_demo_dataset("dirty")
    before = analyze_dataset(Dataset(frame=df, file_name="dirty.csv", source_type="csv", sheet=None))
    plan = suggest_plan_from_result(before, df)
    after, stats = run_plan_on_copy(df, plan)
    after_res = _eval_without_audit_cols(after, stats["columns_added"], "dirty")

    # Consistency mask bug fixed: before consistency < 100%, after == 100%
    assert before.components.consistency_ratio > 0
    assert after_res.components.consistency_ratio == 0
    # Score improves coherently
    assert after_res.components.score > before.components.score
    # Exact duplicate removal with keep='first' removes 2 extra rows (12 -> 10)
    assert stats["rows_removed_dedup"] == 2
    assert len(after) == 10
    # standardize_case must NOT corrupt emails or short constant codes
    assert "email" not in plan["case_columns"]
    assert "country" not in plan["case_columns"]
    assert all("@" in v and v == v.lower() for v in after["email"])
    assert all(v == "ES" for v in after["country"])
    # No false missing_values alerts from audit columns
    for f in after_res.findings:
        assert f.column not in set(stats["columns_added"])


def test_synthetic_hr_domain_no_hardcoding() -> None:
    df_hr = pd.DataFrame({
        "emp_id": ["E01", "E02", "E03", "E04", "E05", "E02"],
        "full_name": [" alice smith ", "BOB JONES", "Charlie  Lee", "Dana Kim", "Evan Fox", "BOB JONES"],
        "salary_usd": ["50000", "invalid", "62000", "", "71000", "invalid"],
        "hire_date": ["15/03/2023", "2023-04-01", "02/05/2023", "", "2023-07-10", "2023-04-01"],
        "region": ["NA", "NA", "NA", "NA", "NA", "NA"],
    })
    before = analyze_dataset(Dataset(frame=df_hr, file_name="hr.csv", source_type="csv", sheet=None))
    plan = suggest_plan_from_result(before, df_hr)
    after, stats = run_plan_on_copy(df_hr, plan)
    after_res = _eval_without_audit_cols(after, stats["columns_added"], "hr")

    assert after_res.components.score > before.components.score
    assert stats["rows_removed_dedup"] == 1
    assert len(after) == 5

    # Execute generated Python script and compare actual values cell-by-cell
    with tempfile.TemporaryDirectory() as tmp:
        in_csv = Path(tmp) / "hr.csv"
        out_csv = Path(tmp) / "hr_clean.csv"
        py_file = Path(tmp) / "pipe.py"
        df_hr.to_csv(in_csv, index=False)
        py_file.write_text(generate_python_script(plan, input_file=str(in_csv)), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(py_file), str(in_csv), str(out_csv)],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "Saved" in proc.stdout
        df_script = pd.read_csv(out_csv, dtype=str, keep_default_na=False)
        df_dry = after
        assert list(df_script.columns) == list(df_dry.columns)
        assert df_script.shape == df_dry.shape
        # Exact cell-by-cell comparison (normalizing missing/null/None)
        s_vals = _norm_cells(df_script)
        d_vals = _norm_cells(df_dry)
        assert s_vals == d_vals, f"Value mismatch: {s_vals} != {d_vals}"


def test_demo_clean_suggests_empty_plan() -> None:
    df = build_demo_dataset("clean")
    before = analyze_dataset(Dataset(frame=df, file_name="clean.csv", source_type="csv", sheet=None))
    plan = suggest_plan_from_result(before, df)

    assert before.components.score == 100.0
    assert plan["operations"] == []
    assert plan["convert_rules"] == []
    assert plan["missing_rules"] == []
    assert not plan["drop_duplicates"]
    assert "no presenta anomalías" in plan["plan_summary"].lower()
    assert plan["recommendations"] == []


def test_evidence_strictness_headers_only_vs_double_spaces() -> None:
    df_headers = pd.DataFrame({
        "Nombre Cliente": ["Ana", "Luis", "Sofía"],
        "Ciudad": ["Lima", "Bogotá", "Quito"],
    })
    res_h = analyze_dataset(Dataset(frame=df_headers, file_name="clientes.csv", source_type="csv", sheet=None))
    plan_h = suggest_plan_from_result(res_h, df_headers)
    assert "normalize_columns" in plan_h["operations"]
    assert "normalize_whitespace" not in plan_h["operations"]
    assert "trim_whitespace" not in plan_h["operations"]
    skipped_ids = {s["rule_id"] for s in plan_h["skipped_rules"]}
    assert "normalize_whitespace" in skipped_ids
    assert "trim_whitespace" in skipped_ids

    df_ws = pd.DataFrame({
        "nombre_cliente": ["Ana   Pérez", "Luis  Gómez", "Sofía Díaz"],
        "ciudad": ["Lima", "Bogotá", "Quito"],
    })
    res_w = analyze_dataset(Dataset(frame=df_ws, file_name="ws.csv", source_type="csv", sheet=None))
    plan_w = suggest_plan_from_result(res_w, df_ws)
    assert "normalize_whitespace" in plan_w["operations"]
    assert "normalize_columns" not in plan_w["operations"]
    ws_rec = next(r for r in plan_w["recommendations"] if r["rule_id"] == "normalize_whitespace")
    assert "2 celdas" in ws_rec["evidence"]
    assert "nombre_cliente" in ws_rec["columns"]
    assert any("···" in s for s in ws_rec["samples"])

    # Explanations must be distinct and scoped to each dataset
    assert plan_h["plan_summary"] != plan_w["plan_summary"]
    assert "clientes.csv" in plan_h["plan_summary"]
    assert "ws.csv" in plan_w["plan_summary"]


def test_strict_dates_booleans_audit_exclusion_and_download() -> None:
    import api_server
    from dqt.cleaning import _norm_diff_str, _parse_strict_date

    # Strict date rejects invalid months/days instead of swapping
    for bad in ("2024-13-01", "31/02/2024"):
        try:
            _parse_strict_date(bad, dayfirst=True)
            raise AssertionError(f"Should have rejected {bad}")
        except ValueError:
            pass
    assert _parse_strict_date("15/03/2024", dayfirst=True) == "2024-03-15"

    # 3200 -> 3200.0 noise suppressed in diff
    assert _norm_diff_str(3200) == _norm_diff_str(3200.0) == "3200"

    # Mixed boolean column suggested as boolean (flag), excluded from standardize_case
    df = pd.DataFrame({
        "Emp ID": ["E01", "E02", "E03", "E04", "E05", "E06"],
        "Activo?": ["Sí", "No", "true", "false", "no", "quizas"],
        "Correo": ["a@x.com", "b@x.com", "", "", "e@x.com", "f@x.com"],
        "Fecha Ingreso": ["2024-01-10", "2024-13-01", "15/03/2024", "31/02/2024", "2024-05-01", "2024-06-01"],
    })
    res = analyze_dataset(Dataset(frame=df, file_name="rrhh_test.xlsx", source_type="xlsx", sheet=None))
    plan = suggest_plan_from_result(res, df)
    bool_rules = [r for r in plan["convert_rules"] if r["column"] == "Activo?"]
    assert bool_rules and bool_rules[0]["target_type"] == "boolean"
    assert "Activo?" not in plan["case_columns"]

    # Audit columns normalized with headers so post-diagnosis drops them properly
    after, stats = run_plan_on_copy(df, {
        **plan,
        "convert_rules": [
            {"column": "Activo?", "target_type": "boolean", "dayfirst": False, "on_error": "flag"},
            {"column": "Fecha Ingreso", "target_type": "datetime", "dayfirst": True, "on_error": "flag"},
        ],
        "flag_key_subsets": [["Correo"]],
    })
    for col in stats["columns_added"]:
        assert col in after.columns, f"Audit column {col} missing from after.columns"

    # NaN == NaN must NOT be flagged as duplicate key collision
    dup_flag_col = [c for c in stats["columns_added"] if c.startswith("flag_dup_")][0]
    assert not bool(after[dup_flag_col].any())

    # Cleaned CSV download endpoint returns 200 with attachment header
    api_server._STATE["frame"] = after
    api_server._STATE["result"] = res
    resp = api_server.export_cleaned_csv()
    assert resp.status_code == 200
    assert "attachment" in resp.headers.get("content-disposition", "")
    assert "cleaned_rrhh_test.csv" in resp.headers.get("content-disposition", "")
    assert len(resp.body) > 0


def test_csv_rfc4180_quoting_with_commas() -> None:
    import csv
    import io
    import api_server
    from fastapi import HTTPException

    df = pd.DataFrame({
        "employee_id": ["EMP-001", "EMP-002", "EMP-003"],
        "salary_raw": ["$2,100,000", "1.500,50", "1850000"],
        "department": ["TI", "Operaciones", "Finanzas"],
    })
    res = analyze_dataset(Dataset(frame=df, file_name="empleados.xlsx", source_type="xlsx", sheet=None))
    api_server._STATE["frame"] = df
    api_server._STATE["result"] = res
    resp = api_server.export_cleaned_csv()
    assert resp.status_code == 200
    text = resp.body.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 4  # header + 3 rows
    for row in rows:
        assert len(row) == 3, f"Broken CSV row: {row}"
    assert rows[1][1] == "$2,100,000"
    assert rows[2][1] == "1.500,50"
    assert resp.body.startswith(b"\xef\xbb\xbf")

    regional = api_server.export_cleaned_csv(delimiter=";")
    assert regional.body.startswith(b"\xef\xbb\xbf")
    regional_rows = list(csv.reader(
        io.StringIO(regional.body.decode("utf-8-sig")), delimiter=";"
    ))
    assert len(regional_rows) == 4
    assert all(len(row) == 3 for row in regional_rows)
    assert regional_rows[1][1] == "$2,100,000"
    with pytest.raises(HTTPException) as invalid_delimiter:
        api_server.export_cleaned_csv(delimiter="|")
    assert invalid_delimiter.value.status_code == 400


# ---------------------------------------------------------------------------
# DataMopa regression tests: dual-path header detection, declarative rules,
# dedup by normalized key and quarantine isolation.
# ---------------------------------------------------------------------------

import pytest

_FIXTURES = Path(__file__).parent / "fixtures"
_XLSX_RRHH = _FIXTURES / "datamopa_test_rrhh_sucia.xlsx"
_XLSX_VENTAS = _FIXTURES / "datamopa_test_ventas_sucia.xlsx"
_XLSX_RRHH_E2E = _FIXTURES / "datamopa_benchmark_rrhh_e2e_sucia.xlsx"
_CSV_RRHH = _FIXTURES / "cleaned_datamopa_test_rrhh_sucia.csv"
_CSV_VENTAS = _FIXTURES / "cleaned_datamopa_test_ventas_sucia.csv"


_MISSING_REPRS = ("", "nan", "<NA>", "None", "none", "nat")


def _norm_cells(frame):
    """Normalize a frame to a comparable string grid: missing values as ''.

    Uses ``astype(object)`` + ``where(notna)`` instead of ``fillna("").astype(str)``
    to avoid Pandas4Warning (str fill on float dtype) and to treat NaN/None/NaT
    identically on both sides of the dry-run vs .py comparison.
    """

    def _norm(v):
        if v is None:
            return ""
        try:
            if pd.isna(v):
                return ""
        except (TypeError, ValueError):
            pass
        s = str(v)
        return "" if s.lower() in _MISSING_REPRS else s

    return [
        tuple(_norm(v) for v in row)
        for row in frame.astype(object).itertuples(index=False, name=None)
    ]


def _frames_equal_after_norm(script_df, dry_df):
    """True when both frames have identical columns, shape and normalized cells."""
    if list(script_df.columns) != list(dry_df.columns):
        return False
    if script_df.shape != dry_df.shape:
        return False
    return _norm_cells(script_df) == _norm_cells(dry_df)


def _run_generated_script(plan, input_path, tmp_path, tag, delimiter=None):
    """Execute generate_python_script() end-to-end; return (exit, out_csv, quarantine_csv)."""
    import subprocess
    import sys

    py_file = Path(tmp_path) / f"{tag}_pipe.py"
    out_csv = Path(tmp_path) / f"{tag}_clean.csv"
    py_file.write_text(generate_python_script(plan, input_file=str(input_path)), encoding="utf-8")
    command = [sys.executable, str(py_file), str(input_path), str(out_csv)]
    if delimiter is not None:
        command.append(delimiter)
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=180,
    )
    q_csv = Path(tmp_path) / f"{tag}_clean_quarantine.csv"
    return proc, out_csv, q_csv


@pytest.mark.parametrize(
    "path,expected_cols,sheet,expect_rows",
    [
        (_XLSX_RRHH, ["employee_id", "full_name", "email", "salary_usd", "hire_date",
                       "department", "status", "phone", "country"], "Employees_Raw", 12),
        (_XLSX_VENTAS, ["order_id", "email", "product_sku", "gross_amount",
                         "discount_pct", "order_date", "channel", "status",
                         "shipping_city"], "Orders_Raw", 10),
    ],
)
def test_datamopa_xlsx_header_detection_no_banner_rows(path, expected_cols, sheet, expect_rows):
    """Readers must skip banner/subtitle rows and detect the real header (row 4)."""
    from dqt.ingestion import read_table

    ds = read_table(str(path), file_name=path.name)
    assert ds.sheet == sheet  # Audit_Notes ignored as the main sheet
    assert list(ds.frame.columns) == expected_cols
    # Banner/subtitle rows must be gone: header row is r04 -> data starts at r05
    assert "DATAMOPA TEST" not in ds.frame.columns[0]
    assert ds.frame.shape[1] == len(expected_cols)
    assert ds.frame.shape[0] == expect_rows  # raw rows before dedup (dedup is cleaning)


def test_datamopa_rrhh_header_not_in_data():
    """The real header must not leak into data rows (former *raw_invalid pollution)."""
    from dqt.ingestion import read_table

    ds = read_table(str(_XLSX_RRHH), file_name=_XLSX_RRHH.name)
    flat = ds.frame.astype(str).stack().unique().tolist()
    for leaked in ("employee_id", "hire_date", "Salary_Usd", "phone"):
        assert leaked not in flat


def test_datamopa_dual_path_dedup_and_quarantine(tmp_path):
    """Dry-run and generated script must agree on dedup counts and outputs."""
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import run_plan_on_copy, suggest_plan_from_result
    from dqt.ingestion import read_table
    from dqt.rules.declarative import plan_with_schema

    for tag, path, id_col, dup_id, expect_rows in (
        ("rrhh", _XLSX_RRHH, "employee_id", "EMP-003", 11),
        ("ventas", _XLSX_VENTAS, "order_id", "ORD-1003", 9),
    ):
        ds = read_table(str(path), file_name=path.name)
        # Raw duplicates must still be present before cleaning
        assert (ds.frame[id_col] == dup_id).sum() == 2
        res = analyze_dataset(ds)
        plan = plan_with_schema(suggest_plan_from_result(res, ds.frame))
        plan["schema_mapping"] = ds.schema_mapping
        after, stats = run_plan_on_copy(ds.frame, plan)
        assert stats.get("declarative_applied") is True
        assert (after[id_col] == dup_id).sum() == 1
        assert len(after) == expect_rows
        assert len(stats.get("quarantine", [])) > 0

        proc, out_csv, q_csv = _run_generated_script(plan, path, tmp_path, tag)
        assert proc.returncode == 0, proc.stderr[-500:]
        assert out_csv.exists()
        assert q_csv.exists(), "quarantine file should exist when entries > 0"
        script_df = pd.read_csv(out_csv, dtype=str, keep_default_na=False)
        assert _frames_equal_after_norm(script_df, after), (
            "dry-run y .py divergen: columnas/shape/celdas no coinciden"
        )
        assert (script_df[id_col] == dup_id).sum() == 1


def test_datamopa_catalog_and_range_rules(tmp_path):
    """Declarative schema: catalogs normalize tokens; ranges quarantine negatives."""
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import run_plan_on_copy, suggest_plan_from_result
    from dqt.ingestion import read_table
    from dqt.rules.declarative import plan_with_schema

    ds = read_table(str(_XLSX_RRHH), file_name=_XLSX_RRHH.name)
    res = analyze_dataset(ds)
    plan = plan_with_schema(suggest_plan_from_result(res, ds.frame))
    after, stats = run_plan_on_copy(ds.frame, plan)

    # Catalog: country CL -> Chile, status ACTIVO -> Active, department eng -> Engineering
    countries = {
        c for (c,) in _norm_cells(after[["country"]]) if c
    }
    assert "Chile" in countries and "CL" not in countries
    statuses = {str(v).strip().lower() for v in after["status"].dropna()}
    assert "activo" in statuses or "active" in statuses
    depts = {str(v).strip().lower() for v in after["department"].dropna()}
    assert "eng" not in depts

    # Range rule: salary_usd <= 0 must be quarantined (raw -1200)
    neg = [q for q in stats.get("quarantine", []) if q["rule"] == "range:out" and "-1200" in q["value"]]
    assert neg, "negative salary should be in quarantine"


def test_datamopa_email_validator(tmp_path):
    """Emails with @@ or missing TLD must be quarantined by the schema."""
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import run_plan_on_copy, suggest_plan_from_result
    from dqt.ingestion import read_table
    from dqt.rules.declarative import plan_with_schema

    ds = read_table(str(_XLSX_RRHH), file_name=_XLSX_RRHH.name)
    res = analyze_dataset(ds)
    plan = plan_with_schema(suggest_plan_from_result(res, ds.frame))
    after, stats = run_plan_on_copy(ds.frame, plan)
    emails = [q for q in stats.get("quarantine", []) if q["rule"] == "format:email"]
    assert emails, "invalid emails must be quarantined"
    assert any("diego.rojas@@" in q["value"] for q in emails)
    assert any("CARLOS.LOPEZ@empresa" in q["value"] for q in emails)


def test_datamopa_missing_tokens_are_missing():
    """N/A, NULL, Null must count as missing in the readers' and rules' view."""
    from dqt.cleaning import _is_missing_value
    from dqt.rules.declarative import is_missing_value

    for token in ("N/A", "NA", "NULL", "Null", "NONE", "NAN", "TBD", "-"):
        assert is_missing_value(token), f"{token!r} should be missing"
    assert _is_missing_value("N/A") is True
    assert _is_missing_value("-1200") is False  # negative number is not missing
    assert _is_missing_value(0) is False


def test_detect_header_row_adversarial_cases():
    """Header detection must not mistake notes/prose for headers (bug P0.4.8)."""
    from dqt.ingestion.layout import detect_header_row

    cases = [
        # (rows, expected_header_index, label)
        ([[None, "nombre", None], [1, "Ana", 2]], 0, "sparse header in col 1"),
        ([["Nota: valores en USD", None, None], [1, "x", 2], [3, "y", 4]], 1, "note with ':' in A1"),
        ([["Valores en USD", None, None], [1, "x", 2]], 1, "short prose in A1"),
        ([["Nota", None, None], [None, None, None], [1, "x", 2]], 2, "note separated by blank"),
        ([["a", "b"], [1, 2], [3, 4], [None, None], ["c", "d"], [5, 6]], 0, "stacked tables, take first header"),
        ([["id", None, None, None], [1, 2, 3, 4]], 0, "single named column in A1"),
        ([[None, "Full Name", None], [1, "Ana", 2]], 0, "multi-word header in col 1"),
        ([["Full Name", None, None], [1, "Ana", 2]], 1, "multi-word prose-like in A1 is not a header"),
    ]
    for rows, expected, label in cases:
        assert detect_header_row(rows) == expected, label


def test_dedup_normalize_casefold_vs_none():
    """dedup.normalize: casefold collapses ORD-1002/ord-1002; none keeps both."""
    import subprocess
    import sys

    import pandas as pd

    from dqt.rules.declarative import apply_rules, load_rules_schema, rules_runtime_source

    frame = pd.DataFrame(
        {"order_id": ["ORD-1001", "ord-1002", "ORD-1002", "ORD-1003"], "v": [1, 2, 3, 4]}
    )
    for normalize, expect_rows in (("casefold", 3), ("none", 4)):
        schema = load_rules_schema()
        schema["rules"]["dedup"]["normalize"] = normalize
        out, _q = apply_rules(frame, schema)
        assert len(out) == expect_rows, f"{normalize}: {len(out)} != {expect_rows}"

        # Embedded runtime must produce the same result as the imported one.
        src = (
            "from typing import Any, Literal\n"
            "import pandas as pd\n"
            + rules_runtime_source()
            + f"\nschema = {schema!r}\n"
            'frame = pd.DataFrame({"order_id": ["ORD-1001", "ord-1002", "ORD-1002", "ORD-1003"], "v": [1,2,3,4]})\n'
            "out, _q = apply_rules(frame, schema)\n"
            "print(len(out))\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", src], capture_output=True, text=True, timeout=120
        )
        assert proc.returncode == 0, proc.stderr[-500:]
        assert int(proc.stdout.strip()) == expect_rows, f"embedded {normalize} diverged"


def test_numeric_conversion_locale_aware_dry_run_and_script() -> None:
    """Multi-locale amounts, including repeated decimal commas, parse in both paths."""

    import json
    import textwrap

    df = pd.DataFrame({
        "id": ["A1", "A2", "A3", "A4", "A5"],
        "ltv_usd": ["$4,800.00", "4.800,00", "12,350,50", "2.500,75", "N/A"],
        "v": [1, 2, 3, 4, 5],
    })
    plan = {
        "convert_rules": [
            {"column": "ltv_usd", "target_type": "numeric", "on_error": "flag"},
        ],
        "drop_duplicates": False,
        "flag_key_subsets": [],
        "missing_rules": [],
        "declarative": {
            "rules": {
                "catalogs": {},
                "formats": {"ltv_usd": {"type": "numeric"}},
                "ranges": {},
                "dedup": {"enabled": False, "key_columns": [], "keep": "first", "normalize": "casefold"},
            }
        },
    }

    # Dry-run
    after, _stats = run_plan_on_copy(df, plan)
    assert after["ltv_usd"].tolist()[:4] == [4800.0, 4800.0, 12350.5, 2500.75], after["ltv_usd"].tolist()
    # 'N/A' is missing → stays None, NOT flagged raw_invalid
    assert "ltv_usd_raw_invalid" not in after.columns or after["ltv_usd_raw_invalid"].isna().all()

    # Generated script — same numbers
    with tempfile.TemporaryDirectory() as tmp:
        in_csv = Path(tmp) / "money.csv"
        out_csv = Path(tmp) / "money_clean.csv"
        py_file = Path(tmp) / "pipe.py"
        df.to_csv(in_csv, index=False)
        py_file.write_text(generate_python_script(plan, input_file=str(in_csv)), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(py_file), str(in_csv), str(out_csv)],
            capture_output=True, text=True, timeout=120, check=True,
        )
        res = pd.read_csv(out_csv)
        got = [float(v) for v in res["ltv_usd"].tolist()[:4] if str(v) != "nan"]
        assert got == [4800.0, 4800.0, 12350.5, 2500.75], (got, proc.stdout, proc.stderr)


def test_dedup_key_columns_schema_covers_new_benchmark_ids() -> None:
    """dedup key_columns in schema.json must cover emp_id/sku/invoice_id/
    shipment_id/lead_id (not only the old employee_id/order_id), so the
    casefold duplicate collapses in all six DataMopa datasets."""

    from dqt.rules.declarative import apply_rules, load_rules_schema

    schema = load_rules_schema()
    keys = set(schema["rules"]["dedup"]["key_columns"])
    for k in ("emp_id", "order_id", "sku", "invoice_id", "shipment_id", "lead_id"):
        assert k in keys, f"dedup key {k} missing from schema.json"

    # end-to-end: emp_id EMP-003/emp-003 collapses (RRHH benchmark)
    df = pd.DataFrame({
        "emp_id": ["EMP-003", "emp-003", "EMP-004"],
        "v": [1, 2, 3],
    })
    out, _q = apply_rules(df, schema)
    assert len(out) == 2, out["emp_id"].tolist()


def test_currency_catalog_and_new_ranges_in_schema() -> None:
    """schema.json v1.3: currency catalog + ranges for gross_amount/ltv_usd/
    weight_kg/qty/packages/amount_usd; sales negatives are review warnings."""

    from dqt.rules.declarative import apply_rules, load_rules_schema

    schema = load_rules_schema()
    catalogs = schema["rules"]["catalogs"]
    assert "currency" in catalogs and "segment" in catalogs
    for col in ("gross_amount", "ltv_usd", "weight_kg", "qty", "packages", "amount_usd"):
        assert col in schema["rules"]["ranges"], col

    df = pd.DataFrame({
        "invoice_id": ["FAC-1", "FAC-2"],
        "currency": ["Clp", "usd"],
        "gross_amount": ["1,450,000", "-300.00"],
    })
    out, q = apply_rules(df, schema)
    cur = out["currency"].tolist()
    assert cur == ["CLP", "USD"], cur
    assert any(
        e.get("rule") == "range:out"
        and e.get("column") == "gross_amount"
        and e.get("severity") == "warning"
        for e in q
    ), q


def test_sales_negative_ranges_are_reviewable_not_extractable_format_errors() -> None:
    from dqt.cleaning import suggest_plan_from_result
    from dqt.models import Dataset
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "invoice_id": ["CREDIT-1", "BAD-2", "SALE-3"],
        "gross_amount": ["-300.00", "not-a-number", "100.00"],
        "qty": ["-2", "1", "3"],
    })
    schema = load_rules_schema()

    output, quarantine = apply_rules(frame, schema, quarantine_mode="extract")

    assert output["invoice_id"].tolist() == ["CREDIT-1", "SALE-3"]
    assert output["gross_amount"].tolist() == [-300.0, 100.0]
    assert any(
        entry["row"] == 0
        and entry["column"] == "gross_amount"
        and entry["rule"] == "range:out"
        and entry["severity"] == "warning"
        for entry in quarantine
    ), quarantine
    assert any(
        entry["row"] == 0
        and entry["column"] == "qty"
        and entry["rule"] == "range:out"
        and entry["severity"] == "warning"
        for entry in quarantine
    ), quarantine
    assert any(
        entry["row"] == 1
        and entry["column"] == "gross_amount"
        and entry["rule"] == "range:parse"
        and entry["severity"] == "error"
        for entry in quarantine
    ), quarantine

    result = analyze_dataset(
        Dataset(frame=frame, file_name="sales.csv", source_type="csv", sheet=None)
    )
    plan = suggest_plan_from_result(result, frame)
    recommendations = {
        item["rule_id"]: item for item in plan["recommendations"]
    }
    for column in ("gross_amount", "qty"):
        recommendation = recommendations[f"range_out:{column}"]
        assert recommendation["severity"] == "warning"
        assert "revisión de negocio" in recommendation["why"].lower()


def test_edge_cases_workbook_plan_matches_generated_script(tmp_path) -> None:
    from openpyxl import Workbook

    from dqt.ingestion import read_table
    from dqt.rules.declarative import apply_rules, plan_with_schema

    workbook_path = tmp_path / "edge_cases.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "edge_cases"
    sheet.merge_cells("A1:G1")
    sheet["A1"] = "Pruebas difíciles de ventas"
    sheet["A2"] = "Encabezados desplazados, Unicode y montos mixtos"
    sheet.append([])
    sheet.append([
        "case_id",
        "gross_amount",
        "qty",
        "currency",
        "created_at",
        "full_name",
        "notes",
    ])
    sheet.append([
        "E1", "$4,800.00", "-15.0", "USD", "2026-02-30", "Ｍａｒíａ ✨", "emoji 🍎, comma",
    ])
    sheet.append([
        "E2", "4.800,00", "0.0", "CLP", "12/04/2025", "Ana 🧭", "nota",
    ])
    sheet.append([
        "E3", "12,350,50", "2.50", "CLP", "2025-04-12", "José", "texto",
    ])
    sheet.append([
        "E4", "CLP 89.990", "4", "EUR", "2025.04.12", "Zoë", "fin",
    ])
    workbook.save(workbook_path)
    workbook.close()

    dataset = read_table(str(workbook_path), file_name=workbook_path.name)
    assert dataset.sheet == "edge_cases"
    assert dataset.excel_structure.merged_range_count == 1
    assert dataset.frame["case_id"].tolist() == ["E1", "E2", "E3", "E4"]

    result = analyze_dataset(dataset)
    plan = plan_with_schema(suggest_plan_from_result(result, dataset.frame))
    plan["sheet_name"] = dataset.sheet
    after, _stats = run_plan_on_copy(dataset.frame, plan)
    rules_output, rules_quarantine = apply_rules(
        dataset.frame, plan["declarative"]
    )

    assert after["gross_amount"].tolist() == [4800.0, 4800.0, 12350.5, 89990.0]
    assert after["qty"].tolist() == [-15.0, 0.0, 2.5, 4.0]
    assert after["full_name"].tolist()[1] == "Ana 🧭"
    assert rules_output["gross_amount"].tolist() == after["gross_amount"].tolist()
    assert rules_output["qty"].tolist() == after["qty"].tolist()
    def warning_signature(entries):
        return sorted(
            (entry["row"], entry["column"], entry["rule"], entry["severity"])
            for entry in entries
            if entry["rule"] == "range:out"
        )

    assert warning_signature(rules_quarantine) == warning_signature(
        _stats["quarantine"]
    )

    proc, out_csv, _quarantine_csv = _run_generated_script(
        plan, workbook_path, tmp_path, "edge_cases"
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    script_frame = pd.read_csv(out_csv, dtype=str, keep_default_na=False)
    assert _frames_equal_after_norm(script_frame, after)


# ---------------------------------------------------------------------------
# E2E tests: RRHH E2E fixture with schema-driven plan generation
# (bugs: standardize_case contradiction, missing email/range/dedup detection)
# ---------------------------------------------------------------------------

def test_standardize_case_does_not_corrupt_numeric_columns() -> None:
    """BUG fix: FORMAT_INCONSISTENCIES on salary_usd (numeros only) must NOT
    put it in case_cols. The explanation text always mentions 'mayúsculas/minúsculas'
    but the description correctly says '(numeros)' — only 'mayusculas' in description
    should trigger case_cols membership."""
    from dqt.ingestion import read_table
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import suggest_plan_from_result

    ds = read_table(
        str(_XLSX_RRHH_E2E), file_name=_XLSX_RRHH_E2E.name,
    )
    result = analyze_dataset(ds)
    plan = suggest_plan_from_result(result, ds.frame)
    case_cols = plan.get("case_columns", [])
    # salary_usd has FORMAT_INCONSISTENCIES with 'numeros' masks only
    # → must NOT appear in case_columns
    assert "salary_usd" not in case_cols, (
        f"salary_usd should not be in case_columns; got: {case_cols}"
    )
    # department has 'mayusculas' inconsistency (eng/Engineering)
    # → SHOULD appear in case_columns
    assert "department" in case_cols, f"department should be in case_columns; got: {case_cols}"
    # emp_id has case variants (EMP-003 / emp-003)
    # → SHOULD appear in case_columns
    assert "emp_id" in case_cols, f"emp_id should be in case_columns; got: {case_cols}"
    # The recommendation evidence must NOT say "0 grupos con variantes en salary_usd"
    std_rec = next(
        (r for r in plan["recommendations"] if r["rule_id"] == "standardize_case"), None
    )
    assert std_rec is not None
    assert "salary_usd" not in std_rec["evidence"], (
        f"standardize_case evidence must not mention salary_usd: {std_rec['evidence']}"
    )


def test_schema_rules_applied_surfaced_in_plan() -> None:
    """BUG fix: schema-driven rules (dedup, ranges, formats) must be visible
    in the plan output as 'schema_rules_applied', not buried in omitted_rules."""
    from dqt.ingestion import read_table
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import suggest_plan_from_result

    ds = read_table(str(_XLSX_RRHH_E2E), file_name=_XLSX_RRHH_E2E.name)
    result = analyze_dataset(ds)
    plan = suggest_plan_from_result(result, ds.frame)

    applied = plan.get("schema_rules_applied", [])
    applied_rules = {s["rule"] for s in applied}

    # Dedup by emp_id (casefold duplicate EMP-003/emp-003)
    assert any(r.startswith("dedup:emp_id") for r in applied_rules), (
        f"dedup:emp_id should be in schema_rules_applied; got: {applied_rules}"
    )

    # Range: salary_usd min=0, -500 in E2E fixture
    assert any(r.startswith("range:salary_usd") for r in applied_rules), (
        f"range:salary_usd should be in schema_rules_applied; got: {applied_rules}"
    )

    # Formats: email inválidos
    assert any(r.startswith("format:email") for r in applied_rules), (
        f"format:email should be in schema_rules_applied; got: {applied_rules}"
    )

    # All entries must reference schema.json as source
    for s in applied:
        assert s["source"] == "schema.json", s


def test_schema_driven_dedup_email_range_e2e(tmp_path) -> None:
    """E2E: RRHH E2E fixture — dedup by emp_id, email validation, range check.
    Verifies dry-run vs script parity with schema-driven rules."""
    from dqt.ingestion import read_table
    from dqt.application.analyze import analyze_dataset
    from dqt.cleaning import suggest_plan_from_result, run_plan_on_copy
    from dqt.rules.declarative import plan_with_schema

    ds = read_table(str(_XLSX_RRHH_E2E), file_name=_XLSX_RRHH_E2E.name)
    result = analyze_dataset(ds)
    plan_base = suggest_plan_from_result(result, ds.frame)
    plan_full = plan_with_schema(plan_base)

    # --- Dedup: emp-003 must collapse (casefold, keep=first) ---
    after, stats = run_plan_on_copy(ds.frame, plan_full)
    emp_rows = [v for v in after["emp_id"].dropna() if str(v).upper() == "EMP-003"]
    assert len(emp_rows) == 1, f"EMP-003 should have 1 row after dedup; got {len(emp_rows)}"
    assert stats.get("declarative_applied") is True

    # --- Range: salary_usd -500 must be in quarantine ---
    q = stats.get("quarantine", [])
    neg = [e for e in q if e["rule"] == "range:out" and e["column"] == "salary_usd"]
    assert neg, f"salary_usd -500 must be quarantined; got: {q}"
    assert any("-500" in e["value"] for e in neg), neg

    # --- Email: invalid emails must be in quarantine ---
    email_q = [e for e in q if e["rule"] == "format:email"]
    assert email_q, f"invalid emails must be quarantined; got: {q}"
    all_email_vals = {e["value"] for e in email_q}
    assert any("@@" in v or "empresa" == v.split("@")[-1] for v in all_email_vals), (
        f"invalid email (e.g. luis.soto@@empresa.cl) must be quarantined; got: {all_email_vals}"
    )

    # --- Script parity (dry-run == .py output) ---
    proc, out_csv, q_csv = _run_generated_script(plan_full, _XLSX_RRHH_E2E, tmp_path, "rrhh_e2e")
    assert proc.returncode == 0, proc.stderr[-500:]
    script_df = pd.read_csv(out_csv, dtype=str, keep_default_na=False)
    assert _frames_equal_after_norm(script_df, after), (
        "dry-run and .py diverge on RRHH E2E fixture"
    )
    assert (script_df["emp_id"].str.upper() == "EMP-003").sum() == 1


def test_quarantine_mode_extract() -> None:
    """quarantine_mode='extract' removes rows with format/range errors from main output."""
    from dqt.rules.declarative import apply_rules, load_rules_schema

    schema = load_rules_schema()
    df = pd.DataFrame({
        "invoice_id": ["FAC-1", "FAC-2", "FAC-3"],
        "email": ["valid@test.com", "invalid@@test.com", "other@test.com"],
        "gross_amount": ["1000", "-500", "2000"],
    })
    # Default mode ("audit"): rows kept
    out_audit, q_audit = apply_rules(df, schema, quarantine_mode="audit")
    assert len(out_audit) == 3

    # Extract mode ("extract"): row 1 (invalid email, negative gross_amount) removed
    out_extract, q_extract = apply_rules(df, schema, quarantine_mode="extract")
    assert len(out_extract) == 2
    assert "FAC-2" not in out_extract["invoice_id"].values


def test_literal_missing_sentinels_survive_case_normalization_until_missing_handling() -> None:
    df = pd.DataFrame({"qty": ["NULL", "N/A", "TBD", "1"]})
    plan = {
        "operations": ["standardize_case"],
        "case_mode": "title",
        "case_columns": ["qty"],
        "convert_rules": [{"column": "qty", "target_type": "numeric", "on_error": "flag"}],
    }

    after, stats = run_plan_on_copy(df, plan)

    assert after["qty"].iloc[:3].isna().all()
    assert after["qty"].iloc[3] == 1
    assert stats["conversion_errors"] == []
    assert "qty_raw_invalid" not in after.columns


def test_sentinels_are_cleared_before_case_and_missing_indicators_stay_true(tmp_path) -> None:
    from dqt.rules.declarative import load_rules_schema

    df = pd.DataFrame({
        "segment": ["TBD", "enterprise"],
        "country": ["N/A", "Chile"],
        "channel": ["Tbd", "web"],
        "currency": ["Null", "CLP"],
        "phone": ["NULL", "+56 9 1234 5678"],
        "full_name": ["N/A", "Ana Pérez"],
        "notes": ["TBD", "una nota"],
    })
    plan = {
        "operations": ["standardize_case"],
        "case_mode": "title",
        "case_columns": list(df.columns),
        "missing_rules": [
            {"column": col, "strategy": "indicator"}
            for col in ("channel", "currency", "segment")
        ],
        "declarative": load_rules_schema(),
    }

    after, _stats = run_plan_on_copy(df, plan)

    for column in df.columns:
        assert pd.isna(after[column].iloc[0]), column
    for column in ("channel", "currency", "segment"):
        assert bool(after[f"{column}_is_missing"].iloc[0])
        assert not bool(after[f"{column}_is_missing"].iloc[1])
    assert after["full_name"].iloc[1] == "Ana Pérez"

    input_path = tmp_path / "sentinels.csv"
    df.to_csv(input_path, index=False)
    proc, output_path, _quarantine_path = _run_generated_script(
        plan, input_path, tmp_path, "sentinel_cleanup"
    )
    assert proc.returncode == 0, proc.stderr
    generated = pd.read_csv(output_path, dtype=str, keep_default_na=False)
    assert _frames_equal_after_norm(generated, after)


def test_gross_amount_and_qty_conversion_reconciles_locales_and_flags_only_invalid_values() -> None:
    from dqt.rules.declarative import load_rules_schema, parse_money

    assert parse_money("BAD 123") is None
    assert parse_money("ARS 1.234,50") == 1234.5
    assert parse_money("4,800.00 COP") == 4800.0
    assert parse_money("COP 4.200.000") == 4200000.0
    assert parse_money("4.200.000 COP") == 4200000.0
    assert parse_money("BRL 3.450,90") == 3450.9
    assert parse_money("MXN-250.75") == -250.75
    assert parse_money("89.990 BRL") == 89990.0

    df = pd.DataFrame({
        "gross_amount": [
            "$1,234.50", "1.234,50", "12,350,50", "USD 2,950.25",
            "CLP 52.800", "-300.00", "broken", "N/A",
        ],
        "qty": ["1,234", "1.234", "4,0", "-2", "broken", "TBD", "0", "1"],
    })
    plan = {
        "convert_rules": [
            {"column": "gross_amount", "target_type": "numeric", "on_error": "flag"},
            {"column": "qty", "target_type": "numeric", "on_error": "flag"},
        ],
        "declarative": load_rules_schema(),
    }

    after, stats = run_plan_on_copy(df, plan)

    assert after["gross_amount"].iloc[:6].tolist() == [
        1234.5, 1234.5, 12350.5, 2950.25, 52800.0, -300.0,
    ]
    assert after["qty"].iloc[:4].tolist() == [1234.0, 1234.0, 4.0, -2.0]
    assert after["gross_amount"].iloc[:6].sum() == 70269.75
    assert after["qty"].iloc[:4].sum() == 2470.0
    assert after["gross_amount_raw_invalid"].iloc[6] == "broken"
    assert after["qty_raw_invalid"].iloc[4] == "broken"
    assert pd.isna(after["gross_amount_raw_invalid"].iloc[7])
    assert pd.isna(after["qty_raw_invalid"].iloc[5])
    assert {
        (entry["column"], entry["value"])
        for entry in stats["quarantine"]
        if entry["rule"] == "range:out"
    } == {("gross_amount", "-300.0"), ("qty", "-2.0")}


def test_iso_currency_codes_stay_uppercase_in_rules_and_generated_script(
    tmp_path: Path,
) -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({"currency": ["Brl", "brl", "Cop", "cop"]})
    normalized, _quarantine = apply_rules(frame, load_rules_schema())
    assert normalized["currency"].tolist() == ["BRL", "BRL", "COP", "COP"]

    plan = {
        "operations": ["standardize_case"],
        "case_mode": "title",
        "case_columns": ["currency"],
    }
    after, _stats = run_plan_on_copy(frame, plan)
    assert after["currency"].tolist() == ["BRL", "BRL", "COP", "COP"]

    source = tmp_path / "currency.csv"
    frame.to_csv(source, index=False)
    process, output_path, _quarantine_path = _run_generated_script(
        plan,
        source,
        tmp_path,
        "currency_case",
    )
    assert process.returncode == 0, process.stderr
    generated = pd.read_csv(output_path, dtype=str, keep_default_na=False)
    assert generated["currency"].tolist() == after["currency"].tolist()


def test_generated_script_parses_cop_and_brl_amounts(tmp_path: Path) -> None:
    from dqt.rules.declarative import load_rules_schema

    frame = pd.DataFrame({
        "gross_amount": ["COP 4.200.000", "4.200.000 COP", "BRL 3.450,90"],
        "currency": ["COP", "COP", "BRL"],
    })
    plan = {
        "convert_rules": [
            {"column": "gross_amount", "target_type": "numeric", "on_error": "flag"},
        ],
        "declarative": load_rules_schema(),
    }

    after, _stats = run_plan_on_copy(frame, plan)

    assert after["gross_amount"].tolist() == [4200000.0, 4200000.0, 3450.9]

    source = tmp_path / "amounts.csv"
    frame.to_csv(source, index=False)
    process, output_path, _quarantine_path = _run_generated_script(
        plan,
        source,
        tmp_path,
        "currency_amounts",
    )
    assert process.returncode == 0, process.stderr
    generated = pd.read_csv(output_path)
    assert generated["gross_amount"].tolist() == [4200000.0, 4200000.0, 3450.9]


def test_missing_datetime_values_do_not_create_raw_invalid_flags() -> None:
    df = pd.DataFrame({
        "created_at": ["", pd.NaT, "N/A", "2025-03-01", "2025-02-30"],
        "order_date": [pd.NaT, "", "TBD", "2025-04-12", "2025-02-30"],
    })
    plan = {
        "convert_rules": [
            {"column": "created_at", "target_type": "datetime", "dayfirst": False, "on_error": "flag"},
            {"column": "order_date", "target_type": "datetime", "dayfirst": False, "on_error": "flag"},
        ],
    }

    after, _stats = run_plan_on_copy(df, plan)

    for column in ("created_at", "order_date"):
        assert after[column].iloc[:3].isna().all()
        assert after[f"{column}_raw_invalid"].iloc[:4].isna().all()
        assert after[f"{column}_raw_invalid"].iloc[4] == "2025-02-30"
    assert [(error["column"], error["row"]) for error in _stats["conversion_errors"]] == [
        ("created_at", 4), ("order_date", 4),
    ]


def test_generated_script_matches_dry_run_for_numeric_dates_and_declarative_runtime(tmp_path) -> None:
    from dqt.rules.declarative import load_rules_schema

    df = pd.DataFrame({
        "gross_amount": ["$1,234.50", "1.234,50", "12,350,50", "USD 2,950.25", "broken", "N/A"],
        "qty": ["1,234", "1.234", "4,0", "-2", "broken", "TBD"],
        "created_at": ["", "N/A", "2025-04-12", "2025-02-30", "", "2025.04.12"],
        "order_date": ["TBD", "", "2025-04-12", "2025-02-30", "", "2025.04.12"],
    })
    plan = {
        "convert_rules": [
            {"column": "gross_amount", "target_type": "numeric", "on_error": "flag"},
            {"column": "qty", "target_type": "numeric", "on_error": "flag"},
            {"column": "created_at", "target_type": "datetime", "dayfirst": False, "on_error": "flag"},
            {"column": "order_date", "target_type": "datetime", "dayfirst": False, "on_error": "flag"},
        ],
        "declarative": load_rules_schema(),
    }
    dry_run, _stats = run_plan_on_copy(df, plan)
    assert dry_run["gross_amount"].iloc[:4].tolist() == [
        1234.5, 1234.5, 12350.5, 2950.25,
    ]
    assert dry_run["qty"].iloc[:4].tolist() == [1234.0, 1234.0, 4.0, -2.0]
    input_path = tmp_path / "input.csv"
    df.to_csv(input_path, index=False)

    proc, output_path, quarantine_path = _run_generated_script(
        plan, input_path, tmp_path, "locale_date_runtime", delimiter=";"
    )

    assert proc.returncode == 0, proc.stderr
    assert output_path.read_bytes().startswith(b"\xef\xbb\xbf")
    generated = pd.read_csv(output_path, sep=";", dtype=str, keep_default_na=False)
    assert _frames_equal_after_norm(generated, dry_run)
    assert quarantine_path.exists()
    assert quarantine_path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert len(pd.read_csv(quarantine_path, sep=";")) > 0


def test_currency_outlier_recommendations_use_currency_specific_samples() -> None:
    frame = pd.DataFrame({
        "currency": ["CLP"] * 8 + ["USD"] * 8,
        "gross_amount": [
            "100000", "110000", "120000", "130000",
            "140000", "150000", "160000", "9999999.99",
            "10", "11", "12", "13", "14", "15", "16", "20",
        ],
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="currency_outliers.csv", source_type="csv", sheet=None)
    )

    plan = suggest_plan_from_result(result, frame)
    recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "currency_outliers:gross_amount"
    )

    assert recommendation["severity"] == "warning"
    assert any("CLP" in sample and "9999999.99" in sample for sample in recommendation["samples"])
    assert not any("USD" in sample and "20" in sample for sample in recommendation["samples"])
    assert "empíricos por moneda" in recommendation["why"].lower()
    assert "límite comercial" in recommendation["caution"].lower()


def test_currency_outlier_relative_floor_does_not_flag_normal_mxn_amount() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "currency": ["MXN"] * 9,
        "gross_amount": [
            100000, 110000, 120000, 130000, 140000, 150000, 160000,
            245800, 9999999.99,
        ],
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="mxn_outliers.csv", source_type="csv", sheet=None)
    )
    plan = suggest_plan_from_result(result, frame)
    recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "currency_outliers:gross_amount"
    )
    output, _quarantine = apply_rules(frame, load_rules_schema())

    assert output["gross_amount_is_currency_outlier"].tolist() == [
        False, False, False, False, False, False, False, False, True,
    ]
    assert any("9999999.99" in sample for sample in recommendation["samples"])
    assert not any("245800" in sample for sample in recommendation["samples"])


def test_currency_outliers_detect_repeated_usd_spike_without_cross_currency_pollution() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "currency": (
            ["USD"] * 20 + ["ARS"] * 8 + ["MXN"] * 8 + ["COP"] * 8
        ),
        "gross_amount": (
            [str(value) for value in range(100, 900, 100)]
            + ["9999999.99"] * 12
            + [str(value) for value in range(1_000_000, 1_800_000, 100_000)]
            + [str(value) for value in range(10_000, 18_000, 1_000)]
            + [str(value) for value in range(1_000_000, 1_800_000, 100_000)]
        ),
    })

    output, _quarantine = apply_rules(frame, load_rules_schema())

    assert output["gross_amount_is_currency_outlier"].iloc[:8].tolist() == [False] * 8
    assert output["gross_amount_is_currency_outlier"].iloc[8:20].tolist() == [True] * 12
    assert not output["gross_amount_is_currency_outlier"].iloc[20:].any()


def test_dedup_plan_samples_only_keys_that_actually_collide() -> None:
    frame = pd.DataFrame({
        "order_id": [
            "FAC-9901", "FAC-9902", "fac-9902", "fac-9901", "FAC-9903",
        ],
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="dedup_samples.csv", source_type="csv", sheet=None)
    )
    plan = suggest_plan_from_result(result, frame)
    recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "dedup:order_id"
    )

    assert recommendation["samples"]
    assert set(recommendation["samples"]).issubset({
        "FAC-9901", "FAC-9902", "fac-9902", "fac-9901",
    })
    assert "FAC-9903" not in recommendation["samples"]


def test_new_currency_codes_and_smb_keep_canonical_case() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "currency": ["  ars  ", "Mxn", "cop", "usd"],
        "segment": ["  smb  ", "SMB", "smb", "Smb"],
    })

    output, _quarantine = apply_rules(frame, load_rules_schema())

    assert output["currency"].tolist() == ["ARS", "MXN", "COP", "USD"]
    assert output["segment"].tolist() == ["SMB"] * 4


def test_colombia_phone_prefix_matches_country() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "phone": ["+57 310 123 4567", "+57 320 765 4321"],
        "country": ["Colombia", "CO"],
    })

    output, quarantine = apply_rules(frame, load_rules_schema())

    assert output["country"].tolist() == ["Colombia", "Colombia"]
    assert output["phone_is_valid"].tolist() == [True, True]
    assert output["phone_matches_country"].tolist() == [True, True]
    assert not any(entry["rule"] == "format:phone_country" for entry in quarantine)


def test_phone_validation_uses_country_context_and_country_aliases(tmp_path) -> None:
    from dqt.rules.declarative import (
        apply_rules,
        is_valid_phone,
        is_valid_phone_for_country,
        load_rules_schema,
        plan_with_schema,
    )

    frame = pd.DataFrame({
        "phone": [
            "+56 9 6123 4567",
            "9 6123 4567",
            "123",
            "+1 212 555 0199",
            "+52 55 1234 5678",
            "+56 2 2345 6789",
            "9 8765 4321",
            "55 1234 5678",
            "+52 81 2345 6789",
            "+51 987 654 321",
            "+1 212 555 0199",
            "+1 212 555 0199",
            "+1 212 555 0199",
        ],
        "country": [
            "Chile", "Chile", "Chile", "Perú", "México", "Chile", "Chile",
            "México", "México", "Perú", "Argentina", "Perú", "US",
        ],
    })
    schema = load_rules_schema()
    output, quarantine = apply_rules(frame, schema)

    phone_rules = schema["rules"]["phone_country_rules"]
    assert is_valid_phone("+1 212 555 0199")
    assert not is_valid_phone("call +1 212 555 0199")
    assert not is_valid_phone("+56 9 1234 5678", "CL")
    assert is_valid_phone_for_country(
        "+1 212 555 0199", "United States", phone_rules
    )
    assert is_valid_phone_for_country("+49 30 1234567", "DE", phone_rules)
    assert not is_valid_phone_for_country(
        "+49 30 1234567", "United States", phone_rules
    )
    assert is_valid_phone_for_country("+56 9 6123 4567", "Chile", phone_rules)
    assert not is_valid_phone_for_country("123", "Chile", phone_rules)
    assert not is_valid_phone_for_country(
        "+1 212 555 0199", "Chile", phone_rules
    )
    assert output["phone_is_valid"].iloc[[3, 10, 11, 12]].tolist() == [
        True, True, True, True,
    ]
    assert output["phone_matches_country"].iloc[[3, 10, 11]].tolist() == [
        False, False, False,
    ]
    assert output["phone_matches_country"].iloc[12]
    assert output["phone_matches_country"].dtype == bool
    assert output["country"].iloc[12] == "United States"
    assert output["country"].iloc[:12].tolist() == frame["country"].iloc[:12].tolist()
    assert {
        entry["row"] for entry in quarantine if entry["rule"] == "format:phone"
    } == {2}
    assert {
        (entry["row"], entry["severity"])
        for entry in quarantine
        if entry["rule"] == "format:phone_country"
    } == {(3, "warning"), (10, "warning"), (11, "warning")}
    aliases = pd.DataFrame({
        "country": ["Peru", "Perú", "PE", "Mexico", "México", "MX", "US"],
    })
    normalized_aliases, _alias_quarantine = apply_rules(aliases, schema)
    assert normalized_aliases["country"].tolist() == [
        "Perú", "Perú", "Perú", "México", "México", "México", "United States",
    ]

    result = analyze_dataset(
        Dataset(frame=frame, file_name="phones.csv", source_type="csv", sheet=None)
    )
    plan = plan_with_schema(suggest_plan_from_result(result, frame))
    phone_rec = next(
        item for item in plan["recommendations"] if item["rule_id"] == "format:phone"
    )
    assert "numeración asignada" in phone_rec["why"].lower()
    country_rec = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "phone_matches_country:phone"
    )
    assert country_rec["severity"] == "warning"
    assert "país" in country_rec["why"].lower()

    input_path = tmp_path / "phones.csv"
    frame.to_csv(input_path, index=False)
    proc, output_path, quarantine_path = _run_generated_script(
        plan, input_path, tmp_path, "country_phones"
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    generated = pd.read_csv(output_path, dtype=str, keep_default_na=False)
    dry_run, dry_stats = run_plan_on_copy(frame, plan)
    assert _frames_equal_after_norm(generated, dry_run)
    generated_quarantine = pd.read_csv(quarantine_path)
    assert len(generated_quarantine) == len(dry_stats["quarantine"])


def test_phone_country_rules_include_brazil_and_spain() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "phone": ["+55 11 91234 5678", "11912345678", "+34 612 345 678"],
        "country": ["Brasil", "Brazil", "España"],
    })
    output, _quarantine = apply_rules(frame, load_rules_schema())

    assert output["phone_matches_country"].tolist() == [True, True, True]


def test_ambiguous_dates_use_declared_preference_and_report_invalid_kinds() -> None:
    from dqt.cleaning import _parse_strict_date

    frame = pd.DataFrame({
        "created_at": [
            "12/04/2025",
            "04/12/2025",
            "2025-04-12",
            "2025.04.12",
            "2026-02-30",
            "not-a-date",
        ],
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="dates.csv", source_type="csv", sheet=None)
    )

    plan = suggest_plan_from_result(result, frame)
    recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "convert_types:created_at"
    )

    date_rule = next(
        rule for rule in plan["convert_rules"]
        if rule["column"] == "created_at" and rule["target_type"] == "datetime"
    )
    assert date_rule["dayfirst"] is True
    assert "2 ambiguas" in recommendation["evidence"]
    assert "1 imposible" in recommendation["evidence"]
    assert "1 texto no fecha" in recommendation["evidence"]
    assert "DD/MM" in recommendation["evidence"]
    assert _parse_strict_date("2025.04.12", dayfirst=True) == "2025-04-12"


def test_repeated_person_names_are_homonymy_warnings_not_key_duplicates() -> None:
    names = ["María López"] * 6 + [
        "Ana Pérez", "Luis Soto", "Eva Díaz", "Tomás Ruiz", "Sara León", "Pablo Rojas",
    ]
    frame = pd.DataFrame({
        "order_id": [f"ORD-{index:03d}" for index in range(len(names))],
        "full_name": names,
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="homonyms.csv", source_type="csv", sheet=None)
    )

    plan = suggest_plan_from_result(result, frame)
    recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "possible_homonymy:full_name"
    )

    assert not any(
        finding.code == "POSSIBLE_DUPLICATE_KEY"
        and "full_name" in finding.key_columns
        for finding in result.findings
    )
    assert all("full_name" not in subset for subset in plan["flag_key_subsets"])
    assert "6 ocurrencias" in recommendation["evidence"]
    assert recommendation["severity"] == "warning"
    assert "no se deduplica" in recommendation["why"].lower()


def test_configured_dates_convert_to_iso_and_keep_invalid_values_flagged() -> None:
    frame = pd.DataFrame({
        "created_at": [
            "04/12/2025",
            "2025.04.12",
            "2024-12-05",
            "2026-13-01",
            "2026-02-29",
            "2026-02-30",
            "not-a-date",
        ],
        "order_date": [
            "12/04/2025",
            "2025.04.12",
            "2024-12-05",
            "2026-13-01",
            "2026-02-29",
            "2026-02-30",
            "not-a-date",
        ],
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="date_retest.csv", source_type="csv", sheet=None)
    )

    plan = suggest_plan_from_result(result, frame)
    date_rules = {
        rule["column"]: rule
        for rule in plan["convert_rules"]
        if rule["target_type"] == "datetime"
    }
    assert date_rules["created_at"]["dayfirst"] is True
    assert date_rules["order_date"]["dayfirst"] is True

    after, stats = run_plan_on_copy(frame, plan)
    for column in ("created_at", "order_date"):
        assert after[column].iloc[:3].tolist() == [
            "2025-12-04" if column == "created_at" else "2025-04-12",
            "2025-04-12",
            "2024-12-05",
        ]
        assert after[column].iloc[3:].isna().all()
        assert after[f"{column}_raw_invalid"].iloc[3:].tolist() == [
            "2026-13-01", "2026-02-29", "2026-02-30", "not-a-date",
        ]
    assert len(stats["conversion_errors"]) == 8


def test_missing_order_ids_are_all_retained_with_missing_flags() -> None:
    from dqt.rules.declarative import load_rules_schema

    frame = pd.DataFrame({
        "order_id": ["", None, "N/A", "Vta-9001", "vta-9001"],
        "customer_id": ["Cli-007", "Cli-019", "Cli-044", "Cli-001", "Cli-025"],
    })
    plan = {
        "missing_rules": [{"column": "order_id", "strategy": "indicator"}],
        "declarative": load_rules_schema(),
    }

    after, stats = run_plan_on_copy(frame, plan)

    assert len(after) == 4
    assert after["customer_id"].tolist()[:3] == ["Cli-007", "Cli-019", "Cli-044"]
    assert after["order_id_is_missing"].iloc[:3].all()
    assert not after["order_id_is_missing"].iloc[3]
    assert [
        entry["rule"] for entry in stats["quarantine"] if entry["rule"] == "dedup:key"
    ] == ["dedup:key"]


def test_contact_format_flags_cover_email_and_country_phone_errors() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "email": [
            "buyer1@empresa.cl", "buyer9@@empresa.cl",
            "buyer21-sin-arroba", None, None,
        ],
        "phone": [
            "+56 9 6123 4567", "123", "9 6123 4567",
            "+1 212 555 0199", None,
        ],
        "country": ["Chile", "Chile", "Chile", "Peru", "Chile"],
    })

    output, quarantine = apply_rules(frame, load_rules_schema())

    assert output["email_is_valid"].iloc[:3].tolist() == [True, False, False]
    assert output["email_is_valid"].dtype == bool
    assert output["email_is_valid"].iloc[3:].tolist() == [False, False]
    assert output["phone_is_valid"].tolist() == [True, False, True, True, False]
    assert output["phone_is_valid"].dtype == bool
    assert output["phone_matches_country"].iloc[:4].tolist() == [
        True, False, True, False,
    ]
    assert output["phone_matches_country"].dtype == bool
    assert not output["phone_matches_country"].iloc[4]
    assert {
        (entry["column"], entry["row"], entry["severity"], entry["rule"])
        for entry in quarantine
        if entry["rule"] in {"format:email", "format:phone", "format:phone_country"}
    } == {
        ("email", 1, "error", "format:email"),
        ("email", 2, "error", "format:email"),
        ("phone", 1, "error", "format:phone"),
        ("phone", 3, "warning", "format:phone_country"),
    }


def test_email_double_dots_are_invalid_in_dry_run_and_generated_script(
    tmp_path: Path,
) -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "email": [
            "user.name@example.com",
            "user..name@example.com",
            "user@domain..com",
        ],
    })
    schema = load_rules_schema()
    expected, _quarantine = apply_rules(frame, schema)

    assert expected["email_is_valid"].tolist() == [True, False, False]
    dry_run, _stats = run_plan_on_copy(frame, {"declarative": schema})
    assert dry_run["email_is_valid"].tolist() == [True, False, False]

    source = tmp_path / "double_dot_emails.csv"
    frame.to_csv(source, index=False)
    proc, output_path, _quarantine_path = _run_generated_script(
        {"declarative": schema}, source, tmp_path, "double_dot_emails"
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    generated = pd.read_csv(output_path)
    assert generated["email_is_valid"].tolist() == [True, False, False]


def test_cross_column_audit_flags_match_generated_script(tmp_path: Path) -> None:
    frame = pd.DataFrame({
        "created_at": [
            "2025-03-10", "2025-03-01", "not-a-date", None,
        ],
        "order_date": [
            "2025-03-09", "2025-03-02", "2025-02-01", None,
        ],
        "country": ["Chile", "CL", "México", "Perú"],
        "currency": ["COP", "CLP", "USD", "PEN"],
        "status": ["Paid", "Paid", "Pending", "paid"],
        "gross_amount": [0, 100, -1, "-5"],
        "full_name": [
            "Comercializadora Pérez Ltda",
            "Comercializadora Perez Limitada",
            "Comercializadora Perez Ltda",
            None,
        ],
    })
    audit_columns = [
        "date_chronology_invalid",
        "country_currency_mismatch",
        "paid_non_positive_amount",
        "flag_fuzzy_dup_entity",
        "unit_price_outlier",
    ]

    dry_run, _stats = run_plan_on_copy(frame, {})

    assert dry_run["date_chronology_invalid"].tolist() == [
        True, False, False, False,
    ]
    assert dry_run["country_currency_mismatch"].tolist() == [
        True, False, False, False,
    ]
    assert dry_run["paid_non_positive_amount"].tolist() == [
        True, False, False, True,
    ]
    assert dry_run["flag_fuzzy_dup_entity"].tolist() == [
        True, True, False, False,
    ]
    assert dry_run["unit_price_outlier"].tolist() == [False] * 4
    for column in audit_columns:
        assert dry_run[column].dtype == bool
        assert not dry_run[column].isna().any()

    source = tmp_path / "cross_audit.csv"
    frame.to_csv(source, index=False)
    proc, output_path, _quarantine_path = _run_generated_script(
        {}, source, tmp_path, "cross_audit"
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    generated = pd.read_csv(output_path)
    for column in audit_columns:
        assert generated[column].tolist() == dry_run[column].tolist()
        assert generated[column].dtype == bool
        assert not generated[column].isna().any()


def test_fix_encoding_is_causal_and_matches_generated_script(tmp_path: Path) -> None:
    mojibake_peru = "Per\u00c3\u00ba"
    mojibake_standard = "est\u00c3\u00a1ndar"
    mojibake_commercial = "Comercializaci\u00c3\u00b3n"
    frame = pd.DataFrame({
        "notes": [
            f" {mojibake_peru} ",
            f"Despacho   {mojibake_standard}",
            mojibake_commercial,
            "Texto limpio",
        ],
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="mojibake.csv", source_type="csv", sheet=None)
    )
    plan = suggest_plan_from_result(result, frame)
    fix_recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "fix_encoding"
    )
    trim_recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "trim_whitespace"
    )
    whitespace_recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "normalize_whitespace"
    )

    assert plan["operations"].index("fix_encoding") < plan["operations"].index(
        "trim_whitespace"
    )
    assert plan["operations"].index("fix_encoding") < plan["operations"].index(
        "normalize_whitespace"
    )
    assert fix_recommendation["columns"] == ["notes"]
    assert any(
        mojibake_peru in sample and "Per\u00fa" in sample
        for sample in fix_recommendation["samples"]
    )
    assert any(
        "Per\u00fa" in sample and mojibake_peru not in sample
        for sample in trim_recommendation["samples"]
    )
    assert any(
        mojibake_standard not in sample
        and "Despacho   est\u00e1ndar" in sample.replace("·", " ")
        for sample in whitespace_recommendation["samples"]
    )
    assert "normalize_unicode" not in plan["operations"]
    assert "normalize_unicode" in {
        item["rule_id"] for item in plan["skipped_rules"]
    }
    assert frame["notes"].tolist() == [
        f" {mojibake_peru} ",
        f"Despacho   {mojibake_standard}",
        mojibake_commercial,
        "Texto limpio",
    ]

    dry_run, _stats = run_plan_on_copy(frame, plan)
    assert dry_run["notes"].tolist() == [
        "Per\u00fa", "Despacho est\u00e1ndar", "Comercializaci\u00f3n",
        "Texto limpio",
    ]

    source = tmp_path / "mojibake.csv"
    frame.to_csv(source, index=False)
    proc, output_path, _quarantine_path = _run_generated_script(
        plan, source, tmp_path, "mojibake"
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    generated = pd.read_csv(output_path)
    assert generated["notes"].tolist() == dry_run["notes"].tolist()


def test_fuzzy_entity_normalization_expands_legal_forms_and_blocks_numbers(
    tmp_path: Path,
) -> None:
    from dqt.cleaning import normalize_entity_name

    frame = pd.DataFrame({
        "country": [
            "Chile", "Chile", "España", "España", "Colombia", "Colombia",
        ],
        "full_name": [
            "Comercializadora Andina S.A.",
            "Com. Andina Sociedad Anonima",
            "Logística Pacífico SpA",
            "Logistica Pacifico Sociedad por Acciones",
            "Corporación Regional 12 SpA",
            "Corporación Regional 19 SpA",
        ],
    })

    assert normalize_entity_name(frame["full_name"].iloc[0]) == normalize_entity_name(
        frame["full_name"].iloc[1]
    )
    assert normalize_entity_name(frame["full_name"].iloc[2]) == normalize_entity_name(
        frame["full_name"].iloc[3]
    )
    assert normalize_entity_name(frame["full_name"].iloc[4]) != normalize_entity_name(
        frame["full_name"].iloc[5]
    )

    dry_run, _stats = run_plan_on_copy(frame, {})
    assert dry_run["flag_fuzzy_dup_entity"].tolist() == [
        True, True, True, True, False, False,
    ]

    source = tmp_path / "entity_names.csv"
    frame.to_csv(source, index=False)
    proc, output_path, _quarantine_path = _run_generated_script(
        {}, source, tmp_path, "entity_names"
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    generated = pd.read_csv(output_path)
    assert generated["flag_fuzzy_dup_entity"].tolist() == [
        True, True, True, True, False, False,
    ]


def test_unit_price_outlier_is_currency_grouped_and_script_parity(tmp_path: Path) -> None:
    frame = pd.DataFrame({
        "currency": ["USD"] * 9,
        "gross_amount": [100] * 9,
        "qty": [1] * 8 + [0.1],
    })
    result = analyze_dataset(
        Dataset(frame=frame, file_name="unit_price.csv", source_type="csv", sheet=None)
    )
    plan = suggest_plan_from_result(result, frame)
    recommendation = next(
        item for item in plan["recommendations"]
        if item["rule_id"] == "unit_price_outlier"
    )

    dry_run, _stats = run_plan_on_copy(frame, {})
    assert dry_run["unit_price_outlier"].tolist() == [
        False, False, False, False, False, False, False, False, True,
    ]
    assert recommendation["severity"] == "warning"
    assert any("1000.00" in sample for sample in recommendation["samples"])

    source = tmp_path / "unit_price.csv"
    frame.to_csv(source, index=False)
    proc, output_path, _quarantine_path = _run_generated_script(
        {}, source, tmp_path, "unit_price"
    )
    assert proc.returncode == 0, proc.stderr[-500:]
    generated = pd.read_csv(output_path)
    assert generated["unit_price_outlier"].tolist() == dry_run[
        "unit_price_outlier"
    ].tolist()


def test_audit_validation_flags_are_non_nullable_booleans() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "gross_amount": [None],
        "qty": [None],
        "currency": [None],
        "status": [None],
        "email": [None],
        "phone": [None],
        "country": [None],
    })
    output, _quarantine = apply_rules(frame, load_rules_schema())

    flag_columns = [
        "email_is_valid",
        "phone_is_valid",
        "phone_matches_country",
        "gross_amount_is_out_of_range",
        "qty_is_out_of_range",
        "gross_amount_is_currency_outlier",
        "paid_zero_qty_review",
    ]
    for column in flag_columns:
        assert output[column].dtype == bool
        assert output[column].tolist() == [False]


def test_business_anomalies_get_review_flags_and_paid_zero_quantity_warning() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "gross_amount": [
            "-300", "100000", "110000", "120000", "130000",
            "140000", "150000", "160000", "9999999.99",
        ],
        "qty": ["-2", "0", "1", "2", "3", "4", "5", "6", "7"],
        "currency": ["CLP"] * 9,
        "status": ["paid"] * 9,
    })

    output, quarantine = apply_rules(frame, load_rules_schema())

    assert bool(output["gross_amount_is_out_of_range"].iloc[0])
    assert bool(output["qty_is_out_of_range"].iloc[0])
    assert bool(output["paid_zero_qty_review"].iloc[1])
    assert bool(output["gross_amount_is_currency_outlier"].iloc[8])
    assert not bool(output["gross_amount_is_currency_outlier"].iloc[1])
    assert {
        (entry["rule"], entry["row"], entry["severity"])
        for entry in quarantine
        if entry["severity"] == "warning"
    } >= {
        ("range:out", 0, "warning"),
        ("business:paid_zero_qty", 1, "warning"),
        ("currency:outlier", 8, "warning"),
    }


def test_status_channel_catalogs_and_notes_whitespace_preserve_unicode() -> None:
    from dqt.rules.declarative import apply_rules, load_rules_schema

    frame = pd.DataFrame({
        "channel": ["B2B", "b2b", "Retail", "web", "WEB"],
        "status": ["Pending", "pending", "paid", "PAID", "cancelled"],
    })
    normalized, _quarantine = apply_rules(frame, load_rules_schema())
    assert normalized["channel"].tolist() == ["B2B", "B2B", "Retail", "Web", "Web"]
    assert normalized["status"].tolist() == [
        "Pending", "Pending", "Paid", "Paid", "Cancelled",
    ]

    notes_frame = pd.DataFrame({"notes": ["espacio  doble 📦", "texto normal"]})
    result = analyze_dataset(
        Dataset(frame=notes_frame, file_name="notes.csv", source_type="csv", sheet=None)
    )
    plan = suggest_plan_from_result(result, notes_frame)
    after, _stats = run_plan_on_copy(notes_frame, plan)
    assert "normalize_whitespace" in plan["operations"]
    assert after["notes"].tolist() == ["espacio doble 📦", "texto normal"]
