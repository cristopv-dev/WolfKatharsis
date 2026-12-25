"""Excel (.xlsx) ingestion with sheet selection and header detection."""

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
from .layout import detect_header_row, select_main_sheet
from .names import normalize_columns
from .structure import inspect_excel_sheet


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


def _open_workbook(raw: bytes, *, read_only: bool = True):
    try:
        return load_workbook(io.BytesIO(raw), read_only=read_only, data_only=True)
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
    workbook = _open_workbook(raw, read_only=False)
    try:
        if not workbook.worksheets:
            raise EmptyDatasetError("El archivo Excel no contiene hojas.")

        sheet_titles = [worksheet.title for worksheet in workbook.worksheets]
        if sheet_name is None:
            chosen = select_main_sheet(sheet_titles)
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
                available = ", ".join(sheet_titles)
                raise SheetNotFoundError(
                    f"La hoja «{sheet_name}» no existe. Hojas disponibles: {available}."
                )
            chosen = matches[0].title
        sheet = next(
            ws for ws in workbook.worksheets if ws.title == chosen
        )

        try:
            structure = inspect_excel_sheet(workbook, sheet)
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
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                frame = pd.DataFrame()
            else:
                header_index = detect_header_row(rows)
                header_cells = rows[header_index]
                headers = [
                    f"Column_{idx + 1}" if col is None else col
                    for idx, col in enumerate(header_cells)
                ]
                data = rows[header_index + 1 :]
                frame = pd.DataFrame(data, columns=headers)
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