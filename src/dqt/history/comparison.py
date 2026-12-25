"""History comparisons and evolution, independent of the web frontend."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from ..storage.history import HistoryAnalysis, HistoryFinding, HistoryRecord


@dataclass(frozen=True)
class ComparisonScope:
    allowed: bool
    reason: str
    same_content: bool | None
    family: str


@dataclass(frozen=True)
class ComponentChange:
    key: str
    label: str
    left: float | None
    right: float | None
    delta: float | None
    direction: str


@dataclass(frozen=True)
class ComparisonResult:
    scope: ComparisonScope
    score_left: float
    score_right: float
    score_delta: float
    components: tuple[ComponentChange, ...]
    new: tuple[HistoryFinding, ...]
    resolved: tuple[HistoryFinding, ...]
    persistent: tuple[HistoryFinding, ...]
    changed_persistent: tuple[HistoryFinding, ...]
    counts: dict[str, int]


@dataclass(frozen=True)
class EvolutionSeries:
    family: str
    records: tuple[HistoryRecord, ...]


def dataset_family(record: HistoryRecord) -> str:
    """Return the file/sheet family used for evolution grouping."""

    return f"{record.file_name}|{record.sheet or ''}"


def dataset_label(record: HistoryRecord) -> str:
    sheet = f" · hoja {record.sheet}" if record.sheet else ""
    return f"{record.file_name}{sheet}"


def compare_scope(left: HistoryRecord, right: HistoryRecord) -> ComparisonScope:
    """Decide whether two analyses can be compared as the same dataset/version."""

    family = dataset_family(left)
    if left.content_hash and right.content_hash:
        if left.content_hash == right.content_hash:
            return ComparisonScope(
                allowed=True,
                reason=(
                    "Mismo contenido: es la misma versión del dataset. "
                    "Si el nombre o la hoja difieren, el contenido es idéntico."
                ),
                same_content=True,
                family=family,
            )
        if left.file_name == right.file_name and left.sheet == right.sheet:
            return ComparisonScope(
                allowed=True,
                reason=(
                    "Misma base con versión modificada: el contenido cambió, "
                    "por eso se comparan como versiones del mismo archivo/hoja."
                ),
                same_content=False,
                family=family,
            )
        return ComparisonScope(
            allowed=False,
            reason=(
                "Los contenidos son distintos y los archivos/hojas también "
                "lo son; no se comparan como una evolución real."
            ),
            same_content=False,
            family=family,
        )

    if left.file_name == right.file_name and left.sheet == right.sheet:
        return ComparisonScope(
            allowed=True,
            reason=(
                "No hay hash completo en al menos un registro; se comparan "
                "por archivo/hoja. La comparación de versiones exactas no "
                "puede confirmarse."
            ),
            same_content=None,
            family=family,
        )

    return ComparisonScope(
        allowed=False,
        reason=(
            "Los archivos/hojas son distintos; no se comparan como una "
            "evolución real del mismo dataset."
        ),
        same_content=None,
        family=family,
    )


def _component_specs() -> tuple[tuple[str, str, str], ...]:
    return (
        ("score", "Quality Score", "higher"),
        ("missing_ratio", "Faltantes (proporción)", "lower"),
        ("duplicate_ratio", "Duplicados (proporción)", "lower"),
        ("invalid_type_ratio", "Tipos inválidos (proporción)", "lower"),
        ("consistency_ratio", "Consistencia (proporción)", "lower"),
    )


def _direction(left: float | None, right: float | None, mode: str) -> str:
    if left is None or right is None:
        return "sin datos"
    if abs(left - right) < 1e-12:
        return "sin cambios"
    if mode == "higher":
        return "mejoró" if right > left else "empeoró"
    return "mejoró" if right < left else "empeoró"


def compare_analyses(
    left: HistoryAnalysis,
    right: HistoryAnalysis,
) -> ComparisonResult:
    """Compare score, dimensions and incident persistence between two analyses."""

    scope = compare_scope(left.record, right.record)
    left_score = float(left.record.score)
    right_score = float(right.record.score)
    left_components = left.components
    right_components = right.components

    changes: list[ComponentChange] = []
    for key, label, mode in _component_specs():
        left_value = left_components.get(key)
        right_value = right_components.get(key)
        if key == "score":
            left_value = left_score
            right_value = right_score
        delta = (
            None
            if left_value is None or right_value is None
            else right_value - left_value
        )
        changes.append(
            ComponentChange(
                key=key,
                label=label,
                left=left_value,
                right=right_value,
                delta=delta,
                direction=_direction(left_value, right_value, mode),
            )
        )

    left_findings = {finding.fingerprint: finding for finding in left.findings}
    right_findings = {finding.fingerprint: finding for finding in right.findings}
    new_fingerprints = right_findings.keys() - left_findings.keys()
    resolved_fingerprints = left_findings.keys() - right_findings.keys()
    persistent_fingerprints = left_findings.keys() & right_findings.keys()

    new = tuple(
        sorted(
            (right_findings[key] for key in new_fingerprints),
            key=lambda item: (item.category, item.code, item.column or ""),
        )
    )
    resolved = tuple(
        sorted(
            (left_findings[key] for key in resolved_fingerprints),
            key=lambda item: (item.category, item.code, item.column or ""),
        )
    )
    persistent = tuple(
        sorted(
            (left_findings[key] for key in persistent_fingerprints),
            key=lambda item: (item.category, item.code, item.column or ""),
        )
    )
    changed_persistent = tuple(
        finding
        for finding in persistent
        if right_findings[finding.fingerprint].severity != finding.severity
        or right_findings[finding.fingerprint].affected_count != finding.affected_count
    )

    return ComparisonResult(
        scope=scope,
        score_left=left_score,
        score_right=right_score,
        score_delta=right_score - left_score,
        components=tuple(changes),
        new=new,
        resolved=resolved,
        persistent=persistent,
        changed_persistent=changed_persistent,
        counts={
            "left": len(left.findings),
            "right": len(right.findings),
            "new": len(new),
            "resolved": len(resolved),
            "persistent": len(persistent),
            "changed_persistent": len(changed_persistent),
        },
    )


def evolution_series(records: Sequence[HistoryRecord]) -> list[EvolutionSeries]:
    """Return file/sheet families with at least two analyses, newest last."""

    grouped: dict[str, list[HistoryRecord]] = {}
    for record in records:
        grouped.setdefault(dataset_family(record), []).append(record)

    series: list[EvolutionSeries] = []
    for family, family_records in grouped.items():
        if len(family_records) < 2:
            continue
        ordered = tuple(sorted(family_records, key=lambda item: item.analyzed_at))
        series.append(EvolutionSeries(family=family, records=ordered))
    return sorted(series, key=lambda item: item.records[-1].analyzed_at, reverse=True)