"""Application service: read, profile, run rules and build a result."""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from ..config import ENGINE_VERSION, AnalysisConfig
from ..errors import DataQualityError, EmptyDatasetError
from ..ingestion import read_table
from ..models import Dataset, QualityResult
from ..profiling import build_data_diagnostics, missing_mask, profile_dataframe
from ..profiling.details import build_column_details
from ..quality import compute_quality_components
from ..rules.engine import run_rules


def analyze_dataset(
    dataset: Dataset,
    config: AnalysisConfig | None = None,
    *,
    content_hash: str | None = None,
) -> QualityResult:
    """Analyze an in-memory dataset without modifying it."""

    config = config or AnalysisConfig()
    frame = dataset.frame

    if frame.empty:
        raise EmptyDatasetError("El dataset no contiene filas o columnas.")
    if len(frame) > config.max_rows:
        raise DataQualityError(
            f"El dataset tiene {len(frame):,} filas y supera el límite de "
            f"{config.max_rows:,}."
        )

    shared_mask = missing_mask(frame)
    profiles = profile_dataframe(frame, mask=shared_mask)
    outcome = run_rules(frame, missing_mask=shared_mask)
    components = compute_quality_components(frame, outcome)
    details = build_column_details(frame, profiles, outcome.findings)
    diagnostics = build_data_diagnostics(
        frame, profiles, dataset.excel_structure, mask=shared_mask
    )

    return QualityResult(
        file_name=dataset.file_name,
        source_type=dataset.source_type,
        sheet=dataset.sheet,
        rows=int(len(frame)),
        columns=int(frame.shape[1]),
        column_profiles=profiles,
        findings=outcome.findings,
        components=components,
        generated_at=datetime.now().astimezone(),
        engine_version=ENGINE_VERSION,
        column_details=details,
        content_hash=content_hash,
        diagnostics=diagnostics,
    )


def _content_hash(source: str | Path | bytes) -> str:
    digest = hashlib.sha256()
    if isinstance(source, (str, Path)):
        with Path(source).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    else:
        digest.update(source)
    return digest.hexdigest()


def analyze_source_with_dataset(
    source: str | Path | bytes,
    *,
    file_name: str | None = None,
    source_type: str | None = None,
    sheet_name: str | None = None,
    config: AnalysisConfig | None = None,
) -> tuple[QualityResult, Dataset]:
    """Read a source and analyze it, also returning the in-memory dataset."""

    config = config or AnalysisConfig()
    if isinstance(source, (str, Path)):
        path = Path(source)
        file_name = file_name or path.name
        if source_type is None:
            suffix = path.suffix.lower()
            if suffix == ".csv":
                source_type = "csv"
            elif suffix == ".xlsx":
                source_type = "xlsx"
            else:
                raise DataQualityError("Formato no admitido. Usa un archivo CSV o XLSX.")
    else:
        if file_name is None:
            raise ValueError("file_name es obligatorio cuando la fuente es bytes.")
        if source_type is None:
            suffix = Path(file_name).suffix.lower()
            if suffix == ".csv":
                source_type = "csv"
            elif suffix == ".xlsx":
                source_type = "xlsx"
            else:
                raise DataQualityError("Formato no admitido. Usa un archivo CSV o XLSX.")

    dataset = read_table(
        source,
        file_name=file_name,
        source_type=source_type,
        sheet_name=sheet_name,
        max_file_bytes=config.max_file_bytes,
    )
    result = analyze_dataset(
        dataset,
        config=config,
        content_hash=_content_hash(source),
    )
    return result, dataset


def analyze_source(
    source: str | Path | bytes,
    *,
    file_name: str | None = None,
    source_type: str | None = None,
    sheet_name: str | None = None,
    config: AnalysisConfig | None = None,
) -> QualityResult:
    """Read a source path/bytes and analyze it in one step."""

    result, _ = analyze_source_with_dataset(
        source,
        file_name=file_name,
        source_type=source_type,
        sheet_name=sheet_name,
        config=config,
    )
    return result