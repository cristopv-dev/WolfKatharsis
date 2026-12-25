"""Incident presentation logic, independent of the web frontend.

Findings are immutable engine results. This module adds a stable identifier and
the pending/reviewed state without modifying the analysis or its data.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Mapping, Sequence

from ..models import Finding, QualityResult, Severity

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}
NO_COLUMN_LABEL = "(sin columna)"


class IncidentState(str, Enum):
    PENDING = "pending"
    REVIEWED = "reviewed"


def _severity_value(severity: Severity | str) -> str:
    return severity.value if isinstance(severity, Severity) else str(severity).lower()


def incident_id(finding: Finding) -> str:
    """Return a deterministic ID for one engine finding.

    The ID is derived from the finding content and row references, so it stays
    stable while filters/sorting/navigation change. It is not a row value or a
    persistent database key.
    """

    payload = {
        "code": finding.code,
        "rule_name": finding.rule_name,
        "category": finding.category,
        "column": finding.column,
        "affected_count": finding.affected_count,
        "description": finding.description,
        "explanation": finding.explanation,
        "recommendation": finding.recommendation,
        "row_indices": list(finding.row_indices),
        "rows_truncated": finding.rows_truncated,
        "key_columns": list(finding.key_columns),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"INC-{digest[:16].upper()}"


@dataclass(frozen=True)
class Incident:
    """An engine finding with a stable UI identifier."""

    id: str
    finding: Finding


def build_incidents(result: QualityResult) -> tuple[Incident, ...]:
    """Build incidents from a result without rerunning the engine."""

    return tuple(Incident(incident_id(finding), finding) for finding in result.findings)


def normalize_state(value: IncidentState | str | None) -> IncidentState:
    """Normalize a stored state to pending or reviewed."""

    if isinstance(value, IncidentState):
        return value
    text = str(value or "").strip().lower()
    if text in {"reviewed", "revisada", "review", "reviewed"}:
        return IncidentState.REVIEWED
    return IncidentState.PENDING


def states_for(
    incidents: Sequence[Incident],
    states: Mapping[str, IncidentState | str] | None,
) -> dict[str, IncidentState]:
    """Return current states for the provided incidents."""

    result = {incident.id: IncidentState.PENDING for incident in incidents}
    for incident in incidents:
        if states and incident.id in states:
            result[incident.id] = normalize_state(states[incident.id])
    return result


def toggle_incident_state(
    states: Mapping[str, IncidentState | str], incident_id: str
) -> dict[str, IncidentState]:
    """Return a new state mapping with one incident toggled."""

    updated = {
        key: normalize_state(value) for key, value in (states or {}).items()
    }
    current = updated.get(incident_id, IncidentState.PENDING)
    updated[incident_id] = (
        IncidentState.PENDING
        if current == IncidentState.REVIEWED
        else IncidentState.REVIEWED
    )
    return updated


def filter_incidents(
    incidents: Sequence[Incident],
    *,
    severities: Sequence[str] = (),
    categories: Sequence[str] = (),
    columns: Sequence[str] = (),
    states: Sequence[IncidentState | str] = (),
    state_map: Mapping[str, IncidentState | str] | None = None,
    query: str = "",
) -> list[Incident]:
    """Filter incidents by severity, category, column, state and text."""

    selected_severities = {_severity_value(value) for value in severities}
    selected_categories = set(categories)
    selected_columns = set(columns)
    selected_states = {normalize_state(value) for value in states}
    current_states = states_for(incidents, state_map)
    search = query.strip().lower()

    filtered: list[Incident] = []
    for incident in incidents:
        finding = incident.finding
        if selected_severities and _severity_value(finding.severity) not in selected_severities:
            continue
        if selected_categories and finding.category not in selected_categories:
            continue
        if selected_columns:
            column = finding.column or NO_COLUMN_LABEL
            if column not in selected_columns:
                continue
        if selected_states and current_states[incident.id] not in selected_states:
            continue
        if search:
            haystack = " ".join(
                [
                    incident.id,
                    finding.code,
                    finding.rule_name,
                    finding.column or "",
                    finding.description,
                    finding.explanation,
                    finding.recommendation,
                    " ".join(finding.key_columns),
                ]
            ).lower()
            if search not in haystack:
                continue
        filtered.append(incident)
    return filtered


def sort_incidents(
    incidents: Sequence[Incident],
    *,
    sort_key: str = "severity",
    ascending: bool = True,
) -> list[Incident]:
    """Sort incidents by severity, affected count, column or ID."""

    def key(incident: Incident) -> tuple:
        finding = incident.finding
        if sort_key == "affected":
            return (finding.affected_count, incident.id)
        if sort_key == "column":
            return (finding.column or "", incident.id)
        if sort_key == "id":
            return (incident.id,)
        return (SEVERITY_ORDER.get(_severity_value(finding.severity), 99), incident.id)

    return sorted(incidents, key=key, reverse=not ascending)


def incident_stats(incidents: Sequence[Incident]) -> dict[str, int]:
    """Return real incident counts and unique affected rows."""

    severities = Counter(_severity_value(incident.finding.severity) for incident in incidents)
    affected_rows = {
        row_index
        for incident in incidents
        for row_index in incident.finding.row_indices
    }
    return {
        "total": len(incidents),
        "high": severities.get("high", 0),
        "medium": severities.get("medium", 0),
        "low": severities.get("low", 0),
        "info": severities.get("info", 0),
        "unique_affected_rows": len(affected_rows),
        "findings_with_row_indices": sum(
            1 for incident in incidents if incident.finding.row_indices
        ),
        "findings_without_row_indices": sum(
            1 for incident in incidents if not incident.finding.row_indices
        ),
    }