"""CSV ingestion with encoding, delimiter and header detection."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pandas as pd

from ..config import MAX_FILE_BYTES
from ..errors import (
    EmptyDatasetError,
    FileTooLargeError,
    ReadFileError,
)
from ..models import Dataset
from .layout import detect_header_row
from .names import normalize_columns

ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
DELIMITER_CANDIDATES = (",", ";", "\t", "|")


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


def _decode(raw: bytes) -> tuple[str, str]:
    for encoding in ENCODINGS:
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    # latin-1 decodes any byte sequence; this is a last-resort fallback.
    return raw.decode("latin-1", errors="replace"), "latin-1"


def _detect_delimiter(text: str) -> str:
    sample = text[:65536]
    try:
        return csv.Sniffer().sniff(sample, delimiters="".join(DELIMITER_CANDIDATES)).delimiter
    except csv.Error:
        pass

    lines = [line for line in sample.splitlines() if line.strip()][:5]
    if not lines:
        return ","

    scores = {
        delimiter: sum(line.count(delimiter) for line in lines)
        for delimiter in DELIMITER_CANDIDATES
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else ","


def read_csv(
    source: str | Path | bytes,
    *,
    file_name: str,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> Dataset:
    """Read a CSV file into memory without modifying the source."""

    raw = _read_raw(source, max_file_bytes=max_file_bytes)
    text, encoding = _decode(raw)
    delimiter = _detect_delimiter(text)

    try:
        raw_frame = pd.read_csv(
            io.StringIO(text),
            sep=delimiter,
            dtype=str,
            keep_default_na=False,
            na_values=[""],
            engine="c",
            header=None,
        )
    except (pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise ReadFileError(f"No se pudo interpretar el CSV: {exc}") from exc
    except Exception as exc:  # pragma: no cover - defensive catch for parser variants
        raise ReadFileError(f"No se pudo leer el CSV: {exc}") from exc

    if raw_frame.shape[1] == 0:
        raise EmptyDatasetError("El CSV no tiene columnas.")

    rows = raw_frame.astype(object).values.tolist()
    header_index = detect_header_row(rows)
    headers = [
        f"Column_{idx + 1}"
        if col is None
        or (isinstance(col, float) and col != col)
        or str(col).strip() == ""
        else col
        for idx, col in enumerate(rows[header_index])
    ]
    hex_padding = max(0, raw_frame.shape[1] - len(headers))
    headers = headers + [f"Column_{raw_frame.shape[1] - hex_padding + i + 1}" for i in range(hex_padding)]
    data = rows[header_index + 1 :]
    frame = pd.DataFrame(data, columns=headers)

    if frame.shape[0] == 0:
        raise EmptyDatasetError("El CSV no contiene filas de datos.")

    return Dataset(
        frame=normalize_columns(frame),
        source_type="csv",
        file_name=file_name,
        sheet=None,
        encoding=encoding,
        delimiter=delimiter,
    )