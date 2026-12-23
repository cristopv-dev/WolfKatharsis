"""Robustness and compatibility tests for Fase 7.2.2 (N1-N6)."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

from dqt.pipeline.engine import Approval, TransformExecutionError, apply_plan
from dqt.pipeline.plan import Plan, create_plan
from dqt.preview import build_preview
from dqt.preview.binding import FrameFingerprintError, frame_fingerprint


def _plan(*operations: dict) -> Plan:
    return create_plan({"name": "Fase 7.2.2", "operations": list(operations)})


def _approval(plan, frame: pd.DataFrame) -> Approval:
    preview = build_preview(plan, frame)
    return Approval(
        plan_id=plan.plan_id,
        content_hash=plan.content_hash,
        approved_by="tester",
        approved_at=datetime.now(),
        preview_hash=preview.preview_hash,
        frame_fingerprint=preview.frame_fingerprint,
    )


def _trim(columns: list[str]) -> dict:
    return {"operation_id": "trim_whitespace", "params": {"columns": columns}}


class StableCustom:
    def __init__(self, value: str) -> None:
        self.value = value

    def __eq__(self, other: object) -> bool:
        return isinstance(other, StableCustom) and other.value == self.value

    def __hash__(self) -> int:
        return hash(self.value)

    def __repr__(self) -> str:
        return f"StableCustom({self.value})"


class UnstableCustom:
    def __init__(self) -> None:
        self.tag = object()

    def __repr__(self) -> str:
        return f"UnstableCustom({id(self.tag)})"


class RawCustom:
    def __init__(self, value: str) -> None:
        self.value = value

    def __repr__(self) -> str:
        return f"RawCustom({self.value})"


def test_duplicate_index_preview_and_apply_positional() -> None:
    frame = pd.DataFrame(
        {"name": ["  Ana  ", "Luis"], "value": ["1", "2"]},
        index=[0, 0],
    )
    before = frame.copy(deep=True)
    plan = _plan(_trim(["name"]))

    preview = build_preview(plan, frame)
    assert preview.error is None
    assert preview.affected_cells >= 1

    result = apply_plan(plan, frame, _approval(plan, frame))

    assert result.frame.iloc[0]["name"] == "Ana"
    assert result.frame.iloc[1]["name"] == "Luis"
    pd.testing.assert_frame_equal(frame, before)
    assert plan.status.name == "APPLIED"


def test_duplicate_index_preview_without_changes() -> None:
    frame = pd.DataFrame({"name": ["Ana", "Luis"], "x": [1, 2]}, index=[7, 7])
    plan = _plan(_trim(["name"]))

    preview = build_preview(plan, frame)

    assert preview.error is None


@pytest.mark.parametrize(
    "operation_id",
    ["trim_whitespace", "normalize_whitespace", "normalize_unicode"],
)
def test_categorical_text_operation_rejected_in_preview_and_apply(
    operation_id: str,
) -> None:
    frame = pd.DataFrame(
        {"name": pd.Categorical(["  Ana  ", "Luis"]), "x": [1, 2]}
    )
    params: dict = {"columns": ["name"]}
    if operation_id == "normalize_unicode":
        params["form"] = "NFKC"
    plan = _plan({"operation_id": operation_id, "params": params})

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert "categorical" in preview.error.lower()

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _approval(plan, frame))
    assert plan.status.name == "FAILED"
    assert frame.loc[0, "name"] == "  Ana  "


def test_categorical_unselected_still_works() -> None:
    frame = pd.DataFrame(
        {"name": ["  Ana  ", "Luis"], "category": pd.Categorical(["b", "a"])}
    )
    plan = _plan(_trim(["name"]))

    result = apply_plan(plan, frame, _approval(plan, frame))

    assert result.frame.loc[0, "name"] == "Ana"
    assert list(result.frame["category"]) == ["b", "a"]


@pytest.mark.parametrize("unit", ["seconds", "milliseconds", "nanoseconds"])
def test_timezone_aware_numeric_rejected_typed(unit: str) -> None:
    frame = pd.DataFrame(
        {"d": pd.to_datetime(["2026-01-02T03:04:05+02:00"])}
    )
    plan = _plan(
        {
            "operation_id": "convert_types",
            "params": {
                "column": "d",
                "target_type": "numeric",
                "numeric_unit": unit,
            },
        }
    )

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert "zona horaria" in preview.error.lower() or "timezone" in preview.error.lower()

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _approval(plan, frame))
    assert plan.status.name == "FAILED"


def test_custom_object_without_equality_rejected_typed() -> None:
    frame = pd.DataFrame(
        {
            "name": ["  Ana  ", "Luis"],
            "obj": [RawCustom("same"), RawCustom("other")],
        }
    )
    plan = _plan(_trim(["name"]))

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert "compar" in preview.error.lower() or "igualdad" in preview.error.lower()

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _approval(plan, frame))
    assert plan.status.name == "FAILED"


def test_custom_object_with_equality_still_works() -> None:
    frame = pd.DataFrame(
        {
            "name": ["  Ana  ", "Luis"],
            "obj": [StableCustom("same"), StableCustom("other")],
        }
    )
    plan = _plan(_trim(["name"]))

    result = apply_plan(plan, frame, _approval(plan, frame))

    assert result.frame.loc[0, "name"] == "Ana"
    assert result.frame.loc[0, "obj"].value == "same"


def test_fingerprint_stable_and_unstable_custom_objects() -> None:
    stable_frame = pd.DataFrame(
        {"name": ["a"], "obj": [StableCustom("same")]}
    )
    same_stable_frame = pd.DataFrame(
        {"name": ["a"], "obj": [StableCustom("same")]}
    )
    assert frame_fingerprint(stable_frame) == frame_fingerprint(same_stable_frame)

    unstable_frame = pd.DataFrame({"name": ["a"], "obj": [UnstableCustom()]})
    with pytest.raises(FrameFingerprintError):
        frame_fingerprint(unstable_frame)


def test_fingerprint_stable_for_nested_containers() -> None:
    frame_a = pd.DataFrame(
        {"name": ["a", "b"], "meta": [[1, 2], {"x": [3, 4]}]}
    )
    frame_b = pd.DataFrame(
        {"name": ["a", "b"], "meta": [[1, 2], {"x": [3, 4]}]}
    )

    assert frame_fingerprint(frame_a) == frame_fingerprint(frame_b)


def test_apply_rejects_unstable_fingerprint_controlled() -> None:
    frame = pd.DataFrame({"name": ["  Ana  "], "obj": [UnstableCustom()]})
    plan = _plan(_trim(["name"]))
    approval = Approval(
        plan_id=plan.plan_id,
        content_hash=plan.content_hash,
        approved_by="tester",
        approved_at=datetime.now(),
        preview_hash="",
        frame_fingerprint="",
    )

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, approval)

    assert plan.status.name == "FAILED"
    assert frame.at[0, "name"] == "  Ana  "


def test_preview_reports_unstable_fingerprint_controlled() -> None:
    frame = pd.DataFrame({"name": ["  Ana  "], "obj": [UnstableCustom()]})
    plan = _plan(_trim(["name"]))

    preview = build_preview(plan, frame)

    assert preview.error is not None
    assert "huella" in preview.error.lower() or "determinista" in preview.error.lower()


def test_limitations_document_reflects_ambiguous_date_policy() -> None:
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[1] / "docs" / "limitations.md"
    ).read_text(encoding="utf-8")
    lowered = text.lower()
    assert "mixed parsing and can be ambiguous" not in lowered
    assert "ambiguous" in lowered or "ambiguas" in lowered