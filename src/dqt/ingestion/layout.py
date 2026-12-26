"""Layout detection: header row and main sheet selection.

Single source of truth shared by the CSV reader, the Excel reader and the
generated cleaning script. The generated script embeds the *source* of these
functions (see ``layout_runtime_source``) so dry-run and exported .py cannot
diverge: both execute byte-identical logic.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

import pandas as pd

_NOTES_SHEET_TOKENS = (
    "audit",
    "notes",
    "notas",
    "readme",
    "instrucciones",
    "instructions",
    "log",
)
_SUMMARY_RE = re.compile(r"^\s*(?:total|subtotal|resumen|general)\b", re.IGNORECASE)
_FORMULA_SUM_RE = re.compile(r"^\s*=\s*(?:SUM|SUMA)\s*\(", re.IGNORECASE)


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value != value:  # NaN (pandas empty cell)
        return ""
    return str(value).strip()


def detect_header_row(
    rows: Sequence[Sequence[Any]],
    *,
    explicit_header_row: int | None = None,
    min_density: float = 0.55,
    max_cell_len: int = 80,
) -> int:
    """Return the 0-based index of the real header row.

    Skips title banners, subtitles and empty leading rows. A header row is the
    first row that is dense enough (>= ``min_density`` non-empty cells) and has
    no cell longer than ``max_cell_len`` characters (banners/subtitles are
    sparse prose, real headers are short tokens).

    If no row qualifies, a second pass accepts sparse headers (>=0.2 density,
    cells <=40 chars) — this covers sheets whose header only names a few
    columns (e.g. ``[None, "nombre", None]``) while still skipping long
    banner prose. Falls back to 0 only when nothing qualifies.
    """
    if explicit_header_row is not None:
        return max(0, int(explicit_header_row))

    total_cols = max((len(row) for row in rows), default=0)
    if total_cols == 0:
        return 0

    def _candidates(min_dens: float, max_len: int) -> int | None:
        for index, row in enumerate(rows):
            cells = [_cell_str(value) for value in row]
            non_empty = [cell for cell in cells if cell]
            if not non_empty:
                continue
            density = len(non_empty) / max(len(row), total_cols)
            longest = max(len(cell) for cell in non_empty)
            if density >= min_dens and longest <= max_len:
                return index
        return None

    found = _candidates(min_density, max_cell_len)
    if found is not None:
        # A sparse short-text row *above* a dense row is the real header only
        # when it looks like column tokens, not like a note/prose line.
        # Legit sparse headers: text sits in a column > 0 (notes live in A1)
        # and has no sentence punctuation (":", ";").
        for prior in range(found - 1, -1, -1):
            cells = [_cell_str(value) for value in rows[prior]]
            non_empty = [cell for cell in cells if cell]
            if not non_empty:
                # A blank row separates the dense block from anything above:
                # what's above is a note/title, not this table's header.
                break
            positions = [
                i for i, cell in enumerate(cells[: len(rows[found])]) if cell
            ]
            def _token_like(cell: str, pos: int) -> bool:
                if ":" in cell or ";" in cell:
                    return False
                if " " not in cell:  # single word: valid anywhere ("id", "nombre")
                    return bool(re.fullmatch(r"[^\W\d_][\w\u00c0-\u024f]*", cell))
                return pos > 0  # multi-word phrase: only valid above data (>A1)
            is_sparse_text = (
                len(non_empty) <= 2
                and all(_token_like(c, p) for c, p in zip(non_empty, positions))
                and max(len(c) for c in non_empty) <= 40
            )
            if is_sparse_text:
                return prior
            # Non-empty prior row that failed the sparse-text test: stop
            # scanning (a further-above row is a title block, not the header).
            break
        return found
    found = _candidates(0.2, 40)
    if found is not None:
        return found
    return 0


def drop_summary_rows(
    frame: Any,
    *,
    formula_row_positions: set[int] | None = None,
) -> tuple[Any, list[int]]:
    """Drop subtotal/summary rows and rows containing SUM/SUMA formula cells."""
    formula_rows = formula_row_positions or set()
    remove_positions: list[int] = []
    for position, row in enumerate(frame.itertuples(index=False, name=None)):
        cells = [_cell_str(value) for value in row]
        first_cell = cells[0] if cells else ""
        is_summary = bool(_SUMMARY_RE.search(first_cell))
        has_sum_formula = any(_FORMULA_SUM_RE.match(cell) for cell in cells)
        if position in formula_rows or is_summary or has_sum_formula:
            remove_positions.append(position)

    if not remove_positions:
        return frame.copy(), []
    removed = set(remove_positions)
    keep = [position for position in range(len(frame)) if position not in removed]
    return frame.iloc[keep].reset_index(drop=True), remove_positions


def _is_empty_cell(value: Any) -> bool:
    if value is None:
        return True
    try:
        if bool(pd.isna(value)):
            return True
    except (TypeError, ValueError):
        pass
    return isinstance(value, str) and not value.strip()


def drop_empty_rows(frame: Any) -> tuple[Any, list[int]]:
    """Drop rows whose cells are all null, empty, or whitespace-only."""
    empty_mask = frame.apply(
        lambda column: column.map(_is_empty_cell)
    ).all(axis=1)
    removed_positions = [
        position for position, is_empty in enumerate(empty_mask.tolist()) if is_empty
    ]
    if not removed_positions:
        return frame.copy(), []
    removed = set(removed_positions)
    keep = [position for position in range(len(frame)) if position not in removed]
    return frame.iloc[keep].reset_index(drop=True), removed_positions


def select_main_sheet(
    sheet_names: Sequence[str],
    *,
    explicit_sheet_name: str | None = None,
) -> str | None:
    """Pick the main data sheet, ignoring note/audit sheets.

    Explicit name wins (case-insensitive). Otherwise the first sheet whose name
    does not contain note-like tokens is returned.
    """
    names = [str(name) for name in sheet_names]
    if not names:
        return None
    if explicit_sheet_name is not None:
        target = str(explicit_sheet_name).casefold()
        for name in names:
            if name.casefold() == target:
                return name
        # Fall back to the first sheet when the explicit name does not match.
    for name in names:  # pragma: no cover - simple loop
        lowered = name.casefold()
        if not any(token in lowered for token in _NOTES_SHEET_TOKENS):
            return name
    return names[0]


def layout_runtime_source() -> str:
    """Return the Python source of the layout helpers for embedding.

    The generated cleaning script calls this at generation time so it runs the
    exact same detection code as the readers.
    """
    import inspect

    from .names import normalize_columns

    notes_def = (
        "_NOTES_SHEET_TOKENS = " + repr(tuple(_NOTES_SHEET_TOKENS)) + "\n\n\n"
        + "_SUMMARY_RE = re.compile(" + repr(_SUMMARY_RE.pattern) + ", re.IGNORECASE)\n"
        + "_FORMULA_SUM_RE = re.compile(" + repr(_FORMULA_SUM_RE.pattern) + ", re.IGNORECASE)\n\n\n"
    )
    return notes_def + "\n\n".join(
        inspect.getsource(fn)
        for fn in (
            _cell_str,
            detect_header_row,
            drop_summary_rows,
            _is_empty_cell,
            drop_empty_rows,
            select_main_sheet,
            normalize_columns,
        )
    )