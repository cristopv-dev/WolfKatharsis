"""Regression tests for WolfKatharsis v1.0.1 critical patch."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from dqt.cleaning import generate_python_script, run_plan_on_copy


def test_generate_python_script_escapes_and_does_not_execute_malicious_header(
    tmp_path: Path,
) -> None:
    malicious_col = "zzqx\nprint('INJECTED')#"
    plan = {
        "operations": ["normalize_unicode", "standardize_case"],
        "unicode_form": "NFKC",
        "case_mode": "lower",
        "case_columns": [malicious_col],
        "convert_rules": [
            {
                "column": malicious_col,
                "target_type": "numeric",
                "on_error": "flag",
            }
        ],
        "missing_rules": [
            {
                "column": malicious_col,
                "strategy": "indicator",
            }
        ],
        "flag_key_subsets": [[malicious_col]],
    }

    csv_path = tmp_path / "malicious.csv"
    out_path = tmp_path / "out.csv"
    script_path = tmp_path / "pipeline.py"
    pd.DataFrame({malicious_col: ["1", "2"]}).to_csv(csv_path, index=False)

    script = generate_python_script(plan, input_file=str(csv_path))

    # Static AST check: no injected print('INJECTED') call.
    tree = ast.parse(script)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
            for arg in node.args:
                if isinstance(arg, ast.Constant) and arg.value == "INJECTED":
                    raise AssertionError("Injected print('INJECTED') call found in AST")

    assert "\nprint('INJECTED')#" not in script
    script_path.write_text(script, encoding="utf-8")

    # Real subprocess execution check.
    proc = subprocess.run(
        [sys.executable, str(script_path), str(csv_path), str(out_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    assert "INJECTED" not in proc.stdout
    assert "INJECTED" not in proc.stderr


@pytest.mark.parametrize(
    "bad_plan",
    [
        {"operations": [], "unicode_form": "NFKC\nprint('BAD')#"},
        {"operations": [], "case_mode": "lower\nprint('BAD')#"},
        {
            "operations": [],
            "convert_rules": [{"column": "a", "target_type": "numeric\n#"}],
        },
        {
            "operations": [],
            "convert_rules": [
                {"column": "a", "target_type": "numeric", "on_error": "flag\n#"}
            ],
        },
    ],
)
def test_strict_validation_rejects_invalid_plan_params(bad_plan: dict) -> None:
    df = pd.DataFrame({"a": ["1", "2"]})
    with pytest.raises(ValueError):
        generate_python_script(bad_plan, input_file="sample.csv")
    with pytest.raises(ValueError):
        run_plan_on_copy(df, bad_plan)


def test_run_plan_on_copy_counts_rows_removed_after_declarative_dedup() -> None:
    frame = pd.DataFrame(
        {
            "order_id": ["ORD-1", "ord-1", "ORD-2"],
            "amount": [100, 100, 200],
        }
    )
    plan = {
        "operations": [],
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

    after, stats = run_plan_on_copy(frame, plan)

    assert len(after) == 2
    assert stats["rows_after"] == 2
    assert stats["rows_removed"] == 1
    assert stats["rows_removed_declarative"] == 1
    assert stats["removed_row_indices"] == [1]
    assert stats["declarative_applied"] is True
    assert any(
        step.get("rule_id") == "declarative_dedup" and step.get("rows_removed") == 1
        for step in stats.get("steps", [])
    )


def test_on_error_report_is_accepted_in_preview_and_script() -> None:
    frame = pd.DataFrame({"amount": ["100", "abc", "200"]})
    plan = {
        "operations": [],
        "convert_rules": [
            {"column": "amount", "target_type": "numeric", "on_error": "report"}
        ],
    }

    after, stats = run_plan_on_copy(frame, plan)
    script = generate_python_script(plan, input_file="sample.csv")

    assert len(after) == 3
    assert stats["conversion_errors"]
    assert "on_error='report'" in script


def test_run_plan_on_copy_dedup_indices_from_quarantine_and_original_index() -> None:
    frame = pd.DataFrame(
        {
            "order_id": ["ORD-1", "ord-1", "ORD-2", "ORD-2"],
            "amount": [100, 100, 200, 200],
        }
    )
    plan = {
        "operations": [],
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

    after, stats = run_plan_on_copy(frame, plan)

    assert len(after) == 2
    assert stats["rows_after"] == 2
    assert stats["rows_removed"] == 2
    assert stats["rows_removed_declarative"] == 2
    assert stats["removed_row_indices"] == [1, 3]
    assert stats["declarative_applied"] is True
    assert any(
        step.get("rule_id") == "declarative_dedup" and step.get("rows_removed") == 2
        for step in stats.get("steps", [])
    )


def test_run_plan_on_copy_maps_quarantine_indices_via_origin_index() -> None:
    frame = pd.DataFrame(
        {
            "order_id": ["a", "a", "b", "B"],
            "amount": [0, 0, 1, 2],
        }
    )
    plan = {
        "operations": [],
        "drop_duplicates": True,
        "dup_keep": "first",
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

    after, stats = run_plan_on_copy(frame, plan)

    assert len(after) == 2
    assert stats["rows_after"] == 2
    assert stats["rows_removed"] == 2
    assert stats["removed_row_indices"] == [1, 3]


def test_generate_python_script_preserves_sheet_name() -> None:
    plan = {
        "operations": [],
        "sheet_name": "Ventas_2026",
    }

    script = generate_python_script(plan, input_file="libro.xlsx")

    assert "_sheet = 'Ventas_2026'" in script
    assert "pd.read_excel(_workbook, sheet_name=_sheet" in script
