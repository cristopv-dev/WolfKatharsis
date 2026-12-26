"""Duplicate rules: exact rows and possible duplicate keys."""

from __future__ import annotations

import re
import unicodedata

import pandas as pd
from rapidfuzz import fuzz

from ..models import Severity
from ..profiling import missing_mask
from .base import Rule, RuleFinding, build_finding


_COMPANY_COLUMN_TOKENS = {
    "business",
    "company",
    "corporate",
    "entity",
    "empresa",
    "legal",
    "organization",
    "organizacion",
    "razon",
    "social",
}
_COMPANY_VALUE_TOKENS = {
    "com",
    "comercial",
    "comercializadora",
    "corp",
    "corporation",
    "inc",
    "ltda",
    "limitada",
    "llc",
    "ltd",
    "sa",
    "spa",
    "srl",
}
_NON_ENTITY_COLUMN_TOKENS = {
    "comment",
    "comments",
    "correo",
    "description",
    "detalle",
    "email",
    "e-mail",
    "mail",
    "mobile",
    "note",
    "notes",
    "observacion",
    "observaciones",
    "phone",
    "telefono",
    "url",
    "website",
}
_LEGAL_SUFFIXES = {
    "inc",
    "ltda",
    "limitada",
    "llc",
    "ltd",
    "sa",
    "spa",
    "srl",
    "corp",
    "corporation",
}
_MAX_FUZZY_CANDIDATES = 200
_MAX_FUZZY_COMPARISONS = 100_000


def _normalized_entity_name(value: object) -> tuple[str, set[str]]:
    normalized = unicodedata.normalize("NFKD", str(value).casefold())
    normalized = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    tokens = re.sub(r"[^a-z0-9]+", " ", normalized).split()
    raw_tokens = set(tokens)
    if "comercializadora" in tokens or "comercial" in tokens:
        tokens = [
            "com" if token in {"comercial", "comercializadora"} else token
            for token in tokens
        ]
    while tokens:
        if tokens[-1] in _LEGAL_SUFFIXES:
            tokens.pop()
        elif len(tokens) >= 2 and tokens[-2:] in (["s", "a"], ["sociedad", "anonima"]):
            del tokens[-2:]
        else:
            break
    return " ".join(tokens), raw_tokens


def _looks_like_entity(column: str, raw_tokens: set[str]) -> bool:
    normalized = unicodedata.normalize("NFKD", str(column).casefold())
    normalized = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    column_tokens = set(re.sub(r"[^a-z0-9]+", " ", normalized).split())
    if column_tokens.intersection(_COMPANY_COLUMN_TOKENS):
        return True
    if column_tokens.intersection(_NON_ENTITY_COLUMN_TOKENS):
        return False
    return bool(
        raw_tokens.intersection(_COMPANY_VALUE_TOKENS)
        or {"s", "a"}.issubset(raw_tokens)
        or {"sociedad", "anonima"}.issubset(raw_tokens)
    )


def is_person_name_column(column: str) -> bool:
    normalized = unicodedata.normalize("NFKD", str(column).casefold())
    normalized = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    tokens = set(re.sub(r"[^a-z0-9]+", " ", normalized).split())
    name_tokens = {"name", "nombre", "nombres", "apellido", "apellidos"}
    person_tokens = {
        "full", "first", "last", "customer", "client", "employee",
        "contact", "person", "completo", "completa", "cliente", "persona",
    }
    return (
        tokens.intersection(name_tokens) != set()
        and (tokens.intersection(person_tokens) != set() or tokens == {"name"})
    ) or tokens.intersection({"nombre_completo", "nombre_cliente", "nombre_persona"}) != set()


class DuplicateRecordsRule(Rule):
    """Detect rows that repeat across every column."""

    code = "DUPLICATES_EXACT"
    name = "Registros duplicados exactos"
    category = "duplicates"
    severity = Severity.MEDIUM

    def check(self, frame: pd.DataFrame) -> list[RuleFinding]:
        if len(frame) < 2 or frame.shape[1] == 0:
            return []

        mask = frame.duplicated(keep="first")
        extras = int(mask.sum())
        if extras == 0:
            return []

        finding = build_finding(
            code=self.code,
            rule_name=self.name,
            category=self.category,
            column=None,
            severity=Severity.MEDIUM,
            affected_count=extras,
            description=(
                f"Se detectaron {extras} filas adicionales idénticas a una fila "
                "anterior en todas las columnas."
            ),
            explanation=(
                "Cada fila se comparó con las anteriores. Solo se cuenta la segunda "
                "y siguientes apariciones; la primera de cada grupo se conserva."
            ),
            recommendation=(
                "Confirmar que son duplicados y eliminarlos o corregirlos en la "
                "fuente. No modificar el archivo original."
            ),
            row_mask=mask,
        )
        return [RuleFinding(finding=finding, row_mask=mask)]


class PossibleKeyDuplicatesRule(Rule):
    """Suggest candidate keys and report duplicate values on those keys."""

    code = "POSSIBLE_DUPLICATE_KEY"
    name = "Posibles claves duplicadas"
    category = "duplicates"
    severity = Severity.LOW
    max_combinations = 3

    def check(self, frame: pd.DataFrame) -> list[RuleFinding]:
        if len(frame) < 2 or frame.shape[1] == 0:
            return []

        mask = missing_mask(frame)
        candidates: list[tuple[str, float]] = []

        for column in frame.columns:
            if is_person_name_column(str(column)):
                continue
            missing_ratio = int(mask[column].sum()) / len(frame)
            if missing_ratio > 0.10:
                continue
            non_missing = frame[column][~mask[column]]
            unique_ratio = (
                non_missing.nunique(dropna=True) / len(non_missing)
                if len(non_missing)
                else 0.0
            )
            if unique_ratio >= 0.50:
                candidates.append((str(column), float(unique_ratio)))

        candidates.sort(key=lambda item: (-item[1], item[0]))
        candidate_columns = [column for column, _ in candidates[:5]]

        combinations = [(column,) for column in candidate_columns]
        combinations += [
            (left, right)
            for index, left in enumerate(candidate_columns)
            for right in candidate_columns[index + 1 :]
        ]

        scored: list[tuple[int, int, tuple[str, ...], pd.Series]] = []
        for combination in combinations:
            key_mask = frame.duplicated(subset=list(combination), keep="first")
            extras = int(key_mask.sum())
            if extras > 0:
                scored.append((extras, len(combination), combination, key_mask))

        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        findings: list[RuleFinding] = []

        for extras, size, combination, key_mask in scored[: self.max_combinations]:
            findings.append(
                RuleFinding(
                    finding=build_finding(
                        code=self.code,
                        rule_name=self.name,
                        category=self.category,
                        column=" + ".join(combination),
                        severity=Severity.LOW,
                        affected_count=extras,
                        description=(
                            f"La combinación de {size} columna(s) "
                            f"«{' + '.join(combination)}» tiene {extras} filas "
                            "adicionales con los mismos valores."
                        ),
                        explanation=(
                            "Se detectó una coincidencia parcial sobre una posible "
                            "clave. No se confirma que la combinación identifique "
                            "un registro único."
                        ),
                        recommendation=(
                            "Validar negociamente si la combinación es una clave "
                            "real. Si lo es, tratar las filas adicionales como "
                            "duplicadas y corregir su origen."
                        ),
                        row_mask=key_mask,
                        key_columns=combination,
                    ),
                    row_mask=key_mask,
                )
            )

        if len(scored) > self.max_combinations:
            hidden = len(scored) - self.max_combinations
            noun = "combinación" if hidden == 1 else "combinaciones"
            verb = "se omite" if hidden == 1 else "se omiten"
            adjective_verb = "es" if hidden == 1 else "son"
            adjective = "redundante" if hidden == 1 else "redundantes"
            findings.append(
                RuleFinding(
                    finding=build_finding(
                        code="POSSIBLE_DUPLICATE_KEY_SUMMARY",
                        rule_name="Posibles claves duplicadas (resumen)",
                        category=self.category,
                        column=None,
                        severity=Severity.INFO,
                        affected_count=len(scored),
                        description=(
                            f"Se evaluaron {len(scored)} combinaciones de posibles "
                            f"claves; se muestran {self.max_combinations} de las "
                            f"más relevantes y {verb} {hidden} {noun} "
                            f"{adjective_verb} {adjective} o de menor prioridad."
                        ),
                        explanation=(
                            "Las combinaciones parciales pueden solaparse y "
                            "generar ruido. Se conservan las de mayor número de "
                            "filas adicionales y, entre ellas, las de mayor "
                            "cantidad de columnas. Las claves posibles no forman "
                            "parte de la puntuación."
                        ),
                        recommendation=(
                            "Revisar primero las combinaciones mostradas. Si una "
                            "combinación es una clave real, tratar las filas "
                            "adicionales como duplicadas y corregir su origen."
                        ),
                    )
                )
            )

        return findings


class FuzzyEntityDuplicatesRule(Rule):
    """Flag near-duplicate organization names for human review."""

    code = "FUZZY_DUPLICATE_ENTITY"
    name = "Posibles entidades duplicadas"
    category = "duplicates"
    severity = Severity.LOW

    def __init__(self, threshold: int = 90) -> None:
        if not 0 <= threshold <= 100:
            raise ValueError("El umbral de similitud debe estar entre 0 y 100.")
        self.threshold = threshold

    def check(self, frame: pd.DataFrame) -> list[RuleFinding]:
        if len(frame) < 2 or frame.shape[1] == 0:
            return []

        missing = missing_mask(frame)
        findings: list[RuleFinding] = []
        for column in frame.columns:
            values = frame[column]
            flagged = [False] * len(frame)
            seen: dict[str, int] = {}
            normalized_by_position: dict[int, str] = {}
            buckets: dict[str, list[tuple[int, str]]] = {}
            pairs: list[tuple[int, int, int]] = []
            comparisons = 0
            truncated = False

            missing_values = missing[column].to_numpy(dtype=bool)
            for position, value in enumerate(values.to_list()):
                if missing_values[position]:
                    continue
                normalized, tokens = _normalized_entity_name(value)
                if len(normalized) < 3 or not _looks_like_entity(str(column), tokens):
                    continue
                previous = seen.get(normalized)
                if previous is not None:
                    flagged[position] = True
                    if len(pairs) < 5:
                        pairs.append((previous, position, 100))
                    continue

                candidate_positions: set[int] = set()
                for token in normalized.split():
                    candidate_positions.update(
                        candidate_position
                        for candidate_position, _candidate in buckets.get(token[:3], ())
                    )

                best: tuple[int, int] | None = None
                candidates = sorted(candidate_positions)
                if len(candidates) > _MAX_FUZZY_CANDIDATES:
                    candidates = candidates[-_MAX_FUZZY_CANDIDATES:]
                    truncated = True
                for candidate_position in candidates:
                    if comparisons >= _MAX_FUZZY_COMPARISONS:
                        truncated = True
                        break
                    candidate_normalized = normalized_by_position[candidate_position]
                    comparisons += 1
                    score = int(
                        fuzz.token_set_ratio(normalized, candidate_normalized)
                    )
                    if score >= self.threshold and (
                        best is None or score > best[0]
                    ):
                        best = (score, candidate_position)

                if best is not None:
                    flagged[position] = True
                    if len(pairs) < 5:
                        pairs.append((best[1], position, best[0]))

                seen[normalized] = position
                normalized_by_position[position] = normalized
                for token in normalized.split():
                    bucket = buckets.setdefault(token[:3], [])
                    bucket.append((position, normalized))

            row_mask = pd.Series(flagged, index=frame.index, dtype=bool)
            affected = int(row_mask.sum())
            if not affected:
                continue
            sample = "; ".join(
                f"filas {left + 1}/{right + 1}: {score}%"
                for left, right, score in pairs
            )
            extra = (
                " Se limitó el análisis por tamaño de muestra."
                if truncated
                else ""
            )
            findings.append(
                RuleFinding(
                    finding=build_finding(
                        code=self.code,
                        rule_name=self.name,
                        category=self.category,
                        column=str(column),
                        severity=self.severity,
                        affected_count=affected,
                        description=(
                            f"Se marcaron {affected} posibles coincidencias en "
                            f"«{column}» con similitud ≥ {self.threshold}%. "
                            f"Evidencia: {sample}.{extra}"
                        ),
                        explanation=(
                            "La comparación ignora tildes y sufijos societarios "
                            "comunes y usa RapidFuzz con bloqueo por tokens. "
                            "La similitud no confirma que dos entidades sean la "
                            "misma organización."
                        ),
                        recommendation=(
                            "Revisar cada par antes de fusionar registros. Esta "
                            "regla solo genera una señal auditable: no elimina "
                            "filas ni modifica nombres."
                        ),
                        row_mask=row_mask,
                    ),
                    row_mask=row_mask,
                )
            )
        return findings