"""Tests for Fase 7.2.1 integrity and consistency corrections."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from dqt.audit.store import AuditStore
from dqt.pipeline.engine import (
    Approval,
    ApprovalError,
    TransformExecutionError,
    apply_plan,
    validate_after,
)
from dqt.pipeline.plan import (
    Plan,
    PlanStatus,
    PlanStateError,
    cancel_plan,
    create_plan,
    validate_plan,
)
from dqt.preview import build_preview
from dqt.preview.binding import frame_fingerprint, preview_hash


def _simple_approval(plan, frame: pd.DataFrame) -> Approval:
    preview = build_preview(plan, frame)
    return Approval(
        plan_id=plan.plan_id,
        content_hash=plan.content_hash,
        approved_by="tester",
        approved_at=datetime.now(),
        preview_hash=preview.preview_hash,
        frame_fingerprint=preview.frame_fingerprint,
    )


def _plan(*operations: dict) -> Plan:
    return create_plan({"name": "7.2.1 test", "operations": list(operations)})


def _approval(plan, frame: pd.DataFrame) -> Approval:
    preview = build_preview(plan, frame)
    assert preview.error is None
    return Approval(
        plan_id=plan.plan_id,
        content_hash=plan.content_hash,
        approved_by="tester",
        approved_at=datetime.now(),
        preview_hash=preview.preview_hash,
        frame_fingerprint=preview.frame_fingerprint,
    )


def test_preview_rename_overlap_reports_no_value_changes() -> None:
    frame = pd.DataFrame({" A B ": [1], "a b": [2]})
    plan = _plan(
        {
            "operation_id": "normalize_columns",
            "params": {"columns": [" A B ", "a b"], "lowercase": True},
        }
    )

    preview = build_preview(plan, frame)

    assert preview.error is None
    assert preview.affected_rows == 0
    assert preview.affected_cells == 0
    assert preview.examples == ()
    assert {(change.old, change.new) for change in preview.column_changes} == {
        (" A B ", "a b"),
        ("a b", "a b_2"),
    }


def test_preview_rename_without_overlap_reports_no_value_changes() -> None:
    frame = pd.DataFrame({" A B ": [1], "C D": [2]})
    plan = _plan(
        {
            "operation_id": "normalize_columns",
            "params": {"columns": [" A B ", "C D"], "lowercase": True},
        }
    )

    preview = build_preview(plan, frame)

    assert preview.error is None
    assert preview.affected_rows == 0
    assert preview.affected_cells == 0
    assert preview.examples == ()
    assert len(preview.column_changes) == 2


def test_preview_rename_plus_trim_counts_only_real_value_change() -> None:
    frame = pd.DataFrame({" A B ": ["  x  "], "a b": [2]})
    plan = _plan(
        {
            "operation_id": "normalize_columns",
            "params": {"columns": [" A B ", "a b"], "lowercase": True},
        },
        {"operation_id": "trim_whitespace", "params": {"columns": ["a b"]}},
    )

    preview = build_preview(plan, frame)

    # The rename must not be counted; the trim of the value in the renamed
    # first column is one real cell change.
    assert preview.affected_rows == 1
    assert preview.affected_cells == 1
    assert len(preview.examples) == 1
    assert preview.examples[0].column == "a b"
    assert preview.examples[0].before == "  x  "
    assert preview.examples[0].after == "x"


def test_preview_normalize_columns_reports_collision_reasons() -> None:
    frame = pd.DataFrame({"A B": [1], "a b": [2]})
    plan = _plan(
        {
            "operation_id": "normalize_columns",
            "params": {"columns": ["A B"], "lowercase": True},
        }
    )

    preview = build_preview(plan, frame)

    assert preview.error is None
    assert preview.affected_rows == 0
    assert preview.affected_cells == 0
    assert preview.examples == ()
    changes = preview.operations[0].column_changes
    assert any(
        change.old == "A B"
        and change.new == "a b_2"
        and "collides_with_existing_column" in change.reasons
        for change in changes
    )


def test_applied_plan_cannot_be_reexecuted() -> None:
    frame = pd.DataFrame({"name": ["  Ana  "]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )

    result = apply_plan(plan, frame, _simple_approval(plan, frame))

    assert plan.status == PlanStatus.APPLIED
    assert result.plan is plan
    with pytest.raises(PlanStateError):
        apply_plan(plan, frame, _simple_approval(plan, frame))


def test_cancelled_plan_cannot_be_reexecuted() -> None:
    frame = pd.DataFrame({"name": ["  Ana  "]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )

    cancelled = cancel_plan(plan)

    assert cancelled is plan
    assert plan.status == PlanStatus.CANCELLED
    with pytest.raises(PlanStateError):
        apply_plan(plan, frame, _simple_approval(plan, frame))


def test_failed_plan_cannot_be_reexecuted() -> None:
    frame = pd.DataFrame({"amount": ["1", "x"]})
    plan = _plan(
        {
            "operation_id": "convert_types",
            "params": {"column": "amount", "target_type": "numeric"},
        }
    )

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _simple_approval(plan, frame))

    assert plan.status == PlanStatus.FAILED
    with pytest.raises(PlanStateError):
        apply_plan(plan, frame, _simple_approval(plan, frame))


def test_apply_deep_copies_nested_mutable_objects() -> None:
    frame = pd.DataFrame(
        {
            "name": ["  Ana  "],
            "meta": [{"x": 1}],
            "items": [[1, 2]],
        }
    )
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )

    result = apply_plan(plan, frame, _simple_approval(plan, frame))

    assert result.frame.at[0, "meta"] is not frame.at[0, "meta"]
    assert result.frame.at[0, "items"] is not frame.at[0, "items"]

    result.frame.at[0, "meta"]["x"] = 999
    result.frame.at[0, "items"].append(3)

    assert frame.at[0, "meta"]["x"] == 1
    assert frame.at[0, "items"] == [1, 2]


def test_apply_rejects_uncopyable_object_cell() -> None:
    class NoCopy:
        def __deepcopy__(self, memo):
            raise RuntimeError("no puedo copiar")

    frame = pd.DataFrame({"name": ["  Ana  "], "meta": [NoCopy()]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert any(
        marker in preview.error.lower()
        for marker in ("aislar", "huella determinista", "comparación fiable")
    )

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

    assert plan.status == PlanStatus.FAILED
    assert isinstance(frame.at[0, "meta"], NoCopy)


def test_ambiguous_date_without_format_is_rejected() -> None:
    frame = pd.DataFrame({"d": ["03/04/2026"]})
    plan = _plan(
        {"operation_id": "convert_types", "params": {"column": "d", "target_type": "datetime"}}
    )

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert "ambigu" in preview.error.lower()

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _simple_approval(plan, frame))
    assert plan.status == PlanStatus.FAILED
    assert frame.loc[0, "d"] == "03/04/2026"


def test_explicit_date_formats_resolve_ambiguity() -> None:
    day_first = pd.DataFrame({"d": ["03/04/2026"]})
    plan_day_first = _plan(
        {
            "operation_id": "convert_types",
            "params": {
                "column": "d",
                "target_type": "datetime",
                "datetime_format": "%d/%m/%Y",
            },
        }
    )
    result_day_first = apply_plan(
        plan_day_first, day_first, _simple_approval(plan_day_first, day_first)
    )
    assert result_day_first.frame.at[0, "d"] == pd.Timestamp("2026-04-03")

    month_first = pd.DataFrame({"d": ["03/04/2026"]})
    plan_month_first = _plan(
        {
            "operation_id": "convert_types",
            "params": {
                "column": "d",
                "target_type": "datetime",
                "datetime_format": "%m/%d/%Y",
            },
        }
    )
    result_month_first = apply_plan(
        plan_month_first, month_first, _simple_approval(plan_month_first, month_first)
    )
    assert result_month_first.frame.at[0, "d"] == pd.Timestamp("2026-03-04")


def test_unambiguous_date_without_format_works() -> None:
    frame = pd.DataFrame({"d": ["13/04/2026"]})
    plan = _plan(
        {"operation_id": "convert_types", "params": {"column": "d", "target_type": "datetime"}}
    )

    result = apply_plan(plan, frame, _simple_approval(plan, frame))

    assert result.frame.at[0, "d"] == pd.Timestamp("2026-04-13")


def test_datetime_to_numeric_requires_explicit_unit() -> None:
    frame = pd.DataFrame({"d": pd.to_datetime(["2026-01-02", "2026-01-03"])})
    plan = _plan(
        {"operation_id": "convert_types", "params": {"column": "d", "target_type": "numeric"}}
    )

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert "numeric_unit" in preview.error

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _simple_approval(plan, frame))


def test_datetime_to_numeric_with_explicit_unit() -> None:
    frame = pd.DataFrame({"d": pd.to_datetime(["2026-01-02", "2026-01-03"])})
    plan = _plan(
        {
            "operation_id": "convert_types",
            "params": {
                "column": "d",
                "target_type": "numeric",
                "numeric_unit": "seconds",
            },
        }
    )

    result = apply_plan(plan, frame, _simple_approval(plan, frame))

    assert result.frame["d"].tolist() == [1767312000, 1767398400]


def test_preview_binding_rejects_different_frame() -> None:
    frame_a = pd.DataFrame({"name": ["  Ana  "], "value": ["1"]})
    frame_b = pd.DataFrame({"name": ["  Luis  "], "value": ["2"]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    preview_a = build_preview(plan, frame_a)
    approval = Approval(
        plan_id=plan.plan_id,
        content_hash=plan.content_hash,
        approved_by="tester",
        approved_at=datetime.now(),
        preview_hash=preview_a.preview_hash,
        frame_fingerprint=preview_a.frame_fingerprint,
    )

    with pytest.raises(ApprovalError):
        apply_plan(plan, frame_b, approval)


def test_preview_binding_rejects_changed_plan() -> None:
    frame = pd.DataFrame({"name": ["  Ana  "]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    preview = build_preview(plan, frame)
    changed = replace(plan, name="Otro plan")
    approval = Approval(
        plan_id=plan.plan_id,
        content_hash=plan.content_hash,
        approved_by="tester",
        approved_at=datetime.now(),
        preview_hash=preview.preview_hash,
        frame_fingerprint=preview.frame_fingerprint,
    )

    with pytest.raises(ApprovalError):
        apply_plan(changed, frame, approval)


def test_preview_binding_accepts_exact_preview() -> None:
    frame = pd.DataFrame({"name": ["  Ana  "]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    preview = build_preview(plan, frame)
    approval = Approval(
        plan_id=plan.plan_id,
        content_hash=plan.content_hash,
        approved_by="tester",
        approved_at=datetime.now(),
        preview_hash=preview.preview_hash,
        frame_fingerprint=preview.frame_fingerprint,
    )

    result = apply_plan(plan, frame, approval)

    assert result.frame.loc[0, "name"] == "Ana"
    assert plan.status == PlanStatus.APPLIED


def test_duplicate_columns_rejected_in_preview_and_apply() -> None:
    frame = pd.DataFrame([[1, 2]], columns=["x", "x"])
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["x"]}}
    )

    validation = validate_plan(plan, frame)
    assert not validation.passed
    assert any(issue.code == "DUPLICATE_COLUMNS" for issue in validation.errors)

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert any(
        issue.code == "DUPLICATE_COLUMNS" for issue in preview.validation.errors
    )

    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _simple_approval(plan, frame))
    assert plan.status == PlanStatus.FAILED


def test_plan_params_are_immutable_and_hash_stable() -> None:
    plan = _plan(
        {
            "operation_id": "convert_types",
            "params": {
                "column": "flag",
                "target_type": "boolean",
                "true_values": ["true"],
                "false_values": ["false"],
            },
        }
    )
    original_hash = plan.content_hash

    with pytest.raises(TypeError):
        plan.operations[0].params["columns"] = ["x"]
    with pytest.raises(AttributeError):
        plan.operations[0].params["true_values"].append("yes")

    reordered = create_plan(
        {
            "name": plan.name,
            "operations": [
                {
                    "operation_id": "convert_types",
                    "params": {
                        "false_values": ["false"],
                        "true_values": ["true"],
                        "target_type": "boolean",
                        "column": "flag",
                    },
                }
            ],
        }
    )

    assert plan.content_hash == original_hash
    assert reordered.content_hash == original_hash


def test_audit_sanitizes_unexpected_exception(
    monkeypatch,
) -> None:
    import dqt.pipeline.engine as engine_module

    def boom(*args, **kwargs):
        raise ValueError("SECRET_VALUE_123")

    monkeypatch.setattr(engine_module, "apply_operation", boom)

    frame = pd.DataFrame({"name": ["  Ana  "]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    store = AuditStore()

    with pytest.raises(TransformExecutionError) as excinfo:
        apply_plan(plan, frame, _simple_approval(plan, frame), audit_store=store)

    assert "SECRET_VALUE_123" not in str(excinfo.value)
    records = store.records()
    assert len(records) == 1
    assert records[0].status == "failed"
    assert "SECRET_VALUE_123" not in (records[0].error or "")
    assert plan.status == PlanStatus.FAILED


def test_preview_global_example_cap_and_masking() -> None:
    frame = pd.DataFrame({f"c{i}": [f"  {i}  "] for i in range(12)})
    plan = _plan(
        *[
            {"operation_id": "trim_whitespace", "params": {"columns": [f"c{i}"]}}
            for i in range(12)
        ]
    )

    preview = build_preview(
        plan, frame, max_examples=5, max_total_examples=10
    )
    assert len(preview.examples) == 10

    masked = build_preview(
        plan,
        frame,
        max_examples=5,
        max_total_examples=10,
        mask_examples=True,
    )
    assert len(masked.examples) == 10
    assert all(
        example.before == "***" and example.after == "***"
        for example in masked.examples
    )