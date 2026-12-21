"""Tests for Excel ingestion."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from dqt.errors import EmptyDatasetError, ReadFileError, SheetNotFoundError
from dqt.ingestion import excel_sheet_names, read_table


def _book(path: Path) -> Path:
    workbook = Workbook()
    ventas = workbook.active
    ventas.title = "Ventas"
    ventas.append(["id", "nombre", "importe"])
    ventas.append([1, "Ana", 100])
    ventas.append([2, "Luis", 200])

    clientes = workbook.create_sheet("Clientes")
    clientes.append(["id", "ciudad"])
    clientes.append([1, "Madrid"])

    vacia = workbook.create_sheet("Vacia")
    vacia.append(["a", "b"])

    unnamed = workbook.create_sheet("SinNombres")
    unnamed.append([None, "nombre", None])
    unnamed.append([1, "Ana", 2])

    workbook.save(path)
    return path


def test_excel_default_sheet(tmp_path: Path) -> None:
    path = _book(tmp_path / "book.xlsx")

    dataset = read_table(path, file_name="book.xlsx")

    assert dataset.sheet == "Ventas"
    assert dataset.frame.shape == (2, 3)
    assert dataset.frame.loc[0, "nombre"] == "Ana"


def test_excel_selected_sheet(tmp_path: Path) -> None:
    path = _book(tmp_path / "book.xlsx")

    dataset = read_table(path, file_name="book.xlsx", sheet_name="Clientes")

    assert dataset.sheet == "Clientes"
    assert dataset.frame.shape == (1, 2)
    assert dataset.frame.loc[0, "ciudad"] == "Madrid"


def test_excel_missing_sheet(tmp_path: Path) -> None:
    path = _book(tmp_path / "book.xlsx")

    with pytest.raises(SheetNotFoundError) as excinfo:
        read_table(path, file_name="book.xlsx", sheet_name="NoExiste")

    message = str(excinfo.value)
    assert "NoExiste" in message
    assert "Ventas" in message


def test_excel_unnamed_columns(tmp_path: Path) -> None:
    path = _book(tmp_path / "book.xlsx")

    dataset = read_table(path, file_name="book.xlsx", sheet_name="SinNombres")

    assert list(dataset.frame.columns) == ["Column_1", "nombre", "Column_3"]


def test_excel_empty_sheet(tmp_path: Path) -> None:
    path = _book(tmp_path / "book.xlsx")

    with pytest.raises(EmptyDatasetError):
        read_table(path, file_name="book.xlsx", sheet_name="Vacia")


def test_excel_invalid_file(tmp_path: Path) -> None:
    path = tmp_path / "not_excel.xlsx"
    path.write_bytes("esto no es un workbook".encode("utf-8"))

    with pytest.raises(ReadFileError):
        read_table(path, file_name="not_excel.xlsx")


def test_excel_sheet_names(tmp_path: Path) -> None:
    path = _book(tmp_path / "book.xlsx")

    assert excel_sheet_names(path, file_name="book.xlsx") == [
        "Ventas",
        "Clientes",
        "Vacia",
        "SinNombres",
    ]