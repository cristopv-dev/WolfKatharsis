"""Tests for column profiling statistics."""

from __future__ import annotations

import pandas as pd

from dqt.profiling import profile_dataframe


def test_numeric_and_text_profiles() -> None:
    frame = pd.DataFrame(
        {
            "num": [1.0, 2.0, 3.0, None],
            "txt": ["a", "bb", None, "cccc"],
            "const": ["x", "x", "x", "x"],
            "empty": [None, None, None, None],
        }
    )

    profiles = {profile.name: profile for profile in profile_dataframe(frame)}

    assert profiles["num"].inferred_type == "numeric"
    assert profiles["num"].missing_count == 1
    assert profiles["num"].missing_percent == 25.0
    assert profiles["num"].unique_count == 3
    assert profiles["num"].cardinality == 0.75
    assert profiles["num"].mean == 2.0
    assert profiles["num"].median == 2.0
    assert profiles["num"].min_value == "1"
    assert profiles["num"].max_value == "3"
    assert profiles["num"].min_length is None
    assert profiles["num"].max_length is None

    assert profiles["txt"].inferred_type == "text"
    assert profiles["txt"].missing_count == 1
    assert profiles["txt"].unique_count == 3
    assert profiles["txt"].cardinality == 0.75
    assert profiles["txt"].min_length == 1
    assert profiles["txt"].max_length == 4
    assert profiles["txt"].mean is None
    assert profiles["txt"].min_value is None

    assert profiles["const"].inferred_type == "text"
    assert profiles["const"].unique_count == 1
    assert profiles["const"].cardinality == 0.25
    assert profiles["const"].min_length == 1
    assert profiles["const"].max_length == 1

    assert profiles["empty"].inferred_type == "empty"
    assert profiles["empty"].missing_count == 4
    assert profiles["empty"].unique_count == 0
    assert profiles["empty"].cardinality == 0.0
    assert profiles["empty"].mean is None
    assert profiles["empty"].min_length is None


def test_clean_numeric_stats() -> None:
    frame = pd.DataFrame({"value": [1.0, 2.0, 3.0, 4.0]})

    profile = profile_dataframe(frame)[0]

    assert profile.inferred_type == "numeric"
    assert profile.mean == 2.5
    assert profile.median == 2.5
    assert profile.min_value == "1"
    assert profile.max_value == "4"
    assert profile.missing_count == 0


def test_dates_are_not_treated_as_numeric() -> None:
    frame = pd.DataFrame({"date": ["2024-01-01", "2024-01-02", "2024-01-03"]})

    profile = profile_dataframe(frame)[0]

    assert profile.inferred_type == "datetime"
    assert profile.min_value == "2024-01-01"
    assert profile.max_value == "2024-01-03"
    assert profile.mean is None