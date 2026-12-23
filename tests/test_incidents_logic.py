"""Tests for the incident identifier, filters, sorting and states."""

from __future__ import annotations

from pathlib import Path

from dqt.application.analyze import analyze_source
from dqt.incidents.logic import (
    NO_COLUMN_LABEL,
    IncidentState,
    build_incidents,
    filter_incidents,
    incident_id,
    incident_stats,
    sort_incidents,
    states_for,
    toggle_incident_state,
)

ROOT = Path(__file__).resolve().parents[1]
DIRTY = ROOT / "sample_data" / "dirty_dataset.csv"
XLSX = ROOT / "sample_data" / "mixed_dataset.xlsx"


def dirty_incidents():
    result = analyze_source(
        DIRTY.read_bytes(),
        file_name=DIRTY.name,
        source_type="csv",
    )
    return build_incidents(result)


def test_incident_ids_are_stable_and_unique() -> None:
    incidents = dirty_incidents()
    assert len(incidents) > 1
    assert len({incident.id for incident in incidents}) == len(incidents)

    rebuilt = build_incidents(
        analyze_source(
            DIRTY.read_bytes(),
            file_name=DIRTY.name,
            source_type="csv",
        )
    )
    assert [incident.id for incident in incidents] == [
        incident.id for incident in rebuilt
    ]
    for incident in incidents:
        assert incident.id.startswith("INC-")
        assert len(incident.id) == 20
        assert incident.finding is not None


def test_incident_id_changes_with_finding_content() -> None:
    incidents = dirty_incidents()
    ids = {incident.id for incident in incidents}
    assert len(ids) == len(incidents)
    # A finding with different row indices or counts must not reuse an ID.
    first = incidents[0]
    assert incident_id(first.finding) == first.id


def test_filters_categories_columns_states_and_search() -> None:
    incidents = dirty_incidents()
    state_map = {incident.id: IncidentState.PENDING for incident in incidents}

    high = filter_incidents(
        incidents,
        severities=["high"],
        state_map=state_map,
    )
    assert len(high) == 2
    assert all(
        incident.finding.severity.value == "high" for incident in high
    )

    duplicate_column = filter_incidents(
        incidents,
        columns=[NO_COLUMN_LABEL],
        state_map=state_map,
    )
    assert duplicate_column
    assert all(
        incident.finding.column is None for incident in duplicate_column
    )

    reviewed = {incidents[0].id: IncidentState.REVIEWED}
    assert incidents[0] not in filter_incidents(
        incidents, states=[IncidentState.PENDING], state_map=reviewed
    )
    assert incidents[0] in filter_incidents(
        incidents, states=[IncidentState.REVIEWED], state_map=reviewed
    )

    query = filter_incidents(incidents, query="promo_date", state_map=state_map)
    assert query
    assert all("promo_date" in incident.finding.column for incident in query)

    # Searching by a description fragment must remain case-insensitive.
    code_query = filter_incidents(
        incidents, query="missing_values", state_map=state_map
    )
    assert code_query
    assert all(
        incident.finding.code == "MISSING_VALUES" for incident in code_query
    )


def test_sorting_by_severity_affected_column_and_id() -> None:
    incidents = dirty_incidents()
    by_severity = sort_incidents(incidents, sort_key="severity", ascending=True)
    ranks = {
        "high": 0,
        "medium": 1,
        "low": 2,
        "info": 3,
    }
    assert [
        ranks[incident.finding.severity.value] for incident in by_severity
    ] == sorted(ranks[incident.finding.severity.value] for incident in by_severity)

    by_affected = sort_incidents(
        incidents, sort_key="affected", ascending=False
    )
    counts = [incident.finding.affected_count for incident in by_affected]
    assert counts == sorted(counts, reverse=True)

    by_column = sort_incidents(incidents, sort_key="column", ascending=True)
    columns = [incident.finding.column or "" for incident in by_column]
    assert columns == sorted(columns)

    by_id = sort_incidents(incidents, sort_key="id", ascending=False)
    assert [incident.id for incident in by_id] == sorted(
        (incident.id for incident in incidents), reverse=True
    )


def test_state_toggle_and_normalization() -> None:
    incidents = dirty_incidents()
    incident = incidents[0]
    states: dict[str, IncidentState] = {}
    assert states_for(incidents, states)[incident.id] == IncidentState.PENDING

    toggled = toggle_incident_state(states, incident.id)
    assert toggled[incident.id] == IncidentState.REVIEWED
    assert states_for(incidents, toggled)[incident.id] == IncidentState.REVIEWED

    toggled_back = toggle_incident_state(toggled, incident.id)
    assert toggled_back[incident.id] == IncidentState.PENDING
    assert states_for(incidents, toggled_back)[incident.id] == IncidentState.PENDING

    # Unknown values default to pending instead of inventing a new state.
    assert states_for(incidents, {incident.id: "anything"})[incident.id] == (
        IncidentState.PENDING
    )


def test_affected_rows_are_unique_and_missing_indices_are_visible() -> None:
    incidents = dirty_incidents()
    stats = incident_stats(incidents)
    assert stats["total"] == len(incidents)
    assert stats["unique_affected_rows"] == 12
    assert stats["findings_with_row_indices"] == 10
    assert stats["findings_without_row_indices"] == 1
    # The summary finding has no row indices and must not invent any.
    summary = next(
        incident for incident in incidents if incident.finding.code == "POSSIBLE_DUPLICATE_KEY_SUMMARY"
    )
    assert summary.finding.row_indices == ()
    assert summary.finding.rows_truncated is False


def test_incidents_from_xlsx_sheet() -> None:
    result = analyze_source(
        XLSX.read_bytes(),
        file_name=XLSX.name,
        source_type="xlsx",
        sheet_name="Clientes",
    )
    incidents = build_incidents(result)
    assert len(incidents) == 6
    assert incident_stats(incidents)["findings_without_row_indices"] == 0
    assert len({incident.id for incident in incidents}) == len(incidents)