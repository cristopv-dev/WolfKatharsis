"""Ingestion public API."""

from __future__ import annotations

from pathlib import Path

from ..config import MAX_FILE_BYTES
from ..errors import UnsupportedFormatError
from ..models import Dataset
from .csv_reader import read_csv
from .excel_reader import excel_sheet_names, read_excel

SUPPORTED_TYPES = ("csv", "xlsx")


def read_table(
    source: str | Path | bytes,
    *,
    file_name: str,
    source_type: str | None = None,
    sheet_name: str | None = None,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> Dataset:
    """Read a CSV or XLSX source into a :class:`Dataset`."""

    suffix = Path(file_name).suffix.lower()
    if source_type is None:
        if suffix == ".csv":
            source_type = "csv"
        elif suffix == ".xlsx":
            source_type = "xlsx"
        else:
            raise UnsupportedFormatError(
                "Formato no admitido. Usa un archivo CSV o XLSX."
            )

    if source_type not in SUPPORTED_TYPES:
        raise UnsupportedFormatError("Formato no admitido. Usa un archivo CSV o XLSX.")

    if source_type == "csv":
        return read_csv(
            source,
            file_name=file_name,
            max_file_bytes=max_file_bytes,
        )

    return read_excel(
        source,
        file_name=file_name,
        sheet_name=sheet_name,
        max_file_bytes=max_file_bytes,
    )


__all__ = ["read_table", "excel_sheet_names", "read_csv", "read_excel"]