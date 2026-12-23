"""Structural inspection for XLSX sheets.

The reader still uses the first row as the header, as before. This module only
records observable structure (merged cells, sparse leading rows, blank headers,
possible separator rows) so the diagnostics layer can warn about files that may
need a manual layout review. It never changes the parsed data.
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from ..models import ExcelStructure


def _non_empty_count(values: tuple[object, ...]) -> int:
    return sum(
        1
        for value in values
        if value is not None and str(value).strip() != ""
    )


def inspect_excel_sheet(workbook: object, sheet: Worksheet) -> ExcelStructure:
    """Return structural metadata for one worksheet."""

    max_row = int(sheet.max_row or 0)
    max_column = int(sheet.max_column or 0)
    if max_row == 0 or max_column == 0:
        return ExcelStructure(
            sheet=sheet.title,
            max_row=max_row,
            max_column=max_column,
            merged_range_count=0,
            notes=("La hoja no tiene celdas utilizables.",),
        )

    ranges: Any = sheet.merged_cells.ranges
    merged_ranges_list = list(ranges)
    merged_range_count = len(merged_ranges_list)
    merged_ranges = tuple(
        (
            int(rng.min_row),
            int(rng.min_col),
            int(rng.max_row),
            int(rng.max_col),
        )
        for rng in merged_ranges_list[:20]
    )

    header_values = next(
        sheet.iter_rows(min_row=1, max_row=1, values_only=True),
        (),
    )
    headers = tuple(header_values) + (None,) * max(
        0, max_column - len(header_values)
    )
    blank_headers = tuple(
        position
        for position, value in enumerate(headers, start=1)
        if value is None or str(value).strip() == ""
    )

    from collections import Counter

    named_headers = [
        str(value).strip()
        for value in headers
        if value is not None and str(value).strip() != ""
    ]
    duplicate_headers = tuple(
        name
        for name, count in Counter(named_headers).items()
        if count > 1
    )

    possible_title_rows = 0
    for values in sheet.iter_rows(
        min_row=1,
        max_row=min(max_row, 20),
        values_only=True,
    ):
        if _non_empty_count(values) == 0:
            break
        if _non_empty_count(values) < max_column * 0.5:
            possible_title_rows += 1
        else:
            break

    separator_rows: list[int] = []
    seen_separator = False
    for row_index, values in enumerate(
        sheet.iter_rows(
            min_row=2,
            max_row=min(max_row, 200),
            values_only=True,
        ),
        start=2,
    ):
        if _non_empty_count(values) == 0:
            separator_rows.append(row_index)
            seen_separator = True
        elif seen_separator:
            break

    notes: list[str] = []
    if merged_range_count:
        notes.append(f"Celdas combinadas detectadas: {merged_range_count}.")
    if possible_title_rows:
        notes.append(
            "Posibles filas de título antes de la cabecera: "
            f"{possible_title_rows}."
        )
    if blank_headers:
        notes.append(
            "Encabezados vacíos en columnas: "
            f"{', '.join(str(position) for position in blank_headers)}."
        )
    if duplicate_headers:
        notes.append(
            "Encabezados duplicados: "
            f"{', '.join(duplicate_headers)}."
        )
    if separator_rows:
        notes.append(
            "Posibles varias tablas separadas por filas vacías en: "
            f"{', '.join(str(row) for row in separator_rows)}."
        )
    if not notes:
        notes.append("Sin señales estructurales automáticas en la hoja.")

    return ExcelStructure(
        sheet=sheet.title,
        max_row=max_row,
        max_column=max_column,
        merged_range_count=merged_range_count,
        merged_ranges=merged_ranges,
        possible_title_rows=possible_title_rows,
        blank_headers=blank_headers,
        duplicate_headers=duplicate_headers,
        separator_rows=tuple(separator_rows),
        possible_multiple_tables=bool(separator_rows),
        notes=tuple(notes),
    )


def inspect_excel_structure(raw: bytes, sheet_name: str) -> ExcelStructure:
    """Inspect a sheet in a normal (non read-only) workbook.

    ReadOnlyWorksheet objects do not expose merged-cell metadata, so the
    structural pass uses a normal workbook and closes it immediately. The data
    read still happens through the existing read-only path.
    """

    workbook = load_workbook(io.BytesIO(raw), read_only=False, data_only=True)
    try:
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
            raise KeyError(sheet_name)
        return inspect_excel_sheet(workbook, matches[0])
    finally:
        workbook.close()