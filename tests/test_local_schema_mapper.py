from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

from dqt.cleaning import generate_python_script, run_plan_on_copy
from dqt.ingestion import read_table
from dqt.ingestion import local_schema_mapper
from dqt.ingestion.layout import drop_empty_rows
from dqt.ingestion.local_schema_mapper import (
    infer_schema_mapping,
    select_header_row,
)


@pytest.mark.parametrize(
    ("source", "canonical", "values"),
    [
        ("razon_social", "full_name", ["Acme Ltda", "Grupo Norte SpA", "Sur S.A."]),
        ("nombre_cliente", "full_name", ["Ana Pérez", "Luis Soto", "María Díaz"]),
        ("empresa", "full_name", ["Acme Ltda", "Grupo Norte SpA", "Sur S.A."]),
        ("Ltda", "full_name", ["Acme Ltda", "Grupo Norte SpA", "Sur S.A."]),
        ("SpA", "full_name", ["Acme Ltda", "Grupo Norte SpA", "Sur S.A."]),
        ("S.A.", "full_name", ["Acme Ltda", "Grupo Norte SpA", "Sur S.A."]),
        ("comentarios", "notes", ["Ana trabaja en ventas", "Cliente pidió devolución"]),
        ("observaciones", "notes", ["Ana trabaja en ventas", "Cliente pidió devolución"]),
        ("notas", "notes", ["Ana trabaja en ventas", "Cliente pidió devolución"]),
        ("detalle", "notes", ["Ana trabaja en ventas", "Cliente pidió devolución"]),
        ("fec_emision", "order_date", ["2025-04-12", "2025-04-13"]),
        ("fecha_emision", "order_date", ["2025-04-12", "2025-04-13"]),
        ("fecha_documento", "order_date", ["2025-04-12", "2025-04-13"]),
        ("fec_doc", "order_date", ["2025-04-12", "2025-04-13"]),
        ("fecha_factura", "order_date", ["2025-04-12", "2025-04-13"]),
    ],
)
def test_direct_business_aliases_resolve_canonical_fields(
    source: str,
    canonical: str,
    values: list[str],
) -> None:
    mapped, metadata = infer_schema_mapping(
        pd.DataFrame({source: values}),
        use_embeddings=False,
    )

    assert metadata["mapping"] == {source: canonical}
    assert canonical in mapped.columns


def test_drop_empty_rows_removes_null_and_whitespace_only_records() -> None:
    frame = pd.DataFrame({
        "first": [None, " ", "kept", pd.NA],
        "second": [float("nan"), "\t", "value", ""],
    })

    cleaned, removed = drop_empty_rows(frame)

    assert removed == [0, 1, 3]
    assert cleaned.to_dict(orient="records") == [
        {"first": "kept", "second": "value"},
    ]


def test_multilingual_aliases_map_to_canonical_fields() -> None:
    frame = pd.DataFrame({
        "id_venta": ["Vta-001", "Vta-002", "Vta-003"],
        "monto_bruto": ["CLP 89.990", "$4,800.00", "4.800,00"],
        "fecha_orden": ["2025-04-12", "2025.04.13", "14/04/2025"],
        "correo": [
            "ana@example.cl",
            "luis@example.cl",
            "maria@example.cl",
        ],
        "Celular_Contacto": ["+56 9 1234 5678"] * 3,
        "codigo_moneda": ["CLP", "USD", "EUR"],
        "pais": ["Chile", "Perú", "México"],
    })

    mapped, metadata = infer_schema_mapping(frame, use_embeddings=False)

    assert {
        "order_id",
        "gross_amount",
        "order_date",
        "email",
        "phone",
        "currency",
        "country",
    }.issubset(mapped.columns)
    assert metadata["mapping"]["monto_bruto"] == "gross_amount"
    assert metadata["offline"] is True
    assert metadata["method"] == "offline-alias-and-content"


def test_invoice_date_alias_is_parsed_and_invalid_original_is_audited(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from dqt.cleaning import run_plan_on_copy, suggest_plan_from_result
    from dqt.application.analyze import analyze_dataset

    monkeypatch.setattr(
        local_schema_mapper,
        "_load_local_embedding_model",
        lambda: (None, None, "test_disabled"),
    )
    source = tmp_path / "invoice_dates.csv"
    source.write_text(
        "fec_emision\n2025-04-12\n2025.04.13\n2026-02-30\n",
        encoding="utf-8",
    )

    dataset = read_table(source, file_name=source.name)
    assert list(dataset.frame.columns) == ["order_date"]
    assert dataset.schema_mapping["mapping"] == {"fec_emision": "order_date"}

    result = analyze_dataset(dataset)
    plan = suggest_plan_from_result(result, dataset.frame)
    assert any(
        rule["column"] == "order_date"
        and rule["target_type"] == "datetime"
        and rule["on_error"] == "flag"
        for rule in plan["convert_rules"]
    )
    cleaned, _stats = run_plan_on_copy(dataset.frame, plan)

    assert cleaned["order_date"].iloc[:2].tolist() == ["2025-04-12", "2025-04-13"]
    assert pd.isna(cleaned["order_date"].iloc[2])
    raw_invalid = cleaned["order_date_raw_invalid"]
    assert pd.isna(raw_invalid.iloc[:2]).all()
    assert raw_invalid.iloc[2] == "2026-02-30"


def test_content_profiles_infer_identifying_columns_and_preserve_ambiguity() -> None:
    frame = pd.DataFrame({
        "field_a": ["a@example.cl", "b@example.cl", "c@example.cl"],
        "field_b": ["ARS", "MXN", "COP"],
        "field_c": ["Chile", "Perú", "Colombia"],
        "field_d": ["2025-04-12", "13/04/2025", "2025.04.14"],
    })

    mapped, metadata = infer_schema_mapping(frame, use_embeddings=False)

    assert "email" in mapped.columns
    assert "currency" in mapped.columns
    assert "country" in mapped.columns
    assert "field_d" in mapped.columns
    assert any(item["column"] == "field_d" for item in metadata["ambiguous"])


def test_header_selection_and_totals_removal_are_shared_with_generated_script(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        local_schema_mapper,
        "_load_local_embedding_model",
        lambda: (None, None, "test_disabled"),
    )
    source = tmp_path / "messy_sales.csv"
    source.write_text(
        "Reporte de ventas,,\n"
        "Filtro superior,,\n"
        "id_venta,monto_bruto,fecha_orden\n"
        "Vta-001,CLP 89.990,2025-04-12\n"
        ",,\n"
        "SUBTOTAL,,\n"
        "Vta-002,USD 2.50,2025-04-13\n",
        encoding="utf-8",
    )

    dataset = read_table(source, file_name=source.name)
    assert select_header_row([
        ["Reporte de ventas", "", ""],
        ["Filtro superior", "", ""],
        ["id_venta", "monto_bruto", "fecha_orden"],
    ]) == 2
    assert dataset.schema_mapping["header_row"] == 3
    assert dataset.schema_mapping["summary_rows_removed"] == 1
    assert dataset.schema_mapping["empty_rows_removed"] == 1
    assert list(dataset.frame.columns) == ["order_id", "gross_amount", "order_date"]
    assert len(dataset.frame) == 2

    plan = {"schema_mapping": dataset.schema_mapping}
    expected, _stats = run_plan_on_copy(dataset.frame, plan)
    script_path = tmp_path / "generated.py"
    output_path = tmp_path / "generated.csv"
    script_path.write_text(
        generate_python_script(plan, input_file=str(source)),
        encoding="utf-8",
    )
    process = subprocess.run(
        [sys.executable, str(script_path), str(source), str(output_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert process.returncode == 0, process.stderr
    actual = pd.read_csv(output_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    expected = expected.astype(str).replace("nan", "")
    pd.testing.assert_frame_equal(actual, expected, check_dtype=False)


def test_excel_formula_rows_are_removed_and_reproduced_by_script(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        local_schema_mapper,
        "_load_local_embedding_model",
        lambda: (None, None, "test_disabled"),
    )
    source = tmp_path / "formula_sales.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sales"
    sheet.append(["Reporte de ventas", None, None])
    sheet.append(["id_venta", "monto_bruto", "fecha_orden"])
    sheet.append(["Vta-001", "USD 25.00", "2025-04-12"])
    sheet.append([None, None, None])
    sheet.append([None, "=SUM(B3:B3)", None])
    workbook.save(source)

    dataset = read_table(source, file_name=source.name, sheet_name="Sales")

    assert dataset.schema_mapping["summary_rows_removed"] == 1
    assert dataset.schema_mapping["empty_rows_removed"] == 1
    assert len(dataset.frame) == 1
    assert dataset.frame.iloc[0]["gross_amount"] == "USD 25.00"

    script_path = tmp_path / "generated_excel.py"
    output_path = tmp_path / "generated_excel.csv"
    script_path.write_text(
        generate_python_script(
            {"schema_mapping": dataset.schema_mapping, "sheet_name": "Sales"},
            input_file=str(source),
        ),
        encoding="utf-8",
    )
    process = subprocess.run(
        [sys.executable, str(script_path), str(source), str(output_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    actual = pd.read_csv(output_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert actual.to_dict(orient="records") == [
        {
            "order_id": "Vta-001",
            "gross_amount": "USD 25.00",
            "order_date": "2025-04-12",
            "date_chronology_invalid": "False",
            "country_currency_mismatch": "False",
            "paid_non_positive_amount": "False",
            "flag_fuzzy_dup_entity": "False",
            "unit_price_outlier": "False",
        }
    ]


def test_generic_numeric_columns_are_not_guessed_as_quantities() -> None:
    frame = pd.DataFrame({"value": ["1", "2", "3"]})

    mapped, metadata = infer_schema_mapping(frame, use_embeddings=False)

    assert list(mapped.columns) == ["value"]
    assert metadata["mapping"] == {}
