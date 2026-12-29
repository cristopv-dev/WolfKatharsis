"""Tests for WolfKatharsis v2.0.0 Phase 3: plain-language catalog, category key guard, and script audit header."""

from __future__ import annotations

import ast
from datetime import datetime, timezone

import pandas as pd

from dqt.cleaning import generate_python_script, suggest_plan_from_result
from dqt.models import Finding, QualityComponents, QualityResult, Severity
from dqt.step_registry import FRIENDLY_RULE_CATALOG, describe_rule_friendly


def test_friendly_catalog_avoids_technical_jargon() -> None:
    forbidden = ("causal", "coerce", "nulos", "mcar", "mar/mnar", "snake_case", "nfkc")
    for rule_id, meta in FRIENDLY_RULE_CATALOG.items():
        combined = f"{meta['friendly_title']} {meta['plain_explanation']}".lower()
        for word in forbidden:
            assert word not in combined, f"Rule {rule_id!r} contains jargon {word!r}: {combined}"
        assert meta["effect"] in {"modify", "remove_rows", "flag", "review_only", "decision"}


def test_describe_rule_friendly_supports_prefixed_ids() -> None:
    meta = describe_rule_friendly("date_preference:order_date")
    assert meta["friendly_title"] == "¿Cómo se leen estas fechas?"
    assert meta["effect"] == "decision"


def test_city_is_not_suggested_as_standalone_duplicate_key() -> None:
    frame = pd.DataFrame(
        {
            "city": ["Madrid", "Madrid", "Sevilla", "Sevilla"],
            "order_id": ["1", "2", "3", "4"],
        }
    )
    result = QualityResult(
        file_name="demo.csv",
        source_type="csv",
        sheet=None,
        rows=4,
        columns=2,
        components=QualityComponents(
            score=90.0,
            missing_ratio=0.0,
            duplicate_ratio=0.0,
            invalid_type_ratio=0.0,
            consistency_ratio=0.0,
            missing_penalty=0.0,
            duplicate_penalty=0.0,
            invalid_type_penalty=0.0,
            consistency_penalty=0.0,
        ),
        findings=[
            Finding(
                code="POSSIBLE_DUPLICATE_KEY",
                rule_name="possible_duplicate_key",
                category="duplicates",
                column="city",
                severity=Severity.MEDIUM,
                affected_count=4,
                description="Repeated city",
                explanation="Repeated values in city",
                recommendation="Review",
                key_columns=["city"],
            )
        ],
        column_profiles=[],
        generated_at=datetime.now(timezone.utc),
        engine_version="2.0.0",
    )

    plan = suggest_plan_from_result(result, frame)
    assert ["city"] not in plan["flag_key_subsets"]
    assert ["city"] not in plan["available_key_subsets"]


def test_convert_types_example_formats_large_amount_without_scientific_notation() -> None:
    frame = pd.DataFrame({"gross_amount": ["$1.234.567,89", "$2.000,00"]})
    result = QualityResult(
        file_name="amounts.csv",
        source_type="csv",
        sheet=None,
        rows=2,
        columns=1,
        components=QualityComponents(
            score=90.0,
            missing_ratio=0.0,
            duplicate_ratio=0.0,
            invalid_type_ratio=0.0,
            consistency_ratio=0.0,
            missing_penalty=0.0,
            duplicate_penalty=0.0,
            invalid_type_penalty=0.0,
            consistency_penalty=0.0,
        ),
        findings=[
            Finding(
                code="INVALID_DATA_TYPE",
                rule_name="invalid_data_type",
                category="types",
                column="gross_amount",
                severity=Severity.HIGH,
                affected_count=2,
                description="Valores monetarios como texto",
                explanation="Se requieren números",
                recommendation="Convertir a numeric",
            )
        ],
        column_profiles=[],
        generated_at=datetime.now(timezone.utc),
        engine_version="2.0.0",
    )

    plan = suggest_plan_from_result(result, frame)
    rec = next(r for r in plan["recommendations"] if r["rule_id"] == "convert_types:gross_amount")
    assert rec["examples"][0] == {"before": "$1.234.567,89", "after": "1234567.89"}
    assert "e+" not in rec["examples"][0]["after"].lower()


def test_generate_python_script_audit_header_and_version_check() -> None:
    plan = {
        "operations": [],
        "schema_overrides": [
            {
                "column_index": 2,
                "source": "col_x\nprint('INJECTED')#",
                "decision": "keep_unmapped",
                "candidates": ["city", "region\n#"],
                "reason": "ambiguous",
            }
        ],
    }

    script = generate_python_script(
        plan,
        input_file="sample.csv",
        exported_at_utc="2026-12-29T15:00:00+00:00",
    )

    ast.parse(script)
    assert "app_version: 2.0.0" in script
    assert "rules_version: 1.6.0" in script
    assert "exported_at_utc: 2026-12-29T15:00:00+00:00" in script
    assert "[SCHEMA AUDIT]" in script
    assert "deliberately kept unmapped during review" in script
    assert "\nprint('INJECTED')#" not in script
    assert 'importlib.metadata' in script
    assert 'PackageNotFoundError' in script
    assert 'warnings.warn' in script


def test_resolve_schema_validation_and_end_to_end_audit() -> None:
    import pytest
    from fastapi import HTTPException
    import api_server
    from dqt.application.analyze import analyze_dataset
    from dqt.models import Dataset

    raw = pd.DataFrame(
        {
            "order_id": ["ORD-1", "ORD-2"],
            "dato_raro": ["SECRETO_UNICO_XYZ", "OTRO_SECRETO_99"],
            "gross_amount": ["100", "200"],
        }
    )
    ds = Dataset(frame=raw, file_name="sample.csv", source_type="csv", sheet=None)
    result = analyze_dataset(ds)

    api_server._STATE["raw_frame"] = raw.copy(deep=True)
    api_server._STATE["frame"] = raw.copy(deep=True)
    api_server._STATE["result"] = result
    api_server._STATE["schema_mapping"] = {}
    api_server._STATE["schema_overrides"] = []
    api_server._STATE["analysis_revision"] = 1

    # Mismatched source vs column_index -> HTTP 400
    with pytest.raises(HTTPException) as exc_src:
        api_server.resolve_schema(
            {"column_index": 1, "source": "no_existe", "decision": "keep_unmapped"}
        )
    assert exc_src.value.status_code == 400

    # Invalid decision -> HTTP 400
    with pytest.raises(HTTPException) as exc_dec:
        api_server.resolve_schema(
            {"column_index": 1, "source": "dato_raro", "decision": "campo_inventado"}
        )
    assert exc_dec.value.status_code == 400

    # Valid keep_unmapped -> increments revision and emits [SCHEMA AUDIT] in script
    resolved = api_server.resolve_schema(
        {
            "column_index": 1,
            "source": "dato_raro",
            "decision": "keep_unmapped",
            "candidates": ["city", "country"],
            "reason": "low_margin",
        }
    )
    assert resolved["analysis_revision"] == 2
    assert any(o["decision"] == "keep_unmapped" for o in resolved["schema_overrides"])

    script = api_server.export_clean_script({"operations": []})["script"]
    assert "[SCHEMA AUDIT]" in script
    assert "dato_raro" in script
    assert "SECRETO_UNICO_XYZ" not in script
    assert "OTRO_SECRETO_99" not in script

    # Changing a previous decision is allowed
    changed = api_server.resolve_schema(
        {
            "column_index": 1,
            "source": "dato_raro",
            "decision": "email",
            "candidates": ["email", "phone"],
            "reason": "manual_override",
        }
    )
    assert changed["analysis_revision"] == 3
    assert len(changed["schema_overrides"]) == 1
    assert changed["schema_overrides"][0]["decision"] == "email"
