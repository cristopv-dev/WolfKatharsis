"""Excel (.xlsx) ingestion with sheet selection."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from ..config import MAX_FILE_BYTES
from ..errors import (
    EmptyDatasetError,
    FileTooLargeError,
    ReadFileError,
    SheetNotFoundError,
)
from ..models import Dataset, ExcelStructure
from .names import normalize_columns
from .structure import inspect_excel_structure


def _read_raw(source: str | Path | bytes, *, max_file_bytes: int) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
    else:
        path = Path(source)
        try:
            raw = path.read_bytes()
        except FileNotFoundError as exc:
            raise ReadFileError(f"No se encontró el archivo: {path.name}") from exc
        except OSError as exc:
            raise ReadFileError(f"No se pudo leer el archivo: {path.name}") from exc

    if not raw:
        raise EmptyDatasetError("El archivo está vacío.")
    if len(raw) > max_file_bytes:
        raise FileTooLargeError(
            "El archivo supera el tamaño máximo permitido "
            f"({max_file_bytes / (1024 * 1024):.1f} MB)."
        )
    return raw


def _open_workbook(raw: bytes):
    try:
        return load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except (InvalidFileException, KeyError, OSError, zipfile.BadZipFile) as exc:
        raise ReadFileError(f"No se pudo abrir el archivo Excel: {exc}") from exc
    except Exception as exc:
        raise ReadFileError(f"No se pudo abrir el archivo Excel: {exc}") from exc


def excel_sheet_names(
    source: str | Path | bytes,
    *,
    file_name: str,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> list[str]:
    """Return the worksheet names without loading all cell values."""

    raw = _read_raw(source, max_file_bytes=max_file_bytes)
    workbook = _open_workbook(raw)
    try:
        if not workbook.worksheets:
            raise EmptyDatasetError("El archivo Excel no contiene hojas.")
        return [worksheet.title for worksheet in workbook.worksheets]
    finally:
        workbook.close()


def read_excel(
    source: str | Path | bytes,
    *,
    file_name: str,
    sheet_name: str | None = None,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> Dataset:
    """Read one Excel sheet into memory without modifying the source."""

    raw = _read_raw(source, max_file_bytes=max_file_bytes)
    workbook = _open_workbook(raw)
    try:
        if not workbook.worksheets:
            raise EmptyDatasetError("El archivo Excel no contiene hojas.")

        if sheet_name is None:
            sheet = workbook.worksheets[0]
        else:
            matches = [
                worksheet
                for worksheet in workbook.worksheets
                if worksheet.title == sheet_name
            ]
            if not matches:
                matches = [
                    worksheet
                    for worksheet in workbook.worksheets
                    if worksheet.title.casefold() == sheet_name.casefold()
                ]
            if not matches:
                available = ", ".join(worksheet.title for worksheet in workbook.worksheets)
                raise SheetNotFoundError(
                    f"La hoja «{sheet_name}» no existe. Hojas disponibles: {available}."
                )
            sheet = matches[0]

        try:
            structure = inspect_excel_structure(raw, sheet.title)
        except Exception:
            structure = ExcelStructure(
                sheet=sheet.title,
                max_row=0,
                max_column=0,
                merged_range_count=0,
                notes=(
                    "No se pudo inspeccionar la estructura del libro; "
                    "los datos se leyeron igualmente.",
                ),
            )

        try:
            frame = pd.read_excel(
                io.BytesIO(raw),
                sheet_name=sheet.title,
                header=0,
                engine="openpyxl",
            )
        except Exception as exc:
            raise ReadFileError(f"No se pudo leer la hoja «{sheet.title}»: {exc}") from exc
    finally:
        workbook.close()

    if frame.shape[1] == 0:
        raise EmptyDatasetError("La hoja no tiene columnas.")
    if frame.shape[0] == 0:
        raise EmptyDatasetError(f"La hoja «{sheet.title}» no contiene filas de datos.")

    return Dataset(
        frame=normalize_columns(frame),
        source_type="xlsx",
        file_name=file_name,
        sheet=sheet.title,
        encoding=None,
        delimiter=None,
        excel_structure=structure,
    )