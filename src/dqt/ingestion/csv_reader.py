"""CSV ingestion with encoding, delimiter and header detection."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import clevercsv
import pandas as pd

from ..config import MAX_FILE_BYTES
from ..errors import (
    EmptyDatasetError,
    FileTooLargeError,
    ReadFileError,
)
from ..models import Dataset
from .local_schema_mapper import prepare_ingested_frame, select_header_row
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
        dialect = clevercsv.Sniffer().sniff(
            sample, delimiters=DELIMITER_CANDIDATES
        )
        if dialect is not None and dialect.delimiter in DELIMITER_CANDIDATES:
            return dialect.delimiter
    except Exception:
        pass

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
    dialect = None
    try:
        dialect = clevercsv.Sniffer().sniff(
            text[:65536], delimiters=DELIMITER_CANDIDATES
        )
        if dialect is None:
            raise ValueError("CleverCSV no detectó un dialecto.")
        parsed_rows = list(
            clevercsv.reader(io.StringIO(text), dialect=dialect)
        )
        if not parsed_rows:
            raise pd.errors.EmptyDataError("El CSV no contiene filas.")
        width = max(len(row) for row in parsed_rows)
        padded_rows = [
            row + [""] * (width - len(row))
            for row in parsed_rows
        ]
        raw_frame = pd.DataFrame(padded_rows).replace("", pd.NA)
        delimiter = dialect.delimiter
    except Exception as clever_error:
        delimiter = _detect_delimiter(text)
        try:
            raw_frame = pd.read_csv(
                io.StringIO(text),
                sep=delimiter,
                dtype=str,
                keep_default_na=False,
                na_values=[""],
                engine="python",
                quotechar=(dialect.quotechar if dialect is not None else '"'),
                escapechar=(
                    dialect.escapechar
                    if dialect is not None and dialect.escapechar
                    else None
                ),
                header=None,
            )
        except (pd.errors.EmptyDataError, pd.errors.ParserError) as pandas_error:
            raise ReadFileError(
                "No se pudo interpretar el CSV con CleverCSV ni Pandas: "
                f"{clever_error}; {pandas_error}"
            ) from pandas_error
        except Exception as pandas_error:  # pragma: no cover - parser fallback variants
            raise ReadFileError(
                f"No se pudo leer el CSV: {pandas_error}"
            ) from pandas_error

    if raw_frame.shape[1] == 0:
        raise EmptyDatasetError("El CSV no tiene columnas.")

    rows = raw_frame.astype(object).values.tolist()
    header_index = select_header_row(rows)
    headers = [
        f"Column_{idx + 1}"
        if col is None
        or pd.isna(col)
        or (isinstance(col, float) and col != col)
        or str(col).strip() == ""
        else col
        for idx, col in enumerate(rows[header_index])
    ]
    hex_padding = max(0, raw_frame.shape[1] - len(headers))
    headers = headers + [f"Column_{raw_frame.shape[1] - hex_padding + i + 1}" for i in range(hex_padding)]
    data = rows[header_index + 1 :]
    frame = pd.DataFrame(data, columns=headers)
    frame, schema_mapping = prepare_ingested_frame(
        normalize_columns(frame),
        header_row=header_index + 1,
    )

    if frame.shape[0] == 0:
        raise EmptyDatasetError(
            "El CSV no contiene filas de datos después de quitar resúmenes y totales."
        )

    return Dataset(
        frame=frame,
        source_type="csv",
        file_name=file_name,
        sheet=None,
        encoding=encoding,
        delimiter=delimiter,
        schema_mapping=schema_mapping,
    )