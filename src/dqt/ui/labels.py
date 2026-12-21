"""Display labels shared by the dashboard and the analysis view."""

from __future__ import annotations

from ..models import Finding, Severity, score_band

SEVERITY_LABELS = {
    "high": "Alta",
    "medium": "Media",
    "low": "Baja",
    "info": "Información",
}

BAND_LABELS = {
    "excellent": "Excelente",
    "good": "Bueno",
    "fair": "Regular",
    "poor": "Deficiente",
    "critical": "Crítico",
}

CATEGORY_LABELS = {
    "missing": "Faltantes",
    "duplicates": "Duplicados",
    "data_type": "Tipos de datos",
    "consistency": "Formato",
    "constant": "Constantes",
}

SEVERITY_ORDER = ("high", "medium", "low", "info")


def severity_value(severity: Severity | str) -> str:
    """Normalize a severity to its lowercase string value."""

    return severity.value if isinstance(severity, Severity) else str(severity)


def severity_label(severity: Severity | str) -> str:
    """Return a human-readable severity label."""

    value = severity_value(severity)
    return SEVERITY_LABELS.get(value, value.title())


def band_label(band: str) -> str:
    """Return a human-readable score band."""

    return BAND_LABELS.get(band, band.title())


def category_label(category: str) -> str:
    """Return a human-readable finding category."""

    return CATEGORY_LABELS.get(category, category.replace("_", " ").title())


def severity_options() -> list[str]:
    """Return the severity filter values in display order."""

    return list(SEVERITY_ORDER)


def category_options(findings: tuple[Finding, ...] | list[Finding]) -> list[str]:
    """Return category values present in a finding collection."""

    return sorted({finding.category for finding in findings})


def finding_label(finding: Finding) -> str:
    """Return a concise, user-facing label for a finding."""

    return (
        f"{finding.code} — {finding.column or 'Dataset completo'} "
        f"({severity_label(finding.severity)})"
    )


def score_band_label(score: float) -> str:
    """Return the label for a 0–100 score."""

    return band_label(score_band(score))