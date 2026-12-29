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
