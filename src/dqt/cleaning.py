"""Dynamic, zero-hardcoding causal cleaning engine for WolfKatharsis.

Pipeline execution order:
1. Text & header normalization (trim, collapse whitespace, Unicode, case/accents, column names)
2. Multi-column explicit type conversion (numeric, datetime, boolean, text)
3. Deduplication (exact duplicates, flag composite candidate keys)
4. Missing-value handling (indicator, univariate imputation, drop rows/column)
5. Optional constant-column exclusion
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime
from typing import Any

import pandas as pd
from ftfy import fix_text
from rapidfuzz.fuzz import token_sort_ratio

from .models import QualityResult
from .rules.duplicates import is_person_name_column
from .step_registry import (
    NON_UNIQUE_CATEGORY_COLUMNS,
    StepExecutionSummary,
    describe_rule_friendly,
)


def _strip_accents(value: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", value) if not unicodedata.combining(ch)
    )


_BOOL_TRUE = frozenset({"true", "yes", "y", "si", "1", "verdadero"})
_BOOL_FALSE = frozenset({"false", "no", "n", "0", "falso"})
_BOOL_ALL = _BOOL_TRUE | _BOOL_FALSE
_LITERAL_MISSING_SENTINELS = frozenset({"null", "n/a", "tbd"})


def _parse_bool_token(value: Any) -> bool | None:
    if _is_missing_value(value):
        return None
    norm = _strip_accents(str(value).strip()).lower()
    if norm in _BOOL_TRUE:
        return True
    if norm in _BOOL_FALSE:
        return False
    raise ValueError(f"Valor booleano inválido: {value}")


def _parse_strict_date(value: Any, *, dayfirst: bool = True) -> str | None:
    """Strictly parse a date without silently swapping invalid month/day.

    Rejects e.g. '2024-13-01' and '31/02/2024'.
    """
    from datetime import datetime as _dt

    if _is_missing_value(value):
        return None
    s = str(value).strip()
    if re.fullmatch(r"\d{4}([./-])\d{1,2}\1\d{1,2}", s):
        separator = s[4]
        fmt = f"%Y{separator}%m{separator}%d"
        return _dt.strptime(s, fmt).strftime("%Y-%m-%d")
    if re.fullmatch(r"\d{1,2}([./-])\d{1,2}\1\d{4}", s):
        separator = s[2]
        fmt = (
            f"%d{separator}%m{separator}%Y"
            if dayfirst
            else f"%m{separator}%d{separator}%Y"
        )
        return _dt.strptime(s, fmt).strftime("%Y-%m-%d")
    raise ValueError(f"Formato de fecha inválido: {value}")


def _classify_date_value(value: Any) -> str:
    """Classify a date-like token without choosing a day/month preference."""
    if _is_missing_value(value):
        return "missing"
    from datetime import datetime as _dt

    text = str(value).strip()
    if re.fullmatch(r"\d{4}([./-])\d{1,2}\1\d{1,2}", text):
        separator = text[4]
        try:
            _dt.strptime(text, f"%Y{separator}%m{separator}%d")
            return "valid"
        except ValueError:
            return "impossible"
    match = re.fullmatch(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})", text)
    if not match:
        return "text"
    separator = match.group(2)
    day_first = f"%d{separator}%m{separator}%Y"
    month_first = f"%m{separator}%d{separator}%Y"
    parsed: set[str] = set()
    for date_format in (day_first, month_first):
        try:
            parsed.add(_dt.strptime(text, date_format).strftime("%Y-%m-%d"))
        except ValueError:
            continue
    if len(parsed) > 1:
        return "ambiguous"
    return "valid" if parsed else "impossible"


def _norm_diff_str(value: Any) -> str:
    """Normalize display string so 3200 and 3200.0 compare equal."""
    if _is_missing_value(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    s = str(value)
    if re.fullmatch(r"-?\d+\.0", s):
        return s[:-2]
    return s


def _is_missing_value(val: Any) -> bool:
    """Return True when *val* is a configurable missing token.

    Delegates to the shared declarative catalog (N/A, NA, NULL, NONE, NAN,
    TBD, exact "-" plus None/NaN/""), so the dry-run path and the generated
    script recognize byte-identical missing sets.
    """
    from .rules.declarative import is_missing_value as _decl_missing
    from .rules.declarative import parse_money as _decl_parse_money

    return _decl_missing(val)


def _parse_money_shared(value) -> float | None:
    """Locale-aware money parsing shared with the generated script contract."""
    from .rules.declarative import parse_money as _decl_parse_money

    return _decl_parse_money(value)


def _format_plain_number(value: float) -> str:
    """Format a float without scientific notation and without losing decimals."""
    from decimal import Decimal

    text = format(Decimal(str(value)), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def normalize_entity_name(value: Any) -> str:
    """Normalize Latin American and Spanish legal forms and trade abbreviations."""
    text = unicodedata.normalize("NFKD", str(value).casefold())
    text = "".join(
        character
        for character in text
        if not unicodedata.combining(character)
    )
    tokens = re.findall(r"[a-z0-9]+", text)
    expansions = {
        "com": "comercializadora",
        "dist": "distribuidora",
        "imp": "importadora",
        "exp": "exportadora",
        "inv": "inversiones",
        "serv": "servicios",
        "ind": "industrias",
        "log": "logistica",
    }
    tokens = [expansions.get(token, token) for token in tokens]
    legal_suffixes = (
        ("sociedad", "de", "responsabilidad", "limitada"),
        ("sociedad", "por", "acciones"),
        ("sociedad", "anonima"),
        ("sociedad", "limitada"),
        ("limitada",),
        ("compania",),
        ("ltda",),
        ("spa",),
        ("srl",),
        ("sac",),
        ("eirl",),
        ("cia",),
        ("sl",),
        ("sa",),
        ("s", "a"),
    )
    while tokens:
        suffix = next(
            (
                item for item in legal_suffixes
                if tuple(tokens[-len(item):]) == item
            ),
            None,
        )
        if suffix is None:
            break
        del tokens[-len(suffix):]
    return " ".join(tokens)


def unit_price_outlier_records(
    frame: pd.DataFrame,
    money_parser,
    missing_predicate,
    minimum_group_size: int = 8,
) -> list[dict[str, Any]]:
    """Find robust unit-price outliers within each currency."""
    groups: dict[str, list[dict[str, Any]]] = {}
    if not {"gross_amount", "qty", "currency"}.issubset(frame.columns):
        return []

    for position, (index, row) in enumerate(frame.iterrows()):
        amount_value = row["gross_amount"]
        quantity_value = row["qty"]
        currency_value = row["currency"]
        if (
            missing_predicate(amount_value)
            or missing_predicate(quantity_value)
            or missing_predicate(currency_value)
        ):
            continue
        amount = money_parser(amount_value)
        quantity = money_parser(quantity_value)
        if amount is None or quantity is None or amount <= 0 or quantity <= 0:
            continue
        currency = str(currency_value).strip().upper()
        groups.setdefault(currency, []).append({
            "position": position,
            "index": index,
            "currency": currency,
            "amount": amount,
            "quantity": quantity,
            "unit_price": amount / quantity,
        })

    records: list[dict[str, Any]] = []
    for currency, values in groups.items():
        if len(values) < minimum_group_size:
            continue
        prices = pd.Series(
            [value["unit_price"] for value in values], dtype=float
        )
        q1, q3 = prices.quantile(0.25), prices.quantile(0.75)
        median = float(prices.median())
        mad = float((prices - median).abs().median())
        iqr = float(q3 - q1)
        upper = max(
            float(q3 + 1.5 * iqr),
            median + 3.5 * 1.4826 * mad,
            median * 5.0,
        )
        lower = max(
            0.0,
            min(
                float(q1 - 1.5 * iqr),
                median - 3.5 * 1.4826 * mad,
            ),
        )
        for value in values:
            if value["unit_price"] < lower or value["unit_price"] > upper:
                records.append({
                    **value,
                    "lower_threshold": lower,
                    "upper_threshold": upper,
                    "group_size": len(values),
                })
    return records


def _apply_audit_flags(
    frame: pd.DataFrame,
    money_parser,
    missing_predicate,
    date_parser,
) -> pd.DataFrame:
    """Add deterministic cross-column and same-country entity review flags."""
    data = frame.copy()
    country_codes = {
        "ar": "AR", "argentina": "AR",
        "br": "BR", "brasil": "BR", "brazil": "BR",
        "cl": "CL", "chile": "CL",
        "co": "CO", "colombia": "CO",
        "es": "ES", "espana": "ES", "spain": "ES",
        "mx": "MX", "mexico": "MX",
        "pe": "PE", "peru": "PE",
        "us": "US", "usa": "US", "united states": "US",
    }
    local_currencies = {
        "AR": "ARS",
        "BR": "BRL",
        "CL": "CLP",
        "CO": "COP",
        "ES": "EUR",
        "MX": "MXN",
        "PE": "PEN",
        "US": "USD",
    }
    def normalized_words(value: Any) -> list[str]:
        text = unicodedata.normalize("NFKD", str(value).casefold())
        text = "".join(
            character
            for character in text
            if not unicodedata.combining(character)
        )
        return re.findall(r"[a-z0-9]+", text)

    def country_key(value: Any) -> str:
        words = normalized_words(value)
        normalized = " ".join(words)
        return country_codes.get(normalized, normalized)

    def normalized_date(value: Any) -> str | None:
        if missing_predicate(value):
            return None
        if isinstance(value, (pd.Timestamp, date, datetime)):
            return value.strftime("%Y-%m-%d")
        try:
            return date_parser(value, dayfirst=True)
        except (TypeError, ValueError, OverflowError):
            return None

    row_count = len(data)
    chronology_flags = [False] * row_count
    currency_flags = [False] * row_count
    paid_amount_flags = [False] * row_count
    fuzzy_flags = [False] * row_count
    unit_price_flags = [False] * row_count

    if {"created_at", "order_date"}.issubset(data.columns):
        created_values = data["created_at"].tolist()
        order_values = data["order_date"].tolist()
        for position, (created, ordered) in enumerate(
            zip(created_values, order_values)
        ):
            if missing_predicate(created) or missing_predicate(ordered):
                continue
            created_iso = normalized_date(created)
            order_iso = normalized_date(ordered)
            if created_iso is not None and order_iso is not None:
                chronology_flags[position] = order_iso < created_iso

    if {"country", "currency"}.issubset(data.columns):
        for position, (country, currency) in enumerate(
            zip(data["country"].tolist(), data["currency"].tolist())
        ):
            if missing_predicate(country) or missing_predicate(currency):
                continue
            normalized_country = country_key(country)
            expected_currency = local_currencies.get(normalized_country)
            normalized_currency = str(currency).strip().upper()
            currency_flags[position] = bool(
                expected_currency
                and normalized_currency not in {"USD", "EUR"}
                and normalized_currency != expected_currency
            )

    if {"status", "gross_amount"}.issubset(data.columns):
        for position, (status, amount) in enumerate(
            zip(data["status"].tolist(), data["gross_amount"].tolist())
        ):
            if missing_predicate(status) or missing_predicate(amount):
                continue
            if str(status).strip().casefold() != "paid":
                continue
            parsed_amount = money_parser(amount)
            paid_amount_flags[position] = (
                parsed_amount is not None and parsed_amount <= 0
            )

    if {"full_name", "country"}.issubset(data.columns):
        groups: dict[str, list[tuple[int, str]]] = {}
        names = data["full_name"].tolist()
        countries = data["country"].tolist()
        for position, (name, country) in enumerate(zip(names, countries)):
            if missing_predicate(name) or missing_predicate(country):
                continue
            normalized_name = normalize_entity_name(name)
            normalized_country = country_key(country)
            if normalized_name and normalized_country:
                groups.setdefault(normalized_country, []).append(
                    (position, normalized_name)
                )
        for group in groups.values():
            for left_index, (left_position, left_name) in enumerate(group):
                for right_position, right_name in group[left_index + 1:]:
                    left_numbers = re.findall(r"\d+", left_name)
                    right_numbers = re.findall(r"\d+", right_name)
                    if (left_numbers or right_numbers) and left_numbers != right_numbers:
                        continue
                    if token_sort_ratio(left_name, right_name) >= 88:
                        fuzzy_flags[left_position] = True
                        fuzzy_flags[right_position] = True

    unit_price_records = unit_price_outlier_records(
        data, money_parser, missing_predicate
    )
    for record in unit_price_records:
        unit_price_flags[record["position"]] = True

    data["date_chronology_invalid"] = pd.Series(
        chronology_flags, index=data.index, dtype=bool
    )
    data["country_currency_mismatch"] = pd.Series(
        currency_flags, index=data.index, dtype=bool
    )
    data["paid_non_positive_amount"] = pd.Series(
        paid_amount_flags, index=data.index, dtype=bool
    )
    data["flag_fuzzy_dup_entity"] = pd.Series(
        fuzzy_flags, index=data.index, dtype=bool
    )
    data["unit_price_outlier"] = pd.Series(
        unit_price_flags, index=data.index, dtype=bool
    )
    return data


def _to_snake_case(name: str) -> str:
    s = _strip_accents(str(name).strip()).lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "column"


def _column_needs_normalization(columns: list[str]) -> bool:
    for col in columns:
        if col != _to_snake_case(col):
            return True
    return False


def _viz_sample(value: str, max_len: int = 36) -> str:
    s = value.replace(" ", "·").replace("\t", "→").replace("\n", "↵")
    if len(s) > max_len:
        return s[: max_len - 1] + "…"
    return s


def _pl(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


_TYPE_LABELS_ES = {
    "numeric": "numérico (numeric)",
    "datetime": "fecha (datetime)",
    "boolean": "booleano (boolean)",
    "text": "texto (text)",
}

_MISSING_STRATEGY_LABELS_ES = {
    "indicator": "Indicador (_is_missing)",
    "median": "Imputar mediana",
    "mean": "Imputar media",
    "mode": "Imputar moda",
    "constant": "Valor constante",
    "drop_rows": "Eliminar filas con nulo",
    "drop_column": "Excluir columna",
}


def suggest_plan_from_result(result: QualityResult, frame: pd.DataFrame) -> dict[str, Any]:
    """Build a safe, causal-ordered plan dynamically from real evidence and schema.

    Every rule is activated strictly by observed evidence in the active DataFrame
    and findings. Returns personalized ``plan_summary``, ``recommendations`` and
    ``skipped_rules`` with zero hardcoding and zero cross-dataset caching.
    """

    columns = [str(c) for c in frame.columns]
    total_rows = max(len(frame), 1)
    text_cols = [
        c for c in columns
        if pd.api.types.is_string_dtype(frame[c]) or frame[c].dtype == object
    ]
    from .rules.declarative import load_rules_schema

    _schema = load_rules_schema()
    _rules = _schema.get("rules", {})

    def _looks_like_email_or_code(col_name: str) -> bool:
        vals = frame[col_name].dropna().astype(str).str.strip()
        vals = vals[vals != ""]
        if vals.empty:
            return False
        email_ratio = float(vals.str.contains(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", regex=True).mean())
        if email_ratio >= 0.5:
            return True
        if vals.str.len().max() <= 3 and vals.nunique() <= 3:
            return True
        return False

    # 1. Strict cell-level evidence scans for text rules
    trim_cols: list[str] = []
    trim_count = 0
    trim_samples: list[str] = []

    ws_cols: list[str] = []
    ws_count = 0
    ws_samples: list[str] = []

    uni_cols: list[str] = []
    uni_count = 0
    uni_samples: list[str] = []

    encoding_cols: list[str] = []
    encoding_count = 0
    encoding_samples: list[str] = []

    for c in text_cols:
        col_encoding = 0
        for val in frame[c].dropna():
            if not isinstance(val, str) or val == "":
                continue
            repaired = fix_text(val)
            if repaired != val:
                col_encoding += 1
                sample = f"{_viz_sample(val)} → {_viz_sample(repaired)}"
                if len(encoding_samples) < 3 and sample not in encoding_samples:
                    encoding_samples.append(sample)

        if col_encoding:
            encoding_cols.append(c)
            encoding_count += col_encoding

    scan_frame = frame.copy(deep=True) if encoding_cols else frame
    for c in encoding_cols:
        scan_frame[c] = scan_frame[c].map(
            lambda value: fix_text(value) if isinstance(value, str) else value
        )

    for c in text_cols:
        series = scan_frame[c]
        col_trim = 0
        col_ws = 0
        col_uni = 0
        for val in series.dropna():
            if not isinstance(val, str) or val == "":
                continue
            if val != val.strip():
                col_trim += 1
                s = _viz_sample(val)
                if len(trim_samples) < 3 and s not in trim_samples:
                    trim_samples.append(s)
            stripped = val.strip()
            if stripped and re.search(r"  |\t|\r|\n", stripped):
                col_ws += 1
                s = _viz_sample(val)
                if len(ws_samples) < 3 and s not in ws_samples:
                    ws_samples.append(s)
            if unicodedata.normalize("NFKC", val) != val:
                col_uni += 1
                s = _viz_sample(val)
                if len(uni_samples) < 3 and s not in uni_samples:
                    uni_samples.append(s)
        if col_trim:
            trim_cols.append(c)
            trim_count += col_trim
        if col_ws:
            ws_cols.append(c)
            ws_count += col_ws
        if col_uni:
            uni_cols.append(c)
            uni_count += col_uni

    # Strict header check
    non_snake_cols = [c for c in columns if c != _to_snake_case(c)]

    text_ops: list[str] = []
    convert_rules: list[dict[str, Any]] = []
    drop_duplicates = False
    dup_extra_rows = 0
    flag_key_subsets: list[list[str]] = []
    missing_rules: list[dict[str, Any]] = []
    constant_cols: list[str] = []
    case_cols: list[str] = []
    case_excluded_cols: list[str] = []
    date_review_columns: dict[str, dict[str, Any]] = {}
    for column in columns:
        counts = {
            kind: 0
            for kind in ("valid", "ambiguous", "impossible", "text")
        }
        examples: dict[str, list[str]] = {kind: [] for kind in counts}
        for raw in frame[column].dropna():
            kind = _classify_date_value(raw)
            if kind not in counts:
                continue
            counts[kind] += 1
            if len(examples[kind]) < 3:
                examples[kind].append(_viz_sample(str(raw)))
        if counts["ambiguous"]:
            date_review_columns[column] = {
                "counts": counts,
                "examples": examples,
                "requires_preference": True,
            }
    seen_convert: set[str] = set()
    seen_missing: set[str] = set()
    recommendations: list[dict[str, Any]] = []
    skipped_rules: list[dict[str, str]] = []
    configured_date_columns: set[str] = set()
    for column, date_spec in (_rules.get("date_formats", {}) or {}).items():
        if column not in columns:
            continue
        if not (
            pd.api.types.is_string_dtype(frame[column])
            or frame[column].dtype == object
        ):
            continue
        dayfirst = bool(date_spec.get("dayfirst", False))
        requires_conversion = False
        for raw in frame[column].dropna():
            if _is_missing_value(raw):
                continue
            try:
                parsed_date = _parse_strict_date(raw, dayfirst=dayfirst)
            except ValueError:
                requires_conversion = True
                break
            if parsed_date != str(raw).strip():
                requires_conversion = True
                break
        if not requires_conversion:
            continue
        configured_date_columns.add(column)
        seen_convert.add(column)
        convert_rules.append({
            "column": column,
            "target_type": "datetime",
            "dayfirst": dayfirst,
            "on_error": "flag",
        })

    # Pre-detect boolean-like columns (ES/EN tokens) so they go to convert_types, not standardize_case
    bool_like_cols: set[str] = set()
    for c in text_cols:
        vals = [
            _strip_accents(str(v).strip()).lower()
            for v in frame[c].dropna()
            if not _is_missing_value(v)
        ]
        if len(vals) >= 3:
            ratio = sum(1 for v in vals if v in _BOOL_ALL) / len(vals)
            if ratio >= 0.6:
                bool_like_cols.add(c)
                if c not in seen_convert:
                    seen_convert.add(c)
                    convert_rules.append({
                        "column": c,
                        "target_type": "boolean",
                        "dayfirst": False,
                        "on_error": "flag",
                    })

    # 2. Scan findings strictly
    for finding in result.findings:
        code = finding.code
        col = finding.column

        if code == "FORMAT_INCONSISTENCIES" and col and col in columns:
            # Use description ONLY (not explanation, which always mentions
            # "mayúsculas/minúsculas" even for numeric-only inconsistencies).
            desc_lower = finding.description.lower()
            if "mayusculas" in desc_lower or "case" in desc_lower:
                if col in bool_like_cols or _looks_like_email_or_code(col):
                    if col not in case_excluded_cols:
                        case_excluded_cols.append(col)
                elif col not in case_cols:
                    case_cols.append(col)

        elif code in ("INVALID_DATA_TYPE", "MIXED_DATA_TYPE") and col and col in columns and col not in seen_convert:
            seen_convert.add(col)
            desc_lower = (finding.description + " " + finding.explanation).lower()
            if "fecha" in desc_lower or "date" in desc_lower:
                target = "datetime"
            elif "bool" in desc_lower:
                target = "boolean"
            else:
                target = "numeric"
            if target == "datetime" and col in date_review_columns:
                seen_convert.add(col)
                date_review_columns[col]["requires_preference"] = True
                continue
            # Protect phone/email columns from being force-converted to numeric.
            # These are text values that merely look numeric (e.g. "+56 9 7123 4567",
            # "123") and must stay as text for the schema's format validator.
            if target == "numeric" and (
                col.lower() in ("phone", "tel", "fax", "telefono", "telefono_", "mobile", "cell", "email", "correo", "mail")
                or any(k in col.lower() for k in ("phone", "tel", "fax"))
            ):
                continue
            convert_rules.append(
                {
                    "column": col,
                    "target_type": target,
                    "dayfirst": True if target == "datetime" else False,
                    "on_error": "flag",
                }
            )

        elif code in ("AMBIGUOUS_DATE_FORMAT", "INCONSISTENT_DATE_FORMAT") and col and col in columns and col not in seen_convert:
            seen_convert.add(col)
            date_review_columns.setdefault(
                col,
                {
                    "counts": {
                        kind: 0
                        for kind in ("valid", "ambiguous", "impossible", "text")
                    },
                    "examples": {
                        kind: []
                        for kind in ("valid", "ambiguous", "impossible", "text")
                    },
                    "requires_preference": True,
                },
            )
            date_review_columns[col]["requires_preference"] = True

        elif code == "DUPLICATES_EXACT":
            drop_duplicates = True
            dup_extra_rows = int(finding.affected_count)

        elif code == "POSSIBLE_DUPLICATE_KEY" and finding.key_columns:
            subset = [k for k in finding.key_columns if k in columns]
            if (
                subset
                and not (
                    len(subset) == 1
                    and (
                        is_person_name_column(subset[0])
                        or subset[0].strip().casefold() in NON_UNIQUE_CATEGORY_COLUMNS
                    )
                )
                and subset not in flag_key_subsets
            ):
                flag_key_subsets.append(subset)

        elif code == "MISSING_VALUES" and col and col in columns and col not in seen_missing:
            seen_missing.add(col)
            profile = next((p for p in result.column_profiles if p.name == col), None)
            pct = float(profile.missing_percent) if profile else 0.0
            inferred = profile.inferred_type if profile else "text"
            if pct >= 40.0 or inferred == "datetime":
                strategy = "indicator"
            elif inferred == "numeric":
                strategy = "median"
            else:
                strategy = "indicator"
            missing_rules.append(
                {
                    "column": col,
                    "strategy": strategy,
                    "constant_value": "",
                }
            )

        elif code == "CONSTANT_COLUMN" and col and col in columns and col not in constant_cols:
            constant_cols.append(col)

    # 3. Assemble causal-ordered recommendations & skipped explanations
    order = 1
    for column, details in date_review_columns.items():
        if column in configured_date_columns:
            continue
        counts = details["counts"]
        evidence = (
            f"{counts['ambiguous']} ambiguas, {counts['impossible']} imposibles, "
            f"{counts['text']} texto no fecha y {counts['valid']} válidas en «{column}»"
        )
        samples: list[str] = []
        for kind in ("ambiguous", "impossible", "text"):
            for sample in details["examples"][kind]:
                label = {
                    "ambiguous": "ambigua",
                    "impossible": "imposible",
                    "text": "no fecha",
                }[kind]
                labeled = f"{label}: {sample}"
                if labeled not in samples and len(samples) < 3:
                    samples.append(labeled)
        recommendations.append({
            "order": order,
            "rule_id": f"date_preference:{column}",
            "columns": [column],
            "evidence": evidence,
            "samples": samples,
            "severity": "warning",
            "why": (
                "No se genera una conversión automática: confirma explícitamente "
                "la preferencia de si el formato numérico es DD/MM o MM/DD. Las fechas imposibles y "
                "el texto no-fecha se mantienen como categorías distintas."
            ),
            "caution": (
                "Después de confirmar la preferencia, conserva los valores "
                "imposibles/no-fecha en *_raw_invalid para revisión."
            ),
        })
        order += 1

    if encoding_cols:
        text_ops.append("fix_encoding")
        recommendations.append({
            "order": order,
            "rule_id": "fix_encoding",
            "columns": encoding_cols,
            "evidence": (
                f"{_pl(encoding_count, 'celda con mojibake', 'celdas con mojibake')} "
                f"en {', '.join(encoding_cols)}"
            ),
            "samples": encoding_samples,
            "why": (
                "ftfy detectó texto cuya reparación de encoding cambia el valor; "
                "se aplica antes de quitar espacios para conservar el texto corregido."
            ),
            "caution": None,
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "fix_encoding",
            "reason": "ftfy no detectó celdas que necesiten reparación de encoding.",
        })

    if trim_cols:
        text_ops.append("trim_whitespace")
        pct = trim_count / max(total_rows * len(trim_cols), 1) * 100
        recommendations.append({
            "order": order,
            "rule_id": "trim_whitespace",
            "columns": trim_cols,
            "evidence": f"{_pl(trim_count, 'celda', 'celdas')} ({pct:.1f}%) en {', '.join(trim_cols)}",
            "samples": trim_samples,
            "why": "Se detectaron espacios al inicio o final que impiden agrupar y deduplicar valores iguales.",
            "caution": None,
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "trim_whitespace",
            "reason": "0 celdas con espacios iniciales o finales en las columnas de texto evaluadas.",
        })

    if ws_cols:
        text_ops.append("normalize_whitespace")
        pct = ws_count / max(total_rows * len(ws_cols), 1) * 100
        recommendations.append({
            "order": order,
            "rule_id": "normalize_whitespace",
            "columns": ws_cols,
            "evidence": f"{_pl(ws_count, 'celda', 'celdas')} ({pct:.1f}%) en {', '.join(ws_cols)}",
            "samples": ws_samples,
            "why": "Se detectaron espacios internos repetidos, tabs o saltos que fragmentan categorías equivalentes.",
            "caution": None,
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "normalize_whitespace",
            "reason": "0 celdas con espacios internos repetidos, tabs o saltos de línea.",
        })

    if uni_cols:
        text_ops.append("normalize_unicode")
        pct = uni_count / max(total_rows * len(uni_cols), 1) * 100
        recommendations.append({
            "order": order,
            "rule_id": "normalize_unicode",
            "columns": uni_cols,
            "evidence": f"{_pl(uni_count, 'celda', 'celdas')} ({pct:.1f}%) en {', '.join(uni_cols)}",
            "samples": uni_samples,
            "why": "Hay caracteres cuya representación cambia al aplicar normalización Unicode (NFKC).",
            "caution": "NFKC convierte símbolos como m² en m2; revisa las muestras antes de aplicar.",
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "normalize_unicode",
            "reason": "0 celdas con caracteres que cambien bajo normalización Unicode NFKC.",
        })

    if case_cols:
        text_ops.append("standardize_case")
        case_samples: list[str] = []
        variant_groups = 0
        for col in case_cols:
            seen_lower: dict[str, set[str]] = {}
            for v in frame[col].dropna():
                if isinstance(v, str) and v.strip():
                    st = v.strip()
                    seen_lower.setdefault(st.casefold(), set()).add(st)
            for vs in seen_lower.values():
                if len(vs) > 1:
                    variant_groups += 1
                    for item in sorted(vs):
                        s = _viz_sample(item)
                        if len(case_samples) < 3 and s not in case_samples:
                            case_samples.append(s)
        excl_note = f" (excluidas por tipo correo/código: {', '.join(case_excluded_cols)})" if case_excluded_cols else ""
        recommendations.append({
            "order": order,
            "rule_id": "standardize_case",
            "columns": case_cols,
            "evidence": f"{_pl(variant_groups, 'grupo con variantes', 'grupos con variantes')} en {', '.join(case_cols)}",
            "samples": case_samples,
            "why": f"Se encontraron variantes de mayúsculas/minúsculas que conviene unificar{excl_note}.",
            "caution": None,
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "standardize_case",
            "reason": "No se detectaron columnas de texto libre con capitalización inconsistente.",
        })

    if non_snake_cols:
        text_ops.append("normalize_columns")
        recommendations.append({
            "order": order,
            "rule_id": "normalize_columns",
            "columns": non_snake_cols,
            "evidence": f"{_pl(len(non_snake_cols), 'encabezado fuera', 'encabezados fuera')} de snake_case: {', '.join(non_snake_cols[:4])}",
            "samples": non_snake_cols[:3],
            "why": "Normalizar encabezados a snake_case evita errores en SQL, Python y pipelines automatizados.",
            "caution": None,
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "normalize_columns",
            "reason": f"Los {len(columns)} encabezados ya cumplen formato snake_case.",
        })

    convert_bad_counts: dict[str, int] = {}
    for rule in convert_rules:
        col = rule["column"]
        target = rule["target_type"]
        target_label = _TYPE_LABELS_ES.get(target, target)
        bad_samples: list[str] = []
        date_samples: list[str] = []
        bad_count = 0
        valid_date_count = 0
        date_kind_counts = {"ambiguous": 0, "impossible": 0, "text": 0}
        for raw in frame[col].dropna():
            if _is_missing_value(raw):
                continue
            if target == "datetime":
                date_kind = _classify_date_value(raw)
                if date_kind in date_kind_counts:
                    date_kind_counts[date_kind] += 1
            try:
                if target == "numeric":
                    _parse_money_shared(raw)
                elif target == "datetime":
                    _parse_strict_date(
                        raw, dayfirst=bool(rule.get("dayfirst", False))
                    )
                    valid_date_count += 1
                    ds = _viz_sample(str(raw))
                    if len(date_samples) < 3 and ds not in date_samples:
                        date_samples.append(ds)
                elif target == "boolean":
                    _parse_bool_token(raw)
            except Exception:
                bad_count += 1
                s = _viz_sample(str(raw))
                if len(bad_samples) < 3 and s not in bad_samples:
                    bad_samples.append(s)
        convert_bad_counts[col] = bad_count
        if target == "datetime":
            preference = "DD/MM" if rule.get("dayfirst") else "MM/DD"
            ev = (
                f"{_pl(valid_date_count, 'fecha válida', 'fechas válidas')} en «{col}» "
                f"con preferencia {preference}; {date_kind_counts['ambiguous']} ambiguas, "
                f"{date_kind_counts['impossible']} imposibles y {date_kind_counts['text']} texto no fecha"
            )
            samples = bad_samples if bad_samples else date_samples
        else:
            ev = (
                f"{_pl(bad_count, 'valor no convertible', 'valores no convertibles')} a {target_label} en «{col}»"
                if bad_count
                else f"Columna «{col}» sugerida para conversión a {target_label}"
            )
            samples = bad_samples
        caution = (
            None
            if col in configured_date_columns
            else "Confirma si las fechas ambiguas (ej. DD/MM vs MM/DD) coinciden con el origen del archivo."
            if target == "datetime"
            else None
        )
        recommendations.append({
            "order": order,
            "rule_id": f"convert_types:{col}",
            "columns": [col],
            "evidence": ev,
            "samples": samples,
            "why": f"Se sugiere modo flag ({col}_raw_invalid) para convertir «{col}» a {target_label} sin perder los valores originales no válidos.",
            "caution": caution,
        })
        order += 1

    for rule in missing_rules:
        col = rule["column"]
        profile = next((p for p in result.column_profiles if p.name == col), None)
        pct = float(profile.missing_percent) if profile else 0.0
        cnt = int(profile.missing_count) if profile else 0
        strat_label = _MISSING_STRATEGY_LABELS_ES.get(rule["strategy"], rule["strategy"])
        extra_nulls = convert_bad_counts.get(col, 0)
        extra_note = (
            f" Además, {_pl(extra_nulls, 'valor inválido adicional', 'valores inválidos adicionales')} que no pudieron convertir quedarán como nulos tras la bandera {col}_raw_invalid."
            if extra_nulls > 0
            else ""
        )
        recommendations.append({
            "order": order,
            "rule_id": f"missing:{col}",
            "columns": [col],
            "evidence": f"{_pl(cnt, 'celda faltante', 'celdas faltantes')} ({pct:.1f}%) en «{col}»",
            "samples": [],
            "why": f"Estrategia inicial segura: {strat_label} para evitar inventar datos sin confirmar el mecanismo de ausencia.{extra_note}",
            "caution": "El % de nulos por sí solo no decide la mejor estrategia; evalúa si es MCAR, MAR o MNAR.",
        })
        order += 1

    if drop_duplicates:
        remaining = max(0, len(frame) - dup_extra_rows)
        recommendations.append({
            "order": order,
            "rule_id": "drop_duplicates",
            "columns": ["(todas)"],
            "evidence": f"{_pl(dup_extra_rows, 'fila duplicada adicional', 'filas duplicadas adicionales')} de {len(frame)} registros; quedarán {remaining}",
            "samples": [],
            "why": "Eliminar filas 100% idénticas (Conservar primera (first)) evita inflar conteos y promedios.",
            "caution": None,
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "drop_duplicates",
            "reason": "0 filas duplicadas exactas detectadas.",
        })

    if flag_key_subsets:
        first_sub = flag_key_subsets[0]
        non_null_mask = ~frame[first_sub].apply(lambda col: col.map(_is_missing_value)).any(axis=1)
        dup_rows_n = int(frame.loc[non_null_mask].duplicated(subset=first_sub, keep=False).sum()) if non_null_mask.any() else 0
        other_subs = flag_key_subsets[1:]
        other_note = (
            f" Otras combinaciones detectadas: {', '.join(' + '.join(s) for s in other_subs)}."
            if other_subs
            else ""
        )
        recommendations.append({
            "order": order,
            "rule_id": "flag_duplicate_keys",
            "columns": first_sub,
            "evidence": f"{_pl(dup_rows_n, 'fila en colisión', 'filas en colisión')} sobre {' + '.join(first_sub)}",
            "samples": [],
            "why": f"Se sugiere marcar con una columna booleana en lugar de borrar, porque podrían ser registros legítimos.{other_note}",
            "caution": None,
        })
        order += 1
    else:
        skipped_rules.append({
            "rule_id": "flag_duplicate_keys",
            "reason": "No se detectaron posibles claves compuestas duplicadas.",
        })

    if constant_cols:
        skipped_rules.append({
            "rule_id": "drop_constant_columns",
            "reason": f"Desactivada por defecto: {', '.join(constant_cols)} tiene un solo valor, pero se conserva por seguridad si se unirá con otros archivos.",
        })

    # ------------------------------------------------------------------
    # Schema-driven rules (from schema.json v1.6.0)
    # These are NOT heuristic/evidence-based; they come from the versioned
    # declarative schema and are applied by apply_rules() in the pipeline.
    # We surface them here so the UI can show "these rules also apply".
    # ------------------------------------------------------------------
    schema_rules_applied: list[dict[str, Any]] = []
    schema_skipped: list[dict[str, str]] = []

    try:
        from .rules.declarative import (
            currency_outlier_records as _currency_outlier_records,
            is_missing_value as _schema_missing,
            is_valid_email as _is_valid_email,
            is_valid_phone as _is_valid_phone,
            is_valid_phone_for_country as _is_valid_phone_for_country,
            phone_region_for_country as _phone_region_for_country,
            parse_money as _parse_money,
            paid_zero_quantity_rows as _paid_zero_quantity_rows,
        )

        # --- Numeric conversion: add schema-declared numeric columns to convert_rules ---
        _numeric_cols_spec = _schema.get("numeric_columns", {})
        for _ncol, _nspec in _numeric_cols_spec.items():
            if _ncol not in columns:
                continue
            # Only add if the column is text/object and not already in convert_rules
            _is_text = (
                pd.api.types.is_string_dtype(frame[_ncol])
                or frame[_ncol].dtype == object
            )
            _already = any(
                cr.get("column") == _ncol and cr.get("target_type") == "numeric"
                for cr in convert_rules
            )
            if _is_text and not _already:
                convert_rules.append({
                    "column": _ncol,
                    "target_type": "numeric",
                    "dayfirst": False,
                    "on_error": "flag",
                })
                recommendations.append({
                    "order": order,
                    "rule_id": f"convert_types:{_ncol}",
                    "columns": [_ncol],
                    "evidence": f"El schema v1.6.0 declara «{_ncol}» como numérico (moneda: {_nspec.get('currency', '?')}); los valores corrientes en texto se parsean con parse_money",
                    "samples": [],
                    "why": f"Regla del schema declarativo ({_nspec.get('rule', 'numeric')}). El motor la aplica antes de rangos/dedup.",
                    "caution": "Valores no parseables quedan en " + f"{_ncol}_raw_invalid",
                })
                order += 1
                schema_rules_applied.append({
                    "rule": f"numeric:{_ncol}",
                    "column": _ncol,
                    "source": "schema.json",
                    "evidence": "declarado en numeric_columns",
                })

        # --- Ranges: check for out-of-range values ---
        _ranges_spec = _rules.get("ranges", {})
        for _rcol, _rspec in _ranges_spec.items():
            if _rcol not in columns:
                continue
            _min = _rspec.get("min")
            _max = _rspec.get("max")
            _cur = _rspec.get("currency")
            out_of_range_samples: list[str] = []
            out_of_range_count = 0
            for idx, raw in frame[_rcol].items():
                if _schema_missing(raw):
                    continue
                parsed = _parse_money(raw, currency=_cur)
                if parsed is None:
                    continue  # parse error, will be quarantined separately
                if (_min is not None and parsed < _min) or (_max is not None and parsed > _max):
                    out_of_range_count += 1
                    s = _viz_sample(str(raw))
                    if len(out_of_range_samples) < 3 and s not in out_of_range_samples:
                        out_of_range_samples.append(s)
            if out_of_range_count:
                _range_action = _rspec.get(
                    "on_violation", _rspec.get("on_error", "quarantine")
                )
                _is_review = _range_action == "review"
                recommendations.append({
                    "order": order,
                    "rule_id": f"range_out:{_rcol}",
                    "columns": [_rcol],
                    "evidence": f"{_pl(out_of_range_count, 'valor fuera de rango', 'valores fuera de rango')} en «{_rcol}» (min={_min}, max={_max or '∞'})",
                    "samples": out_of_range_samples,
                    "severity": "warning" if _is_review else "error",
                    "why": (
                        f"El límite de «{_rcol}» detecta una anomalía para revisión de negocio; "
                        "un negativo puede representar una devolución o nota de crédito y no "
                        "es, por sí mismo, un error de formato."
                        if _is_review
                        else f"El schema v1.6.0 define rango para «{_rcol}» con on_error={_range_action}; los valores fuera de rango van a cuarentena."
                    ),
                    "caution": (
                        "Confirmar la política contable antes de corregir o excluir estos valores."
                        if _is_review
                        else None
                    ),
                })
                order += 1
                schema_rules_applied.append({
                    "rule": f"range:{_rcol}",
                    "column": _rcol,
                    "source": "schema.json",
                    "evidence": f"{out_of_range_count} valor(es) fuera de rango",
                })

        # --- Currency-specific empirical outliers; never an accounting limit ---
        for _acol, _aspec in _rules.get("currency_outliers", {}).items():
            _currency_column = _aspec.get("currency_column")
            if _acol not in columns or _currency_column not in columns:
                continue
            _outlier_records = _currency_outlier_records(frame, _acol, _aspec)
            _by_currency: dict[str, list[dict[str, Any]]] = {}
            for _record in _outlier_records:
                _by_currency.setdefault(_record["currency"], []).append(_record)
            _currency_outliers = [
                f"{_record['currency']}: {_record['value']} (> {_record['threshold']:.2f})"
                for _record in _outlier_records[:3]
            ]
            _currency_evidence = [
                f"{currency}: {len(records)} sobre {records[0]['threshold']:.2f} "
                f"(n={records[0]['group_size']})"
                for currency, records in sorted(_by_currency.items())
            ]
            if _currency_evidence:
                recommendations.append({
                    "order": order,
                    "rule_id": f"currency_outliers:{_acol}",
                    "columns": [_acol, _currency_column],
                    "evidence": "; ".join(_currency_evidence),
                    "samples": _currency_outliers,
                    "severity": "warning",
                    "why": (
                        "Los montos se comparan solo con observaciones de la misma "
                        "moneda con umbrales empíricos por moneda que combinan IQR, "
                        "MAD y un piso relativo a la mediana; no son límites comerciales."
                    ),
                    "caution": (
                        "Confirma un límite comercial por moneda antes de corregir, "
                        "rechazar o poner valores en cuarentena."
                    ),
                })
                schema_rules_applied.append({
                    "rule": f"currency_outliers:{_acol}",
                    "column": _acol,
                    "source": "schema.json",
                    "evidence": f"{len(_outlier_records)} outlier(s) empírico(s)",
                })
                order += 1

        if {"gross_amount", "qty", "currency"}.issubset(columns):
            _unit_price_records = unit_price_outlier_records(
                frame, _parse_money, _schema_missing
            )
            if _unit_price_records:
                _unit_price_by_currency: dict[str, int] = {}
                for _record in _unit_price_records:
                    _unit_price_by_currency[_record["currency"]] = (
                        _unit_price_by_currency.get(_record["currency"], 0) + 1
                    )
                _unit_price_samples = [
                    (
                        f"{_record['currency']}: "
                        f"{_viz_sample(str(_record['amount']))} / "
                        f"{_viz_sample(str(_record['quantity']))} = "
                        f"{_record['unit_price']:.2f} (fila "
                        f"{_record['position'] + 1})"
                    )
                    for _record in _unit_price_records[:3]
                ]
                recommendations.append({
                    "order": order,
                    "rule_id": "unit_price_outlier",
                    "columns": ["gross_amount", "qty", "currency"],
                    "evidence": "; ".join(
                        f"{currency}: {count} precio(s) unitario(s) atípico(s)"
                        for currency, count in sorted(
                            _unit_price_by_currency.items()
                        )
                    ),
                    "samples": _unit_price_samples,
                    "severity": "warning",
                    "why": (
                        "El importe total se divide por la cantidad y se compara "
                        "solo con pedidos de la misma moneda mediante límites "
                        "robustos IQR/MAD."
                    ),
                    "caution": (
                        "Revisar descuentos, impuestos, packs y unidades antes de "
                        "interpretar el precio unitario como un error."
                    ),
                })
                order += 1
            else:
                skipped_rules.append({
                    "rule_id": "unit_price_outlier",
                    "reason": (
                        "No se detectaron precios unitarios atípicos con al menos "
                        "ocho pedidos positivos en la misma moneda."
                    ),
                })
        else:
            skipped_rules.append({
                "rule_id": "unit_price_outlier",
                "reason": (
                    "Se requieren gross_amount, qty y currency para evaluar el "
                    "precio unitario."
                ),
            })

        # --- Formats: check for invalid emails/phones ---
        _formats_spec = _rules.get("formats", {})
        _phone_country_rules = _rules.get("phone_country_rules", {})
        for _fcol, _fspec in _formats_spec.items():
            if _fcol not in columns:
                continue
            _ftype = _fspec.get("type")
            _country_column = _fspec.get("country_column")
            bad_samples: list[str] = []
            bad_count = 0
            country_mismatch_samples: list[str] = []
            country_mismatch_count = 0
            for idx, raw in frame[_fcol].items():
                if _schema_missing(raw):
                    continue
                if _ftype == "email" and not _is_valid_email(raw):
                    bad_count += 1
                    s = _viz_sample(str(raw))
                    if len(bad_samples) < 3 and s not in bad_samples:
                        bad_samples.append(s)
                elif _ftype == "phone":
                    country = (
                        frame.at[idx, _country_column]
                        if _country_column in columns
                        else None
                    )
                    _phone_region = _phone_region_for_country(
                        country, _phone_country_rules
                    )
                    if not _is_valid_phone(raw, _phone_region):
                        bad_count += 1
                        s = _viz_sample(str(raw))
                        if len(bad_samples) < 3 and s not in bad_samples:
                            bad_samples.append(s)
                    elif _country_column in columns and _phone_region is not None:
                        if (
                            not _is_valid_phone_for_country(
                                raw, country, _phone_country_rules
                            )
                        ):
                            country_mismatch_count += 1
                            s = _viz_sample(str(raw))
                            if (
                                len(country_mismatch_samples) < 3
                                and s not in country_mismatch_samples
                            ):
                                country_mismatch_samples.append(s)
            if bad_count:
                _phone_context = (
                    " internacional y de numeración asignada según país"
                    if _ftype == "phone"
                    else ""
                )
                recommendations.append({
                    "order": order,
                    "rule_id": f"format:{_fcol}",
                    "columns": [_fcol],
                    "evidence": f"{_pl(bad_count, 'valor inválido', 'valores inválidos')} de formato «{_ftype}» en «{_fcol}»",
                    "samples": bad_samples,
                    "why": f"El schema v1.6.0 define validación de {_ftype}{_phone_context} para «{_fcol}»; los valores inválidos van a cuarentena.",
                    "caution": None,
                })
                order += 1
                schema_rules_applied.append({
                    "rule": f"format:{_fcol}",
                    "column": _fcol,
                    "source": "schema.json",
                    "evidence": f"{bad_count} valor(es) inválido(s)",
                })
            if country_mismatch_count:
                recommendations.append({
                    "order": order,
                    "rule_id": f"phone_matches_country:{_fcol}",
                    "columns": [_fcol, _country_column],
                    "evidence": (
                        f"{country_mismatch_count} número(s) válido(s) en formato "
                        f"que no coincide(n) con «{_country_column}»"
                    ),
                    "samples": country_mismatch_samples,
                    "severity": "warning",
                    "why": (
                        "La sintaxis telefónica es válida, pero el prefijo o la "
                        "longitud no corresponde al país declarado; se reporta "
                        "por separado y no se trata como error de formato."
                    ),
                    "caution": (
                        "Confirma país, roaming y códigos internacionales antes "
                        "de corregir o excluir estos números."
                    ),
                })
                schema_rules_applied.append({
                    "rule": f"phone_matches_country:{_fcol}",
                    "column": _fcol,
                    "source": "schema.json",
                    "evidence": f"{country_mismatch_count} discrepancia(s) contextuales",
                })
                order += 1

        # --- Cross-column business checks remain review-only ---
        for _check_name, _check_spec in _rules.get("business_checks", {}).items():
            _qty_column = _check_spec.get("quantity_column")
            _status_column = _check_spec.get("status_column")
            if _qty_column not in columns or _status_column not in columns:
                continue
            _review_rows = _paid_zero_quantity_rows(frame, _check_spec)
            if _review_rows:
                _review_samples = [
                    f"{frame.at[idx, _status_column]} / {frame.at[idx, _qty_column]}"
                    for idx in _review_rows[:3]
                ]
                recommendations.append({
                    "order": order,
                    "rule_id": f"business:{_check_name}",
                    "columns": [_qty_column, _status_column],
                    "evidence": (
                        f"{len(_review_rows)} pedido(s) con pago y cantidad cero"
                    ),
                    "samples": _review_samples,
                    "severity": "warning",
                    "why": (
                        "La combinación puede ser válida por devoluciones o ajustes; "
                        "se marca para revisión sin eliminar ni alterar el registro."
                    ),
                    "caution": "Confirma la semántica comercial antes de excluir el pedido.",
                })
                schema_rules_applied.append({
                    "rule": f"business:{_check_name}",
                    "column": _qty_column,
                    "source": "schema.json",
                    "evidence": f"{len(_review_rows)} fila(s) para revisión",
                })
                order += 1

        # --- Dedup: case-folded duplicate check on schema key columns ---
        _dedup_spec = _rules.get("dedup", {})
        if _dedup_spec.get("enabled"):
            _dedup_keys = _dedup_spec.get("key_columns", [])
            _dedup_normalize = str(_dedup_spec.get("normalize", "casefold")).lower()
            _existing_keys = [k for k in _dedup_keys if k in columns]
            for _dk in _existing_keys:
                _raw_keys = [
                    str(value).strip()
                    for value in frame[_dk]
                    if not _schema_missing(value)
                ]
                folded = pd.Series(_raw_keys, dtype="string")
                if _dedup_normalize == "casefold":
                    folded = folded.str.casefold()
                dup_folded = int(folded.duplicated(keep="first").sum())
                if dup_folded:
                    _dup_samples: list[str] = []
                    _duplicate_mask = folded.duplicated(keep=False).tolist()
                    for raw_value, is_duplicate in zip(
                        _raw_keys, _duplicate_mask
                    ):
                        if not is_duplicate:
                            continue
                        sample = _viz_sample(raw_value)
                        if sample not in _dup_samples:
                            _dup_samples.append(sample)
                        if len(_dup_samples) >= 3:
                            break
                    # Add to flag_key_subsets if not already there
                    if [_dk] not in flag_key_subsets:
                        flag_key_subsets.append([_dk])
                    recommendations.append({
                        "order": order,
                        "rule_id": f"dedup:{_dk}",
                        "columns": [_dk],
                        "evidence": f"{_pl(dup_folded, 'duplicado casefold', 'duplicados casefold')} en «{_dk}» (normalización: {_dedup_normalize})",
                        "samples": _dup_samples,
                        "why": f"El schema v1.6.0 usa «{_dk}» como clave de deduplicación con normalización «{_dedup_normalize}»; las filas duplicadas se eliminan (keep={_dedup_spec.get('keep', 'first')}).",
                        "caution": None,
                    })
                    order += 1
                    schema_rules_applied.append({
                        "rule": f"dedup:{_dk}",
                        "column": _dk,
                        "source": "schema.json",
                        "evidence": f"{dup_folded} duplicado(s) casefold",
                    })

        _homonymy_min_size = int(
            _rules.get("homonymy", {}).get("min_group_size", 2)
        )
        if _homonymy_min_size < 2:
            raise ValueError("homonymy.min_group_size debe ser al menos 2.")
        for name_column in columns:
            if not is_person_name_column(name_column):
                continue
            name_groups: dict[str, list[str]] = {}
            for raw in frame[name_column].dropna():
                if _schema_missing(raw):
                    continue
                display = " ".join(
                    unicodedata.normalize("NFKC", str(raw)).split()
                )
                if display:
                    name_groups.setdefault(display.casefold(), []).append(display)
            repeated = [
                values for values in name_groups.values()
                if len(values) >= _homonymy_min_size
            ]
            if not repeated:
                continue
            occurrence_count = sum(len(values) for values in repeated)
            samples = [
                f"{values[0]} ×{len(values)}"
                for values in repeated[:3]
            ]
            recommendations.append({
                "order": order,
                "rule_id": f"possible_homonymy:{name_column}",
                "columns": [name_column],
                "evidence": (
                    f"{len(repeated)} grupo(s) con {occurrence_count} ocurrencias "
                    f"(umbral: {name_column} repetido ≥{_homonymy_min_size} veces)"
                ),
                "samples": samples,
                "severity": "warning",
                "why": (
                    "Un nombre repetido puede corresponder a homónimos; es una "
                    "revisión de identidad y no se deduplica automáticamente."
                ),
                "caution": (
                    f"El umbral se configura en rules.homonymy.min_group_size "
                    f"(actual: {_homonymy_min_size}); no se elimina ninguna fila."
                ),
            })
            order += 1
    except Exception:
        # Schema loading failed — degrade gracefully, skip schema rules
        pass

    for rec in recommendations:
        rid = str(rec.get("rule_id") or "")
        meta = describe_rule_friendly(rid)
        rec.setdefault("friendly_title", meta["friendly_title"])
        rec.setdefault("effect", meta["effect"])

        cols = [str(c) for c in (rec.get("columns") or []) if c and c != "(todas)"]
        ev = str(rec.get("evidence") or "").strip()
        num_match = re.search(r"\d+", ev)
        count_val = int(num_match.group(0)) if num_match else 0

        if rid.startswith("date_preference"):
            col_name = cols[0] if cols else "fechas"
            if count_val > 0:
                rec["plain_explanation"] = (
                    f"{count_val} fechas en '{col_name}' pueden leerse de dos formas. Elige la correcta."
                )
            else:
                rec["plain_explanation"] = (
                    f"Algunas fechas en '{col_name}' pueden leerse de dos formas. Elige la correcta."
                )
        elif rid.startswith("trim_whitespace"):
            col_name = cols[0] if cols else "esta columna"
            rec["plain_explanation"] = (
                f"{count_val} valores en '{col_name}' tienen espacios de más y se cuentan como distintos."
                if count_val > 0
                else meta["plain_explanation"]
            )
        elif rid.startswith("normalize_whitespace"):
            col_name = cols[0] if cols else "esta columna"
            rec["plain_explanation"] = (
                f"{count_val} valores en '{col_name}' tienen espacios repetidos dentro del texto."
                if count_val > 0
                else meta["plain_explanation"]
            )
        elif rid.startswith("fix_encoding"):
            col_name = cols[0] if cols else "el archivo"
            rec["plain_explanation"] = (
                f"{count_val} textos en '{col_name}' tienen letras o acentos dañados que se repararán."
                if count_val > 0
                else meta["plain_explanation"]
            )
        elif rid.startswith("standardize_case"):
            col_name = cols[0] if cols else "esta columna"
            rec["plain_explanation"] = (
                f"Los textos de '{col_name}' se escribirán de una sola forma para que se cuenten juntos."
            )
        elif rid.startswith("normalize_columns"):
            rec["plain_explanation"] = (
                f"{count_val} nombres de columna tienen espacios o símbolos extra que se ordenarán."
                if count_val > 0
                else meta["plain_explanation"]
            )
        elif rid.startswith("convert_types"):
            col_name = cols[0] if cols else "esta columna"
            rec["plain_explanation"] = (
                f"'{col_name}' se reconocerá por su tipo real para poder operar; lo que no encaje se guarda aparte."
            )
        elif rid.startswith("missing"):
            col_name = cols[0] if cols else "esta columna"
            rec["plain_explanation"] = (
                f"Faltan {count_val} datos en '{col_name}'. No se inventan: se agrega una columna que los señala."
                if count_val > 0
                else f"No se inventan datos faltantes en '{col_name}': se agrega una columna que los señala."
            )
        elif rid.startswith("drop_duplicates"):
            rec["plain_explanation"] = (
                f"Hay {count_val} filas repetidas exactas que se quitarán para no contarlas dos veces."
                if count_val > 0
                else meta["plain_explanation"]
            )
        elif rid.startswith("flag_duplicate_keys"):
            if len(cols) >= 2:
                cols_es = " y ".join(f"'{c}'" for c in cols[:2])
                rec["plain_explanation"] = (
                    f"{count_val} filas tienen el mismo valor en {cols_es}. No se borran; revísalas tú."
                    if count_val > 0
                    else f"Hay filas que comparten el mismo valor en {cols_es}. No se borran; revísalas tú."
                )
            elif len(cols) == 1:
                rec["plain_explanation"] = (
                    f"{count_val} filas tienen el mismo valor en '{cols[0]}'. No se borran; revísalas tú."
                    if count_val > 0
                    else meta["plain_explanation"]
                )
            else:
                rec["plain_explanation"] = meta["plain_explanation"]
        elif rid.startswith("possible_homonymy"):
            col_name = cols[0] if cols else "esta columna"
            rec["plain_explanation"] = (
                f"Hay nombres repetidos en '{col_name}'. Pueden ser personas distintas; no se elimina nada."
            )
        else:
            rec.setdefault("plain_explanation", meta["plain_explanation"])

        # Provide structured real before/after examples where before != after
        examples: list[dict[str, str]] = []
        raw_samples = list(rec.get("samples") or [])[:3]
        for s in raw_samples:
            s_str = str(s)
            before_val: str | None = None
            after_val: str | None = None
            if " → " in s_str:
                before_val, after_val = s_str.split(" → ", 1)
            elif rid.startswith("trim_whitespace"):
                before_val, after_val = s_str, s_str.strip("·")
            elif rid.startswith("normalize_whitespace"):
                before_val = s_str
                after_val = " ".join(s_str.replace("·", " ").replace("→", " ").replace("↵", " ").split())
            elif rid.startswith("standardize_case"):
                before_val, after_val = s_str, s_str.title()
            elif rid.startswith("convert_types") and cols:
                before_val = s_str
                parsed = _parse_money_shared(s_str)
                if parsed is not None:
                    after_val = _format_plain_number(parsed)
            if before_val is not None and after_val is not None and before_val != after_val:
                examples.append({"before": before_val, "after": after_val})
        if not examples and rid.startswith("convert_types") and cols and cols[0] in frame.columns:
            for raw_val in frame[cols[0]].dropna():
                if _is_missing_value(raw_val):
                    continue
                s_val = str(raw_val)
                parsed = _parse_money_shared(s_val)
                if parsed is not None:
                    after_str = _format_plain_number(parsed)
                    if s_val != after_str:
                        examples.append({"before": s_val, "after": after_str})
                if len(examples) >= 3:
                    break
        if examples:
            rec["examples"] = examples

    if not recommendations:
        plan_summary = (
            f"El archivo «{result.file_name}» ({len(frame)} filas × {len(columns)} columnas) "
            "no presenta anomalías que requieran limpieza automática."
        )
    else:
        plan_summary = (
            f"Encontramos {_pl(len(recommendations), 'cosa', 'cosas')} en «{result.file_name}» "
            f"({len(frame)} filas × {len(columns)} columnas)."
        )

    return {
        "operations": text_ops,
        "unicode_form": "NFKC",
        "case_mode": "title",
        "case_columns": case_cols,
        "strip_accents": False,
        "snake_case": True,
        "convert_rules": convert_rules,
        "drop_duplicates": drop_duplicates,
        "dup_keep": "first",
        "flag_key_subsets": flag_key_subsets[:1],
        "available_key_subsets": flag_key_subsets,
        "missing_rules": missing_rules,
        "drop_constant_columns": False,
        "constant_columns_detected": constant_cols,
        "plan_summary": plan_summary,
        "recommendations": recommendations,
        "skipped_rules": skipped_rules,
        "schema_rules_applied": schema_rules_applied,
    }


_VALID_UNICODE_FORMS = frozenset({"NFKC", "NFC", "NFD"})
_VALID_CASE_MODES = frozenset({"title", "lower", "upper"})
_VALID_TARGET_TYPES = frozenset({"numeric", "datetime", "boolean", "text"})
_VALID_ON_ERROR = frozenset({"coerce", "flag", "ignore", "report"})


def _validate_plan_params(plan: dict[str, Any]) -> tuple[str, str]:
    """Validate plan enum parameters strictly; raise ValueError on invalid values."""
    unicode_form = str(plan.get("unicode_form") or "NFKC")
    if unicode_form not in _VALID_UNICODE_FORMS:
        raise ValueError(
            f"unicode_form inválido: {unicode_form!r}. "
            f"Permitidos: {sorted(_VALID_UNICODE_FORMS)}"
        )
    case_mode = str(plan.get("case_mode") or "title")
    if case_mode not in _VALID_CASE_MODES:
        raise ValueError(
            f"case_mode inválido: {case_mode!r}. "
            f"Permitidos: {sorted(_VALID_CASE_MODES)}"
        )
    for rule in plan.get("convert_rules") or []:
        if not isinstance(rule, dict):
            continue
        target = str(rule.get("target_type") or "numeric")
        if target not in _VALID_TARGET_TYPES:
            raise ValueError(
                f"target_type inválido: {target!r}. "
                f"Permitidos: {sorted(_VALID_TARGET_TYPES)}"
            )
        on_error = str(rule.get("on_error") or "coerce")
        if on_error not in _VALID_ON_ERROR:
            raise ValueError(
                f"on_error inválido: {on_error!r}. "
                f"Permitidos: {sorted(_VALID_ON_ERROR)}"
            )
    return unicode_form, case_mode


def run_plan_on_copy(
    frame: pd.DataFrame,
    plan: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Execute a causal cleaning plan on a deep copy and return (df, stats)."""

    ops: list[str] = list(plan.get("operations") or [])
    unicode_form, case_mode = _validate_plan_params(plan)
    case_columns: list[str] | None = plan.get("case_columns")
    strip_accents: bool = bool(plan.get("strip_accents", False))
    snake_case: bool = bool(plan.get("snake_case", True))
    convert_rules: list[dict[str, Any]] = list(plan.get("convert_rules") or [])
    drop_duplicates: bool = bool(plan.get("drop_duplicates", False))
    dup_keep_raw = str(plan.get("dup_keep") or "first")
    dup_keep: Any = False if dup_keep_raw == "none" else dup_keep_raw
    flag_key_subsets: list[list[str]] = list(plan.get("flag_key_subsets") or [])
    missing_rules: list[dict[str, Any]] = list(plan.get("missing_rules") or [])
    drop_constant_columns: bool = bool(plan.get("drop_constant_columns", False))

    before = frame.copy(deep=True)
    after = frame.copy(deep=True)
    original_cols = list(before.columns)
    columns_added: list[str] = []
    columns_removed: list[str] = []
    conversion_errors: list[dict[str, Any]] = []
    removed_row_indices: list[int] = []
    step_summary = StepExecutionSummary()

    has_cleaning_actions = bool(
        ops
        or convert_rules
        or missing_rules
        or drop_duplicates
        or flag_key_subsets
        or drop_constant_columns
        or plan.get("declarative")
    )
    if has_cleaning_actions:
        for column in after.columns:
            after[column] = after[column].map(
                lambda value: (
                    None
                    if isinstance(value, str)
                    and value.strip().casefold() in _LITERAL_MISSING_SENTINELS
                    else value
                )
            )

    text_cols = [
        c
        for c in after.columns
        if pd.api.types.is_string_dtype(after[c]) or after[c].dtype == object
    ]

    # 1. Text normalization
    if "fix_encoding" in ops:
        for column in text_cols:
            after[column] = after[column].map(
                lambda value: fix_text(value) if isinstance(value, str) else value
            )

    if "trim_whitespace" in ops:
        for c in text_cols:
            after[c] = after[c].map(lambda v: v.strip() if isinstance(v, str) else v)

    if "normalize_whitespace" in ops:
        for c in text_cols:
            after[c] = after[c].map(
                lambda v: " ".join(v.split()) if isinstance(v, str) else v
            )

    if "normalize_unicode" in ops:
        for c in text_cols:
            after[c] = after[c].map(
                lambda v: unicodedata.normalize(unicode_form, v) if isinstance(v, str) else v
            )

    if "standardize_case" in ops:
        target_case_cols = (
            [c for c in case_columns if c in text_cols]
            if case_columns is not None
            else text_cols
        )
        for c in target_case_cols:
            def _fmt(v: Any) -> Any:
                if not isinstance(v, str):
                    return v
                out = _strip_accents(v) if strip_accents else v
                if c.casefold() == "currency":
                    return out.strip().upper()
                if case_mode == "lower":
                    return out.lower()
                if case_mode == "upper":
                    return out.upper()
                return out.title()
            after[c] = after[c].map(_fmt)

    # 2. Multi-column explicit type conversion
    for rule in convert_rules:
        col = rule.get("column")
        if not col or col not in after.columns:
            continue
        target = str(rule.get("target_type") or "numeric")
        dayfirst = bool(rule.get("dayfirst", False))
        on_error = str(rule.get("on_error") or "coerce")

        invalid_mask = pd.Series(False, index=after.index)
        raw_invalid_col = f"{col}_raw_invalid"

        for idx, raw in after[col].items():
            if _is_missing_value(raw):
                continue
            try:
                if target == "numeric":
                    s_raw = str(raw).strip()
                    if s_raw and _parse_money_shared(s_raw) is None and float(s_raw) is None:
                        raise ValueError(f"no numérico: {s_raw!r}")
                elif target == "datetime":
                    _parse_strict_date(raw, dayfirst=dayfirst)
                elif target == "boolean":
                    _parse_bool_token(raw)
            except Exception:
                invalid_mask.loc[idx] = True
                conversion_errors.append(
                    {
                        "row": int(idx),
                        "column": str(col),
                        "value": str(raw),
                        "target_type": target,
                    }
                )

        if on_error in ("coerce", "flag"):
            if on_error == "flag" and invalid_mask.any():
                after[raw_invalid_col] = after[col].where(invalid_mask, None)
                columns_added.append(raw_invalid_col)
            if target == "numeric":
                def _coerce_num(v: Any) -> float | None:
                    if isinstance(v, str):
                        s = v.strip()
                        if not s or _is_missing_value(s):
                            return None
                        parsed = _parse_money_shared(s)
                        if parsed is not None:
                            return float(parsed)
                        try:
                            return float(s)
                        except (TypeError, ValueError):
                            return None
                    try:
                        return float(v)
                    except (TypeError, ValueError):
                        return None

                after[col] = pd.Series(
                    [_coerce_num(v) for v in after[col].tolist()], index=after.index
                )
            elif target == "datetime":
                def _safe_dt(v: Any) -> str | None:
                    try:
                        return _parse_strict_date(v, dayfirst=dayfirst)
                    except Exception:
                        return None
                after[col] = after[col].map(_safe_dt)
            elif target == "boolean":
                def _safe_bool(v: Any) -> bool | None:
                    try:
                        return _parse_bool_token(v)
                    except Exception:
                        return None
                after[col] = after[col].map(_safe_bool)
            elif target == "text":
                after[col] = after[col].map(lambda v: None if _is_missing_value(v) else str(v))

    # 3. Missing-value handling (before column renaming, after type conversion)
    for rule in missing_rules:
        col = rule.get("column")
        if not col or col not in after.columns:
            continue
        strategy = str(rule.get("strategy") or "indicator")
        const_val = rule.get("constant_value", "")
        miss_mask = after[col].map(_is_missing_value)

        if strategy == "indicator":
            flag_col = f"{col}_is_missing"
            after[flag_col] = miss_mask.astype(bool)
            columns_added.append(flag_col)
        elif strategy == "median":
            num = pd.to_numeric(after[col], errors="coerce")
            fill_val = num.median()
            if pd.notna(fill_val):
                after[col] = num.where(~miss_mask, fill_val)
        elif strategy == "mean":
            num = pd.to_numeric(after[col], errors="coerce")
            fill_val = num.mean()
            if pd.notna(fill_val):
                after[col] = num.where(~miss_mask, round(float(fill_val), 4))
        elif strategy == "mode":
            non_missing = after.loc[~miss_mask, col]
            if not non_missing.empty:
                after[col] = after[col].where(~miss_mask, non_missing.mode().iloc[0])
        elif strategy == "constant":
            after[col] = after[col].where(~miss_mask, const_val)
        elif strategy == "drop_rows":
            dropped_indices = [int(i) for i in after.index[miss_mask]]
            if dropped_indices:
                for idx in dropped_indices:
                    if idx not in removed_row_indices:
                        removed_row_indices.append(idx)
                step_summary.record(
                    step_id=f"missing:drop_rows:{col}",
                    effect="remove_rows",
                    affected_rows=len(dropped_indices),
                    affected_columns=[str(col)],
                    removed_row_indices=dropped_indices,
                )
            after = after.loc[~miss_mask].copy()
        elif strategy == "drop_column":
            after = after.drop(columns=[col])
            columns_removed.append(col)

    # 4. Deduplication
    rows_before_dedup = len(after)
    if drop_duplicates:
        dup_mask = after.duplicated(keep=dup_keep)
        exact_removed = [int(i) for i in after.index[dup_mask]]
        for idx in exact_removed:
            if idx not in removed_row_indices:
                removed_row_indices.append(idx)
        if exact_removed:
            step_summary.record(
                step_id="dedup:exact",
                effect="remove_rows",
                affected_rows=len(exact_removed),
                affected_columns=[str(c) for c in after.columns],
                removed_row_indices=exact_removed,
            )
        after = after.loc[~dup_mask].copy()
    rows_removed_dedup = rows_before_dedup - len(after)

    for subset in flag_key_subsets:
        valid_sub = [c for c in subset if c in after.columns]
        if valid_sub:
            flag_name = f"flag_dup_{'_'.join(valid_sub)}"
            non_null_mask = ~after[valid_sub].apply(lambda col: col.map(_is_missing_value)).any(axis=1)
            dup_flags = pd.Series(False, index=after.index, dtype=bool)
            if non_null_mask.any():
                dup_flags.loc[non_null_mask] = after.loc[non_null_mask].duplicated(subset=valid_sub, keep=False)
            after[flag_name] = dup_flags
            columns_added.append(flag_name)

    # 5. Optional constant columns
    if drop_constant_columns:
        for col in list(after.columns):
            if col in columns_added:
                continue
            non_null = after[col].dropna()
            non_empty = non_null[non_null.astype(str).str.strip() != ""]
            if non_empty.nunique() <= 1:
                after = after.drop(columns=[col])
                columns_removed.append(col)

    # Compute cell-level diffs on shared row indices & original columns
    diff_rows: list[dict[str, Any]] = []
    common_cols = [c for c in original_cols if c in after.columns]
    for idx in before.index:
        if idx not in after.index:
            continue
        changes = []
        for c in common_cols:
            b_val = before.loc[idx, c]
            a_val = after.loc[idx, c]
            b_str = _norm_diff_str(b_val)
            a_str = _norm_diff_str(a_val)
            if b_str != a_str:
                changes.append({"column": str(c), "before": b_str, "after": a_str})
        if changes:
            diff_rows.append({"row_index": int(idx), "changes": changes})

    # Normalize column headers last so diff matches original names cleanly
    if "normalize_columns" in ops:
        if snake_case:
            after.columns = [_to_snake_case(str(c)) for c in after.columns]
            columns_added = [_to_snake_case(str(c)) for c in columns_added]
        else:
            after.columns = [str(c).strip() for c in after.columns]
            columns_added = [str(c).strip() for c in columns_added]

    origin_index = [int(i) for i in after.index]
    after = after.reset_index(drop=True)
    total_rows_removed = len(before) - len(after)

    stats: dict[str, Any] = {
        "diff_rows": diff_rows,
        "cells_changed": sum(len(r["changes"]) for r in diff_rows),
        "rows_affected": len(diff_rows),
        "rows_removed": int(total_rows_removed),
        "rows_removed_dedup": int(rows_removed_dedup),
        "removed_row_indices": removed_row_indices,
        "columns_added": columns_added,
        "columns_removed": columns_removed,
        "conversion_errors": conversion_errors,
    }

    # Declarative schema rules (same contract as the generated script)
    declarative = plan.get("declarative")
    rows_removed_declarative = 0
    if declarative and isinstance(declarative, dict) and declarative.get("rules"):
        from .rules.declarative import apply_rules as _apply_decl

        pre_decl_index = after.index.tolist()
        rows_before_decl = len(after)
        after, quarantine = _apply_decl(after, declarative)
        rows_removed_declarative = rows_before_decl - len(after)
        if quarantine:
            for q in quarantine:
                if q.get("row") is not None:
                    q_pos = int(q["row"])
                    if 0 <= q_pos < len(origin_index):
                        q["row"] = origin_index[q_pos]
            stats.setdefault("quarantine", []).extend(quarantine)
        stats["declarative_applied"] = True
        if rows_removed_declarative > 0:
            decl_removed_indices = [
                int(q["row"])
                for q in (quarantine or [])
                if q.get("rule") == "dedup:key" and q.get("row") is not None
            ]
            if not decl_removed_indices:
                kept_set = set(after.index.tolist())
                decl_removed_indices = [
                    origin_index[i] if 0 <= i < len(origin_index) else int(i)
                    for i in pre_decl_index
                    if i not in kept_set
                ]
            if decl_removed_indices:
                existing = stats.setdefault("removed_row_indices", [])
                for idx in decl_removed_indices:
                    if idx not in existing:
                        existing.append(idx)
            step_summary.record(
                step_id="rule:dedup",
                effect="remove_rows",
                affected_rows=int(rows_removed_declarative),
                affected_columns=list(
                    (declarative.get("rules", {}).get("dedup") or {}).get("key_columns") or []
                ),
                removed_row_indices=decl_removed_indices,
                rows_removed=int(rows_removed_declarative),
            )

    stats["steps"] = step_summary.to_list()

    stats["rows_after"] = int(len(after))
    stats["rows_removed"] = int(len(before) - len(after))
    stats["rows_removed_declarative"] = int(rows_removed_declarative)

    audit_columns = (
        "date_chronology_invalid",
        "country_currency_mismatch",
        "paid_non_positive_amount",
        "flag_fuzzy_dup_entity",
        "unit_price_outlier",
    )
    after = _apply_audit_flags(
        after, _parse_money_shared, _is_missing_value, _parse_strict_date
    )
    stats["columns_added"].extend(
        column
        for column in audit_columns
        if column not in original_cols and column not in stats["columns_added"]
    )

    return after, stats


def generate_python_script(
    plan: dict[str, Any],
    input_file: str = "input.csv",
    exported_at_utc: str | None = None,
) -> str:
    """Generate a 100% executable, zero-hardcoding Python script for a plan."""
    from datetime import timezone as _timezone
    from .config import APP_VERSION as _APP_VERSION

    _rules_version = str(
        (plan.get("declarative") or {}).get("rules_version") or "1.6.0"
    )
    _exported_at = exported_at_utc or datetime.now(_timezone.utc).isoformat()
    schema_overrides = list(plan.get("schema_overrides") or [])
    audit_lines: list[str] = []
    for ov in schema_overrides:
        if isinstance(ov, dict) and ov.get("decision") == "keep_unmapped":
            src = str(ov.get("source") or "").replace("\r", " ").replace("\n", " ")
            cands = ", ".join(
                str(c).replace("\r", " ").replace("\n", " ")
                for c in (ov.get("candidates") or [])
            )
            audit_lines.append(
                f"# [SCHEMA AUDIT] Column {src!r} deliberately kept unmapped during review "
                f"(candidates: {cands}; note: general text/whitespace rules still apply)"
            )

    ops: list[str] = list(plan.get("operations") or [])
    unicode_form, case_mode = _validate_plan_params(plan)
    strip_accents = bool(plan.get("strip_accents", False))
    snake_case = bool(plan.get("snake_case", True))
    convert_rules = list(plan.get("convert_rules") or [])
    drop_duplicates = bool(plan.get("drop_duplicates", False))
    dup_keep_raw = str(plan.get("dup_keep") or "first")
    dup_keep_repr = "False" if dup_keep_raw == "none" else repr(dup_keep_raw)
    flag_key_subsets = list(plan.get("flag_key_subsets") or [])
    missing_rules = list(plan.get("missing_rules") or [])
    drop_constant_columns = bool(plan.get("drop_constant_columns", False))
    declarative = plan.get("declarative")
    schema_mapping = plan.get("schema_mapping") or {}
    source_to_canonical = schema_mapping.get("mapping", {}) or {}
    explicit_header_row = schema_mapping.get("header_row")
    if explicit_header_row is not None:
        explicit_header_index = max(0, int(explicit_header_row) - 1)
    else:
        explicit_header_index = None
    formula_row_positions = schema_mapping.get("summary_row_positions", [])
    has_declarative = bool(
        declarative and isinstance(declarative, dict) and declarative.get("rules")
    )

    # Emit the shared layout detection (identical logic to csv/excel readers).
    from .ingestion.layout import layout_runtime_source

    layout_source = layout_runtime_source()

    # Excel sheet selection: honor plan's sheet-name, else the shared default.
    plan_sheet = plan.get("sheet_name")
    if plan_sheet:
        sheet_name_expr = repr(str(plan_sheet))
    else:
        sheet_name_expr = (
            "select_main_sheet([str(_ws) for _ws in _workbook.sheet_names])"
        )

    lines = [
        f"# Generated by WolfKatharsis | app_version: {_APP_VERSION} | rules_version: {_rules_version} | exported_at_utc: {_exported_at}",
        "# Note: exported_at_utc is the script export timestamp, not execution time.",
        *audit_lines,
        '"""Reproducible WolfKatharsis data-cleaning pipeline.',
        "",
        "Quality Score formula:",
        "  Q = 100 * (1 - 0.25*N - 0.30*D - 0.35*T - 0.10*C)",
        "  N: missing cells / total cells (weight 0.25)",
        "  D: extra duplicate rows / total rows (weight 0.30)",
        "  T: invalid type cells / total cells (weight 0.35)",
        "  C: format consistency cells / total cells (weight 0.10)",
        "CSV outputs use UTF-8 BOM; optional third argument selects ',' or ';'.",
        '"""',
        "from typing import Any, Literal, Sequence",
        "import re",
        "import sys",
        "import unicodedata",
        "from datetime import date, datetime",
        "import importlib.metadata as _metadata",
        "import warnings as _warnings",
        "import pandas as pd",
        "from rapidfuzz.fuzz import token_sort_ratio",
        "",
        f"_EXPORTED_APP_VERSION = {_APP_VERSION!r}",
        "try:",
        '    _installed_ver = _metadata.version("wolfkatharsis")',
        "    _parse_ver = lambda v: tuple(int(p) for p in re.findall(r'\\d+', v)[:3])",
        "    if _parse_ver(_installed_ver) > _parse_ver(_EXPORTED_APP_VERSION):",
        "        _warnings.warn(",
        '            f"Installed wolfkatharsis ({_installed_ver}) is newer than exported script ({_EXPORTED_APP_VERSION}). Rules were kept unchanged.",',
        "            RuntimeWarning,",
        "            stacklevel=1,",
        "        )",
        "except _metadata.PackageNotFoundError:",
        "    pass",
        "",
        f"INPUT_PATH = sys.argv[1] if len(sys.argv) > 1 else {input_file!r}",
        'OUTPUT_PATH = sys.argv[2] if len(sys.argv) > 2 else "cleaned_output.csv"',
        'OUTPUT_DELIMITER = sys.argv[3] if len(sys.argv) > 3 else ","',
        'if OUTPUT_DELIMITER not in (",", ";"):',
        '    raise SystemExit("El delimitador CSV debe ser \',\' o \';\'.")',
        "",
        "# --- shared layout detection (byte-identical to the readers) ---",
        *layout_source.splitlines(),
        "",
        'if INPUT_PATH.lower().endswith((".xlsx", ".xls")):',
        '    _workbook = pd.ExcelFile(INPUT_PATH)',
        f"    _sheet = {sheet_name_expr}",
        "    _raw = pd.read_excel(_workbook, sheet_name=_sheet, header=None, dtype=str, keep_default_na=False, na_values=[''])",
        "else:",
        "    _raw = pd.read_csv(INPUT_PATH, dtype=str, keep_default_na=False, na_values=[''], engine='c', header=None)",
        "_rows = _raw.astype(object).values.tolist()",
        f"_header_index = detect_header_row(_rows, explicit_header_row={explicit_header_index!r})",
        "_headers = [f'Column_{i + 1}' if c is None or (isinstance(c, float) and c != c) or str(c).strip() == '' else c for i, c in enumerate(_rows[_header_index])]",
        "df = normalize_columns(pd.DataFrame(_rows[_header_index + 1:], columns=_headers))",
        f"df, _summary_rows_removed = drop_summary_rows(df, formula_row_positions=set({list(formula_row_positions)!r}))",
        "df, _empty_rows_removed = drop_empty_rows(df)",
        f"df = df.rename(columns={dict(source_to_canonical)!r})",
        "df_clean = df.copy()",
        "",
        "def _strip_accents(val):",
        '    return "".join(ch for ch in unicodedata.normalize("NFD", val) if not unicodedata.combining(ch))',
        "",
        "def _is_missing(val):",
        "    _DQT_MISSING = {\"\", \"n/a\", \"na\", \"null\", \"none\", \"nan\", \"tbd\", \"-\"}",
        "    if val is None or (not isinstance(val, str) and pd.isna(val)):",
        "        return True",
        '    return isinstance(val, str) and val.strip().lower() in _DQT_MISSING',
        "",
        "_BOOL_TRUE = frozenset({'true', 'yes', 'y', 'si', '1', 'verdadero'})",
        "_BOOL_FALSE = frozenset({'false', 'no', 'n', '0', 'falso'})",
        "",
        "def _parse_bool_token(val):",
        "    if _is_missing(val):",
        "        return None",
        "    norm = _strip_accents(str(val).strip()).lower()",
        "    if norm in _BOOL_TRUE:",
        "        return True",
        "    if norm in _BOOL_FALSE:",
        "        return False",
        '    raise ValueError(f"Valor booleano inválido: {val}")',
        "",
        "def _parse_strict_date(val, dayfirst=True):",
        "    from datetime import datetime as _dt",
        "    if _is_missing(val):",
        "        return None",
        "    s = str(val).strip()",
        '    if re.fullmatch(r"\\d{4}([./-])\\d{1,2}\\1\\d{1,2}", s):',
        '        separator = s[4]',
        '        return _dt.strptime(s, f"%Y{separator}%m{separator}%d").strftime("%Y-%m-%d")',
        '    if re.fullmatch(r"\\d{1,2}([./-])\\d{1,2}\\1\\d{4}", s):',
        '        separator = s[2]',
        '        date_format = f"%d{separator}%m{separator}%Y" if dayfirst else f"%m{separator}%d{separator}%Y"',
        '        return _dt.strptime(s, date_format).strftime("%Y-%m-%d")',
        '    raise ValueError(f"Formato de fecha inválido: {val}")',
        "",
        "text_cols = [c for c in df_clean.columns if pd.api.types.is_string_dtype(df_clean[c]) or df_clean[c].dtype == object]",
        "",
    ]

    if (
        ops
        or convert_rules
        or missing_rules
        or drop_duplicates
        or flag_key_subsets
        or drop_constant_columns
        or has_declarative
    ):
        lines += [
            "_DQT_LITERAL_MISSING_SENTINELS = ('n/a', 'null', 'tbd')",
            "for _col in df_clean.columns:",
            "    df_clean[_col] = df_clean[_col].map(lambda v: None if isinstance(v, str) and v.strip().casefold() in _DQT_LITERAL_MISSING_SENTINELS else v)",
            "",
        ]

    if "fix_encoding" in ops:
        lines += [
            "# 1. Repair observed mojibake before whitespace normalization",
            "from ftfy import fix_text",
            "for col in text_cols:",
            "    df_clean[col] = df_clean[col].map(lambda v: fix_text(v) if isinstance(v, str) else v)",
            "",
        ]
    if "trim_whitespace" in ops:
        lines += [
            "# 1a. Trim leading/trailing whitespace",
            "for col in text_cols:",
            "    df_clean[col] = df_clean[col].map(lambda v: v.strip() if isinstance(v, str) else v)",
            "",
        ]
    if "normalize_whitespace" in ops:
        lines += [
            "# 1b. Collapse repeated whitespace",
            "for col in text_cols:",
            '    df_clean[col] = df_clean[col].map(lambda v: " ".join(v.split()) if isinstance(v, str) else v)',
            "",
        ]
    if "normalize_unicode" in ops:
        lines += [
            f"# 1c. Unicode normalization ({unicode_form!r}) — Ref: Unicode Standard Annex #15",
            "for col in text_cols:",
            f"    df_clean[col] = df_clean[col].map(lambda v: unicodedata.normalize({unicode_form!r}, v) if isinstance(v, str) else v)",
            "",
        ]
    if "standardize_case" in ops:
        accent_expr = "_strip_accents(v)" if strip_accents else "v"
        method = {"lower": ".lower()", "upper": ".upper()"}.get(case_mode, ".title()")
        case_cols_py = plan.get("case_columns")
        if case_cols_py is not None:
            lines += [
                f"# 1d. Standardize text case ({case_mode!r}, strip_accents={strip_accents!r})",
                f"for col in [c for c in {list(case_cols_py)!r} if c in df_clean.columns]:",
                f"    df_clean[col] = df_clean[col].map(lambda v: (v.strip().upper() if col.casefold() == 'currency' else {accent_expr}{method}) if isinstance(v, str) else v)",
                "",
            ]
        else:
            lines += [
                f"# 1d. Standardize text case ({case_mode!r}, strip_accents={strip_accents!r})",
                "for col in text_cols:",
                f"    df_clean[col] = df_clean[col].map(lambda v: (v.strip().upper() if col.casefold() == 'currency' else {accent_expr}{method}) if isinstance(v, str) else v)",
                "",
            ]

    # Shared declarative runtime supplies the parser to generated audit checks.
    from .rules.declarative import rules_runtime_source

    lines += [
        "# --- declarative runtime (parse_money, is_missing_value, apply_rules) ---",
        *rules_runtime_source().splitlines(),
        "",
    ]

    for rule in convert_rules:
        col = rule.get("column")
        if not col:
            continue
        target = str(rule.get("target_type") or "numeric")
        dayfirst = bool(rule.get("dayfirst", False))
        on_error = str(rule.get("on_error") or "coerce")
        lines.append(f"# 2. Type conversion: {col!r} -> {target!r} (on_error={on_error!r})")
        if target == "numeric":
            lines.append("def _safe_num(v):")
            lines.append("    try:")
            lines.append("        if isinstance(v, str):")
            lines.append("            s = v.strip()")
            lines.append("            if not s or _is_missing(s):")
            lines.append("                return None")
            lines.append("            parsed = parse_money(s)")
            lines.append("            if parsed is not None:")
            lines.append("                return float(parsed)")
            lines.append("            return float(s)")
            lines.append("        return float(v)")
            lines.append("    except (TypeError, ValueError):")
            lines.append("        return None")
            lines.append(f"parsed = df_clean[{col!r}].map(_safe_num)")
            if on_error == "flag":
                lines.append(f"bad = ~df_clean[{col!r}].map(_is_missing) & parsed.isna()")
                lines.append("if bad.any():")
                lines.append(f'    df_clean[{col + "_raw_invalid"!r}] = df_clean[{col!r}].where(bad, None)')
            if on_error in ("coerce", "flag"):
                lines.append(f"df_clean[{col!r}] = parsed")
        elif target == "datetime":
            lines.append("def _safe_dt(v):")
            lines.append("    try:")
            lines.append(f"        return _parse_strict_date(v, dayfirst={dayfirst})")
            lines.append("    except Exception:")
            lines.append("        return None")
            lines.append(f"parsed = df_clean[{col!r}].map(_safe_dt)")
            if on_error == "flag":
                lines.append(f"bad = ~df_clean[{col!r}].map(_is_missing) & parsed.isna()")
                lines.append("if bad.any():")
                lines.append(f'    df_clean[{col + "_raw_invalid"!r}] = df_clean[{col!r}].where(bad, None)')
            if on_error in ("coerce", "flag"):
                lines.append(f"df_clean[{col!r}] = parsed")
        elif target == "boolean":
            lines.append("def _safe_bool(v):")
            lines.append("    try:")
            lines.append("        return _parse_bool_token(v)")
            lines.append("    except Exception:")
            lines.append("        return None")
            lines.append(f"parsed = df_clean[{col!r}].map(_safe_bool)")
            if on_error == "flag":
                lines.append(f"bad = ~df_clean[{col!r}].map(_is_missing) & parsed.isna()")
                lines.append("if bad.any():")
                lines.append(f'    df_clean[{col + "_raw_invalid"!r}] = df_clean[{col!r}].where(bad, None)')
            if on_error in ("coerce", "flag"):
                lines.append(f"df_clean[{col!r}] = parsed")
        elif target == "text":
            lines.append(f'df_clean[{col!r}] = df_clean[{col!r}].map(lambda v: None if _is_missing(v) else str(v))')
        lines.append("")

    for rule in missing_rules:
        col = rule.get("column")
        if not col:
            continue
        strategy = str(rule.get("strategy") or "indicator")
        const_val = rule.get("constant_value", "")
        lines.append(f"# 3. Missing values: {col!r} (strategy={strategy!r})")
        lines.append(f"miss = df_clean[{col!r}].map(_is_missing)")
        if strategy == "indicator":
            lines.append(f'df_clean[{col + "_is_missing"!r}] = miss.astype(bool)')
        elif strategy == "median":
            lines.append(f'num = pd.to_numeric(df_clean[{col!r}], errors="coerce")')
            lines.append(f"df_clean[{col!r}] = num.where(~miss, num.median())")
        elif strategy == "mean":
            lines.append(f'num = pd.to_numeric(df_clean[{col!r}], errors="coerce")')
            lines.append(f"df_clean[{col!r}] = num.where(~miss, round(float(num.mean()), 4))")
        elif strategy == "mode":
            lines.append(f"vals = df_clean.loc[~miss, {col!r}]")
            lines.append("if not vals.empty:")
            lines.append(f"    df_clean[{col!r}] = df_clean[{col!r}].where(~miss, vals.mode().iloc[0])")
        elif strategy == "constant":
            lines.append(f"df_clean[{col!r}] = df_clean[{col!r}].where(~miss, {const_val!r})")
        elif strategy == "drop_rows":
            lines.append("df_clean = df_clean.loc[~miss].copy()")
        elif strategy == "drop_column":
            lines.append(f"df_clean = df_clean.drop(columns=[{col!r}])")
        lines.append("")

    if drop_duplicates:
        lines += [
            f"# 4a. Drop exact duplicates (keep={dup_keep_repr})",
            f"df_clean = df_clean.drop_duplicates(keep={dup_keep_repr}).copy()",
            "",
        ]
    for subset in flag_key_subsets:
        if subset:
            flag_name = f"flag_dup_{'_'.join(subset)}"
            lines += [
                f"# 4b. Flag possible duplicate keys on {subset!r} (excluding nulls)",
                f"_valid_sub = [c for c in {subset!r} if c in df_clean.columns]",
                "if _valid_sub:",
                "    _nn = ~df_clean[_valid_sub].apply(lambda col: col.map(_is_missing)).any(axis=1)",
                "    _flags = pd.Series(False, index=df_clean.index, dtype=bool)",
                "    if _nn.any():",
                "        _flags.loc[_nn] = df_clean.loc[_nn].duplicated(subset=_valid_sub, keep=False)",
                f"    df_clean[{flag_name!r}] = _flags",
                "",
            ]

    if drop_constant_columns:
        lines += [
            "# 5. Drop constant columns (zero variance)",
            "for col in list(df_clean.columns):",
            '    non_empty = df_clean[col].dropna()[df_clean[col].dropna().astype(str).str.strip() != ""]',
            "    if non_empty.nunique() <= 1:",
            "        df_clean = df_clean.drop(columns=[col])",
            "",
        ]

    if "normalize_columns" in ops:
        if snake_case:
            lines += [
                "# 6. Normalize column names (snake_case)",
                'df_clean.columns = [re.sub(r"[^a-z0-9]+", "_", _strip_accents(str(c).strip()).lower()).strip("_") or "column" for c in df_clean.columns]',
                "",
            ]
        else:
            lines += [
                "# 6. Trim column names",
                "df_clean.columns = [str(c).strip() for c in df_clean.columns]",
                "",
            ]

    lines += [
        "import csv as _csv",
        "df_clean = df_clean.reset_index(drop=True)",
        "",
    ]

    # Declarative rules block (same contract as run_plan_on_copy dry-run).
    if has_declarative:
        lines += [
            "# --- declarative rules (byte-identical to dry-run) ---",
            "import json as _json",
            f"_DQT_SCHEMA = _json.loads({json.dumps(declarative)!r})",
            "df_clean, quarantine = apply_rules(df_clean, _DQT_SCHEMA)",
            "if quarantine:",
            "    import os as _os",
            "    _base, _ext = _os.path.splitext(OUTPUT_PATH)",
            "    _q_path = _base + '_quarantine' + _ext",
            "    pd.DataFrame(quarantine).to_csv(_q_path, index=False, sep=OUTPUT_DELIMITER, encoding='utf-8-sig', quoting=_csv.QUOTE_MINIMAL, lineterminator='\\n')",
            f'    print(f"Quarantine: {{len(quarantine)}} entries -> {{_q_path}}")',
            "",
        ]

    import inspect

    lines += [
        "# --- deterministic cross-column audit flags ---",
        *inspect.getsource(unit_price_outlier_records).splitlines(),
        "",
        *inspect.getsource(normalize_entity_name).splitlines(),
        "",
        *inspect.getsource(_apply_audit_flags).splitlines(),
        "df_clean = _apply_audit_flags(df_clean, parse_money, _is_missing, _parse_strict_date)",
        "",
    ]

    lines += [
        "import json as _metrics_json",
        "df_clean.to_csv(OUTPUT_PATH, index=False, sep=OUTPUT_DELIMITER, encoding='utf-8-sig', quoting=_csv.QUOTE_MINIMAL, lineterminator='\\n')",
        'print(f"Saved {OUTPUT_PATH} ({len(df_clean)} rows x {df_clean.shape[1]} cols)")',
        'print("METRICS_JSON:" + _metrics_json.dumps({"rows_after": len(df_clean), "cols_after": int(df_clean.shape[1]), "quarantine_count": len(quarantine) if "quarantine" in globals() else 0}))',
    ]
    return "\n".join(lines)
