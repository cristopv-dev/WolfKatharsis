"""Tests for Fase 7.2: plans, preview, copy-only execution and metadata audit."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from dqt.audit.store import AuditStore
from dqt.pipeline.engine import (
    ApprovalError,
    TransformExecutionError,
    apply_plan,
    validate_after,
)
from dqt.pipeline.plan import (
    Approval,
    PlanStateError,
    cancel_plan,
    create_plan,
    validate_plan,
)
from dqt.preview import build_preview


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


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "name": ["  Ana  ", "Bé  co", None],
            "amount": ["1", "2", "3"],
        }
    )


def _plan(*operations: dict) -> object:
    return create_plan({"name": "Test plan", "operations": list(operations)})


def test_trim_does_not_mutate_original_and_apply_returns_copy() -> None:
    frame = _frame()
    before = frame.copy(deep=True)
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    result = apply_plan(plan, frame, _approval(plan, frame))

    pd.testing.assert_frame_equal(frame, before)
    assert result.frame is not frame
    assert result.frame.loc[0, "name"] == "Ana"
    assert result.frame.loc[1, "name"] == "Bé  co"
    assert plan.status.name == "APPLIED"
    assert result.plan is plan
    assert result.validation.passed


def test_preview_counts_match_apply() -> None:
    frame = _frame()
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}},
        {"operation_id": "convert_types", "params": {"column": "amount", "target_type": "numeric"}},
    )
    preview = build_preview(plan, frame)
    result = apply_plan(plan, frame, _approval(plan, frame))

    assert preview.error is None
    changed = frame.ne(result.frame) & ~(frame.isna() & result.frame.isna())
    assert preview.affected_cells == int(changed.to_numpy().sum())
    assert preview.affected_rows == int(changed.any(axis=1).sum())
    assert result.frame.loc[0, "amount"] == 1
    assert pd.api.types.is_numeric_dtype(result.frame["amount"])


def test_normalize_whitespace_and_unicode() -> None:
    frame = pd.DataFrame({"text": ["  A   B  ", "e\u0301"]})
    plan = _plan(
        {"operation_id": "normalize_whitespace", "params": {"columns": ["text"]}}
    )
    result = apply_plan(plan, frame, _approval(plan, frame))
    assert result.frame.loc[0, "text"] == "A B"

    unicode_plan = _plan(
        {
            "operation_id": "normalize_unicode",
            "params": {"columns": ["text"], "form": "NFKC"},
        }
    )
    unicode_result = apply_plan(
            unicode_plan, frame, _approval(unicode_plan, frame)
        )
    assert unicode_result.frame.loc[1, "text"] == "é"


def test_normalize_columns_and_collision_suffix() -> None:
    frame = pd.DataFrame({"A B": [1], "a b": [2], "  C  ": [3]})
    plan = _plan(
        {
            "operation_id": "normalize_columns",
            "params": {"columns": ["A B", "a b", "  C  "], "lowercase": True},
        }
    )
    validation = validate_plan(plan, frame)
    assert validation.passed
    assert any(issue.code == "COLUMN_COLLISION" for issue in validation.warnings)

    result = apply_plan(plan, frame, _approval(plan, frame))
    assert list(result.frame.columns) == ["a b", "a b_2", "c"]


def test_convert_types_numeric_datetime_boolean_text() -> None:
    frame = pd.DataFrame(
        {
            "number": ["1", "2", None, "4"],
            "date": ["2024-01-01", "2024-01-02", None, "2024-01-04"],
            "flag": ["true", "0", "no", None],
            "text": [1.0, 2.0, None, 3.0],
        }
    )
    plan = _plan(
        {"operation_id": "convert_types", "params": {"column": "number", "target_type": "numeric"}},
        {"operation_id": "convert_types", "params": {"column": "date", "target_type": "datetime"}},
        {
            "operation_id": "convert_types",
            "params": {
                "column": "flag",
                "target_type": "boolean",
                "true_values": ["true", "1"],
                "false_values": ["false", "0", "no"],
            },
        },
        {"operation_id": "convert_types", "params": {"column": "text", "target_type": "text"}},
    )
    result = apply_plan(plan, frame, _approval(plan, frame))
    assert pd.api.types.is_numeric_dtype(result.frame["number"])
    assert pd.api.types.is_datetime64_any_dtype(result.frame["date"])
    assert str(result.frame["flag"].dtype) == "boolean"
    assert result.frame.loc[0, "flag"] is True or result.frame.loc[0, "flag"] == True
    assert result.frame.loc[1, "flag"] == False
    assert result.frame.loc[2, "flag"] == False
    assert result.frame.loc[3, "flag"] is pd.NA
    assert result.frame.loc[0, "text"] == "1.0"


def test_invalid_parameters_and_missing_columns() -> None:
    frame = pd.DataFrame({"name": [" Ana "]})
    with pytest.raises(Exception):
        _plan({"operation_id": "trim_whitespace", "params": {"columns": []}})
    with pytest.raises(Exception):
        _plan({"operation_id": "trim_whitespace", "params": {"columns": ["name"], "extra": 1}})
    with pytest.raises(Exception):
        _plan({"operation_id": "unknown", "params": {}})

    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["missing"]}}
    )
    validation = validate_plan(plan, frame)
    assert not validation.passed
    assert any(issue.code == "COLUMN_MISSING" for issue in validation.errors)

    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert not preview.operations


def test_conversion_failure_aborts_and_records_metadata_only() -> None:
    frame = pd.DataFrame({"amount": ["1", "x"]})
    plan = _plan(
        {"operation_id": "convert_types", "params": {"column": "amount", "target_type": "numeric"}}
    )
    preview = build_preview(plan, frame)
    assert preview.error is not None
    assert "No se pudieron convertir" in preview.error

    store = AuditStore()
    before = frame.copy(deep=True)
    with pytest.raises(TransformExecutionError):
        apply_plan(plan, frame, _approval(plan, frame), audit_store=store)
    pd.testing.assert_frame_equal(frame, before)
    records = store.records()
    assert len(records) == 1
    assert records[0].status == "failed"
    assert records[0].rows_after is None
    assert "x" not in (records[0].error or "")


def test_cancel_plan_blocks_execution() -> None:
    frame = _frame()
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    cancelled = cancel_plan(plan)
    assert cancelled.status.name == "CANCELLED"
    with pytest.raises(PlanStateError):
        apply_plan(cancelled, frame, _approval(cancelled, frame))
    pd.testing.assert_frame_equal(frame, _frame())


def test_approval_must_match_current_plan_version() -> None:
    frame = _frame()
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    preview = build_preview(plan, frame)
    changed = replace_plan_name(plan, "Other name")
    with pytest.raises(ApprovalError):
        apply_plan(changed, frame, _approval(plan, frame))
    with pytest.raises(ApprovalError):
        apply_plan(
            plan,
            frame,
            Approval(
                "",
                plan.content_hash,
                "tester",
                datetime.now(),
                preview.preview_hash,
                preview.frame_fingerprint,
            ),
        )
    with pytest.raises(ApprovalError):
        apply_plan(
            plan,
            frame,
            Approval(
                plan.plan_id,
                plan.content_hash,
                "  ",
                datetime.now(),
                preview.preview_hash,
                preview.frame_fingerprint,
            ),
        )


def replace_plan_name(plan, name: str):
    from dataclasses import replace

    return replace(plan, name=name)


def test_audit_contains_no_cell_values() -> None:
    frame = pd.DataFrame({"name": ["SECRET_VALUE", "  Other  "]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    store = AuditStore()
    result = apply_plan(plan, frame, _approval(plan, frame), audit_store=store)
    records = store.records()
    assert len(records) == 1
    serialized = json.dumps([asdict(record) for record in records], default=str)
    assert "SECRET_VALUE" not in serialized
    assert records[0].status == "applied"
    assert records[0].rows_after == 2
    assert records[0].cells_after == 2
    assert result.plan.status.name == "APPLIED"


def test_audit_sqlite_metadata_only(tmp_path) -> None:
    frame = pd.DataFrame({"name": ["SECRET_VALUE", "  Other  "]})
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
    )
    store = AuditStore(tmp_path / "audit.db")
    apply_plan(plan, frame, _approval(plan, frame), audit_store=store)
    records = store.records()
    assert len(records) == 1
    serialized = json.dumps([asdict(record) for record in records], default=str)
    assert "SECRET_VALUE" not in serialized
    store.close()


def test_validate_after_detects_shape_missing_or_value_changes() -> None:
    before = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    plan = _plan({"operation_id": "trim_whitespace", "params": {"columns": ["b"]}})
    bad_rows = pd.DataFrame({"a": [1], "b": ["x"]})
    bad_missing = pd.DataFrame({"a": [1, None], "b": ["x", "y"]})
    bad_values = pd.DataFrame({"a": [2, 1], "b": ["x", "y"]})
    assert not validate_after(plan, before, bad_rows).passed
    assert not validate_after(plan, before, bad_missing).passed
    assert not validate_after(plan, before, bad_values).passed


def test_composition_of_multiple_operations() -> None:
    frame = pd.DataFrame(
        {
            "name": ["  Ana  ", " Luis  "],
            "amount": ["10", "20"],
        }
    )
    plan = _plan(
        {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}},
        {"operation_id": "convert_types", "params": {"column": "amount", "target_type": "numeric"}},
    )
    preview = build_preview(plan, frame)
    result = apply_plan(plan, frame, _approval(plan, frame))
    assert preview.error is None
    assert result.frame.loc[0, "name"] == "Ana"
    assert result.frame.loc[1, "name"] == "Luis"
    assert result.frame["amount"].tolist() == [10, 20]
    pd.testing.assert_frame_equal(frame, pd.DataFrame({"name": ["  Ana  ", " Luis  "], "amount": ["10", "20"]}))


def test_app_transformations_preview_and_apply_on_copy(tmp_path, monkeypatch) -> None:
    from tests.test_app import _app, _go_to, _text

    at = _app(tmp_path, monkeypatch)
    _go_to(at, "Analizar datos")

    frame = pd.DataFrame(
        {
            "name": ["  Ana  ", "Bé  co", None],
            "amount": ["1", "2", "3"],
        }
    )
    content = frame.to_csv(index=False).encode("utf-8")
    at.file_uploader[0].set_value([("transforms.csv", content, "text/csv")])
    at.run()
    next(
        button for button in at.button if button.label == "Ejecutar análisis"
    ).click().run()
    assert not at.exception

    _go_to(at, "Transformaciones")
    area = next(widget for widget in at.text_area if widget.label == "JSON del plan")
    area.set_value(
        json.dumps(
            {
                "name": "Limpiar nombre",
                "operations": [
                    {"operation_id": "trim_whitespace", "params": {"columns": ["name"]}}
                ],
            }
        )
    )
    at.run()
    next(
        button
        for button in at.button
        if button.label == "Crear plan y previsualizar"
    ).click().run()
    assert not at.exception
    assert "potencialmente afectadas" in _text(at)

    name_input = next(
        widget for widget in at.text_input if widget.label == "Nombre para aprobar"
    )
    name_input.set_value("tester")
    at.run()
    confirmation = next(
        widget
        for widget in at.checkbox
        if widget.label.startswith("Aprobé la ejecución")
    )
    confirmation.set_value(True)
    at.run()
    next(
        button for button in at.button if button.label == "Aplicar sobre copia"
    ).click().run()

    text = _text(at)
    assert "Plan aplicado sobre una copia." in text
    assert "El DataFrame original no se modificó." in text
    assert not at.exception