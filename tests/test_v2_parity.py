"""Phase 1 end-to-end parity tests for WolfKatharsis v2.0.0.

Compares the live cleaning engine (`run_plan_on_copy`) against the exported
standalone Python script (`generate_python_script` executed via subprocess)
using only synthetic datasets.

Separates checks into:
1. Cleaned CSV output (including `*_raw_invalid` columns).
2. Quarantine CSV output (`_quarantine`).
3. Execution metrics (`rows_after`, `rows_removed`, `removed_row_indices`).

Note on script metrics:
The current exported script prints:
  - `Quarantine: <N> entries -> <path>` when quarantine is non-empty
  - `Saved <path> (<rows> rows x <cols> cols)` at the end
It does not yet emit a structured JSON metrics summary or per-step
`removed_row_indices`.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

from dqt.cleaning import generate_python_script, run_plan_on_copy


def _norm_cell(val: object) -> str:
    if val is None or (not isinstance(val, str) and pd.isna(val)):
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    s = str(val)
    if re.fullmatch(r"-?\d+\.0", s):
        return s[:-2]
    return s


def _frames_equal_cellwise(left: pd.DataFrame, right: pd.DataFrame) -> tuple[bool, str]:
    if list(left.columns) != list(right.columns):
        return False, f"Column mismatch: engine={list(left.columns)} vs script={list(right.columns)}"
    if len(left) != len(right):
        return False, f"Row count mismatch: engine={len(left)} vs script={len(right)}"
    for r in range(len(left)):
        for col in left.columns:
            lv = _norm_cell(left.iloc[r][col])
            rv = _norm_cell(right.iloc[r][col])
            if lv != rv:
                return (
                    False,
                    f"Cell mismatch at row={r}, col={col!r}: engine={lv!r} vs script={rv!r}",
                )
    return True, ""


def _parse_script_stdout_metrics(stdout: str) -> dict[str, int]:
    metrics: dict[str, int] = {}
    saved_match = re.search(r"Saved .+ \((\d+) rows x (\d+) cols\)", stdout)
    if saved_match:
        metrics["rows_after"] = int(saved_match.group(1))
        metrics["cols_after"] = int(saved_match.group(2))
    q_match = re.search(r"Quarantine: (\d+) entries", stdout)
    metrics["quarantine_count"] = int(q_match.group(1)) if q_match else 0
    return metrics


def _run_exported_script(
    tmp_path: Path,
    plan: dict,
    input_path: Path,
) -> tuple[pd.DataFrame, pd.DataFrame | None, dict[str, int], str]:
    script_path = tmp_path / "exported_pipeline.py"
    out_path = tmp_path / "cleaned_output.csv"
    q_path = tmp_path / "cleaned_output_quarantine.csv"

    script = generate_python_script(plan, input_file=str(input_path))
    script_path.write_text(script, encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(script_path), str(input_path), str(out_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Script failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    script_df = pd.read_csv(out_path, dtype=str, keep_default_na=False)
    script_q = pd.read_csv(q_path, dtype=str, keep_default_na=False) if q_path.exists() else None
    metrics = _parse_script_stdout_metrics(proc.stdout)
    return script_df, script_q, metrics, proc.stdout


def test_parity_csv_complex_synthetic(tmp_path: Path) -> None:
    input_path = tmp_path / "complex.csv"
    raw = pd.DataFrame(
        {
            "order_id": ["ORD-1", "ORD-2", "ord-1", "ORD-3", "ORD-4"],
            "note": ["CafÃ© ", "  TÃ©", "CafÃ©", "N/A", "Ok"],
            "created_at": ["2024-01-15", "2024-13-01", "2024-01-15", "2024-02-10", "2024-03-01"],
            "gross_amount": ["$1.250,50", "100.25", "$1.250,50", "50.00", "200.00"],
        }
    )
    raw.to_csv(input_path, index=False)

    plan = {
        "operations": ["fix_encoding", "trim_whitespace"],
        "convert_rules": [
            {"column": "created_at", "target_type": "datetime", "dayfirst": True, "on_error": "flag"},
            {"column": "gross_amount", "target_type": "numeric", "on_error": "flag"},
        ],
        "missing_rules": [
            {"column": "note", "strategy": "drop_rows"},
        ],
        "declarative": {
            "rules": {
                "dedup": {
                    "enabled": True,
                    "key_columns": ["order_id"],
                    "normalize": "casefold",
                    "keep": "first",
                }
            }
        },
    }

    engine_df, stats = run_plan_on_copy(raw, plan)
    script_df, script_q, script_metrics, _ = _run_exported_script(tmp_path, plan, input_path)

    # 1. Cleaned CSV parity (including *_raw_invalid columns)
    ok, msg = _frames_equal_cellwise(engine_df, script_df)
    assert ok, msg

    # 2. Quarantine parity
    engine_q = pd.DataFrame(stats.get("quarantine", []))
    if not engine_q.empty:
        assert script_q is not None, "Engine produced quarantine entries but script did not"
        ok_q, msg_q = _frames_equal_cellwise(engine_q, script_q)
        assert ok_q, f"Quarantine mismatch: {msg_q}"
    else:
        assert script_q is None or script_q.empty

    # 3. Metrics parity
    assert script_metrics["rows_after"] == stats["rows_after"] == len(engine_df)
    assert script_metrics["cols_after"] == engine_df.shape[1]
    assert script_metrics["quarantine_count"] == len(engine_q)


def test_parity_excel_multisheet_synthetic(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "multisheet.xlsx"
    sheet1 = pd.DataFrame({"order_id": ["S1-1"], "gross_amount": ["999"]})
    sheet2 = pd.DataFrame(
        {
            "order_id": ["S2-1", "s2-1", "S2-2"],
            "gross_amount": ["100", "100", "250"],
        }
    )
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        sheet1.to_excel(writer, sheet_name="Resumen", index=False)
        sheet2.to_excel(writer, sheet_name="Ventas_2026", index=False)

    plan = {
        "operations": [],
        "sheet_name": "Ventas_2026",
        "declarative": {
            "rules": {
                "dedup": {
                    "enabled": True,
                    "key_columns": ["order_id"],
                    "normalize": "casefold",
                    "keep": "first",
                }
            }
        },
    }

    engine_df, stats = run_plan_on_copy(sheet2, plan)
    script_df, script_q, script_metrics, _ = _run_exported_script(tmp_path, plan, xlsx_path)

    ok, msg = _frames_equal_cellwise(engine_df, script_df)
    assert ok, msg
    assert script_metrics["rows_after"] == stats["rows_after"] == 2
    assert script_q is not None and len(script_q) == 1


def test_cascade_drop_rows_and_dedup_original_indices() -> None:
    """Index 0 = first data row after header detection.

    Rows:
      0: ORD-1, note='ok'      -> kept
      1: ORD-2, note='N/A'     -> removed by missing:drop_rows (original index 1)
      2: ord-1, note='dup'     -> removed by declarative dedup (original index 2)
      3: ORD-3, note='ok'      -> kept
    """
    raw = pd.DataFrame(
        {
            "order_id": ["ORD-1", "ORD-2", "ord-1", "ORD-3"],
            "note": ["ok", "N/A", "dup", "ok"],
        }
    )
    plan = {
        "operations": [],
        "missing_rules": [{"column": "note", "strategy": "drop_rows"}],
        "declarative": {
            "rules": {
                "dedup": {
                    "enabled": True,
                    "key_columns": ["order_id"],
                    "normalize": "casefold",
                    "keep": "first",
                }
            }
        },
    }

    after, stats = run_plan_on_copy(raw, plan)
    assert len(after) == 2
    assert stats["rows_removed"] == 2
    assert sorted(stats["removed_row_indices"]) == [1, 2], (
        f"Expected original removed indices [1, 2], got {stats['removed_row_indices']}"
    )
    dedup_rows = [
        int(q["row"])
        for q in stats.get("quarantine", [])
        if q.get("rule") == "dedup:key"
    ]
    assert dedup_rows == [2], (
        f"Expected quarantine dedup:key row [2] (original index), got {dedup_rows}"
    )
