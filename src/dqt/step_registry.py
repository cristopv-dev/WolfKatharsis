"""Single Source of Truth step registry for WolfKatharsis v2.0.0.

Provides canonical dataclasses and the single plain-language text catalog
shared by `suggest_plan_from_result`, `run_plan_on_copy`, `/api/clean/suggest`,
`/api/clean/preview`, `/api/clean/apply`, and exported scripts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

StepEffect = Literal["modify", "remove_rows", "flag", "review_only", "decision"]
_VALID_EFFECTS: frozenset[str] = frozenset(
    {"modify", "remove_rows", "flag", "review_only", "decision"}
)

# Single categorical columns that should never be proposed alone as duplicate keys.
NON_UNIQUE_CATEGORY_COLUMNS: frozenset[str] = frozenset(
    {
        "city",
        "ciudad",
        "country",
        "pais",
        "país",
        "region",
        "región",
        "state",
        "estado",
        "currency",
        "moneda",
        "status",
        "categoria",
        "category",
    }
)

# Canonical plain-language catalog (no technical jargon in primary view).
FRIENDLY_RULE_CATALOG: dict[str, dict[str, Any]] = {
    "date_preference": {
        "friendly_title": "¿Cómo se leen estas fechas?",
        "plain_explanation": "Hay fechas que pueden leerse como día/mes o mes/día. Elige la forma correcta.",
        "effect": "decision",
    },
    "fix_encoding": {
        "friendly_title": "Corregir caracteres dañados",
        "plain_explanation": "Se encontraron letras con acentos o símbolos mal codificados que se repararán.",
        "effect": "modify",
    },
    "trim_whitespace": {
        "friendly_title": "Quitar espacios que sobran",
        "plain_explanation": "Algunas celdas tienen espacios al inicio o al final y se cuentan como distintas.",
        "effect": "modify",
    },
    "normalize_whitespace": {
        "friendly_title": "Unificar espacios internos",
        "plain_explanation": "Hay espacios repetidos o saltos de línea dentro del texto que se dejarán en un solo espacio.",
        "effect": "modify",
    },
    "normalize_unicode": {
        "friendly_title": "Unificar símbolos parecidos",
        "plain_explanation": "Algunos caracteres parecen iguales pero se guardan distinto; se unificarán.",
        "effect": "modify",
    },
    "standardize_case": {
        "friendly_title": "Escribir cada texto de una sola forma",
        "plain_explanation": "Variantes en mayúsculas y minúsculas se unificarán para que se cuenten juntas.",
        "effect": "modify",
    },
    "normalize_columns": {
        "friendly_title": "Limpiar nombres de columnas",
        "plain_explanation": "Los encabezados se dejarán ordenados y sin espacios o símbolos extra.",
        "effect": "modify",
    },
    "convert_types": {
        "friendly_title": "Reconocer los valores por su tipo real",
        "plain_explanation": "Permite operar y ordenar correctamente. Lo que no encaje se guarda aparte sin perderse.",
        "effect": "modify",
    },
    "missing": {
        "friendly_title": "Marcar dónde falta información",
        "plain_explanation": "No se inventan datos: se señala o trata cada celda vacía según tu elección.",
        "effect": "flag",
    },
    "missing:drop_rows": {
        "friendly_title": "Eliminar filas con datos faltantes",
        "plain_explanation": "Las filas sin valor en esta columna se quitarán del archivo limpio.",
        "effect": "remove_rows",
    },
    "drop_duplicates": {
        "friendly_title": "Eliminar filas repetidas",
        "plain_explanation": "Hay copias exactas de filas que se quitarán para no contarlas dos veces.",
        "effect": "remove_rows",
    },
    "dedup:exact": {
        "friendly_title": "Eliminar filas repetidas",
        "plain_explanation": "Se quitaron copias exactas para no contarlas dos veces.",
        "effect": "remove_rows",
    },
    "dedup": {
        "friendly_title": "Eliminar registros repetidos por clave",
        "plain_explanation": "Se conservó solo el primer registro de cada clave repetida.",
        "effect": "remove_rows",
    },
    "rule:dedup": {
        "friendly_title": "Eliminar registros repetidos por clave",
        "plain_explanation": "Se conservó solo el primer registro de cada clave repetida.",
        "effect": "remove_rows",
    },
    "flag_duplicate_keys": {
        "friendly_title": "Señalar posibles registros repetidos",
        "plain_explanation": "Comparten un mismo dato. No se borran; revísalos tú.",
        "effect": "flag",
    },
    "possible_homonymy": {
        "friendly_title": "Revisar nombres repetidos",
        "plain_explanation": "Pueden ser personas distintas. No se elimina nada.",
        "effect": "review_only",
    },
    "range_out": {
        "friendly_title": "Revisar valores fuera de lo habitual",
        "plain_explanation": "Algunos números salen del rango esperado y conviene confirmarlos.",
        "effect": "review_only",
    },
    "format": {
        "friendly_title": "Revisar correos o teléfonos con formato inválido",
        "plain_explanation": "Se encontraron datos de contacto que no cumplen el formato esperado.",
        "effect": "flag",
    },
}


def describe_rule_friendly(
    rule_id: str,
    *,
    default_effect: StepEffect = "modify",
    default_title: str | None = None,
    default_explanation: str | None = None,
) -> dict[str, str]:
    """Return canonical plain-language title, explanation and effect for a rule_id."""
    if rule_id in FRIENDLY_RULE_CATALOG:
        spec = FRIENDLY_RULE_CATALOG[rule_id]
        return {
            "friendly_title": spec["friendly_title"],
            "plain_explanation": spec["plain_explanation"],
            "effect": spec["effect"],
        }
    prefix = rule_id.split(":", 1)[0]
    if prefix in FRIENDLY_RULE_CATALOG:
        spec = FRIENDLY_RULE_CATALOG[prefix]
        return {
            "friendly_title": spec["friendly_title"],
            "plain_explanation": spec["plain_explanation"],
            "effect": spec["effect"],
        }
    return {
        "friendly_title": default_title or rule_id,
        "plain_explanation": default_explanation or "Este paso revisa o ajusta valores del archivo.",
        "effect": default_effect,
    }


@dataclass
class CleaningStepRecord:
    """Canonical record for a single executed cleaning step."""

    step_id: str
    effect: StepEffect
    affected_rows: int = 0
    affected_columns: list[str] = field(default_factory=list)
    removed_row_indices: list[int] = field(default_factory=list)
    examples: list[dict[str, str]] = field(default_factory=list)
    rows_removed: int = 0
    friendly_title: str = ""
    plain_explanation: str = ""

    def __post_init__(self) -> None:
        if self.effect not in _VALID_EFFECTS:
            raise ValueError(
                f"Invalid step effect {self.effect!r}; expected one of {sorted(_VALID_EFFECTS)}"
            )
        if not self.rows_removed and self.removed_row_indices:
            self.rows_removed = len(self.removed_row_indices)
        if not self.friendly_title or not self.plain_explanation:
            meta = describe_rule_friendly(self.step_id, default_effect=self.effect)
            if not self.friendly_title:
                self.friendly_title = meta["friendly_title"]
            if not self.plain_explanation:
                self.plain_explanation = meta["plain_explanation"]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StepExecutionSummary:
    """Collects ordered `CleaningStepRecord` entries for a pipeline run."""

    def __init__(self) -> None:
        self._records: list[CleaningStepRecord] = []

    def record(
        self,
        *,
        step_id: str,
        effect: StepEffect,
        affected_rows: int = 0,
        affected_columns: list[str] | None = None,
        removed_row_indices: list[int] | None = None,
        examples: list[dict[str, str]] | None = None,
        rows_removed: int | None = None,
        friendly_title: str = "",
        plain_explanation: str = "",
    ) -> CleaningStepRecord:
        removed = list(removed_row_indices or [])
        computed_removed = rows_removed if rows_removed is not None else len(removed)
        entry = CleaningStepRecord(
            step_id=step_id,
            effect=effect,
            affected_rows=int(affected_rows),
            affected_columns=sorted({str(c) for c in (affected_columns or [])}),
            removed_row_indices=[int(i) for i in removed],
            examples=list(examples or [])[:3],
            rows_removed=int(computed_removed),
            friendly_title=friendly_title,
            plain_explanation=plain_explanation,
        )
        self._records.append(entry)
        return entry

    @property
    def records(self) -> list[CleaningStepRecord]:
        return list(self._records)

    def to_list(self) -> list[dict[str, Any]]:
        return [record.to_dict() for record in self._records]
