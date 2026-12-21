"""CLI integration tests."""

from __future__ import annotations

import pandas as pd

import main


def test_cli_writes_html_and_excel(tmp_path, clean_frame: pd.DataFrame) -> None:
    source = tmp_path / "clean.csv"
    clean_frame.to_csv(source, index=False)
    output = tmp_path / "reports"

    exit_code = main.main(
        [str(source), "--format", "both", "--out", str(output), "--no-history"]
    )

    assert exit_code == 0
    assert list(output.glob("*.html"))
    assert list(output.glob("*.xlsx"))


def test_cli_missing_file_returns_error(tmp_path) -> None:
    exit_code = main.main([str(tmp_path / "missing.csv"), "--no-history"])

    assert exit_code == 2