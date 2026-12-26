"""Declarative rules engine: single source of truth for cleaning rules.

The schema (JSON, versioned) defines rules once; the dry-run path
(``apply_rules``) and the generated client script (``rules_runtime_source``)
execute byte-identical logic with identical serialized schema, so API and
exported .py cannot diverge.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

# ---------------------------------------------------------------------------
# Schema loading
# ---------------------------------------------------------------------------

_SCHEMA_PATH = Path(__file__).parent / "schema.json"


def load_rules_schema(path: str | Path | None = None) -> dict[str, Any]:
    """Load the versioned rules schema (JSON)."""
    target = Path(path) if path is not None else _SCHEMA_PATH
    with target.open("r", encoding="utf-8") as fh:
        schema = json.load(fh)
    _validate_schema(schema)
    return schema


def _validate_schema(schema: dict[str, Any]) -> None:
    if not isinstance(schema, dict):
        raise ValueError("El esquema de reglas debe ser un objeto JSON.")
    if "version" not in schema:
        raise ValueError("El esquema de reglas requiere el campo 'version'.")
    if not isinstance(schema.get("rules", {}), dict):
        raise ValueError("El esquema de reglas requiere 'rules' (objeto).")


# ---------------------------------------------------------------------------
# Missing-value aliases (shared with cleaning pipeline)
# ---------------------------------------------------------------------------

DEFAULT_MISSING_TOKENS: tuple[str, ...] = (
    "",
    "n/a",
    "na",
    "null",
    "none",
    "nan",
    "tbd",
    "-",
)


def is_missing_value(
    val: Any,
    extra_missing_tokens: tuple[str, ...] = (),
) -> bool:
    """Return True when *val* is a configurable missing token.

    Recognizes None, pandas NA/NaN and a configurable alias catalog
    (case-insensitive, trimmed): N/A, NA, NULL, NONE, NAN, TBD, "-".
    Precision detail: numeric -1200.0 is NOT missing; only the exact token "-"
    (single dash) is, and "-15,000" is not.
    """
    if val is None:
        return True
    if isinstance(val, float) and pd_isna(val):
        return True
    if not isinstance(val, (str, int, float, bool)):
        try:
            if pd_isna(val):
                return True
        except (TypeError, ValueError):
            pass
    if isinstance(val, str):
        stripped = val.strip()
        if stripped.lower() in DEFAULT_MISSING_TOKENS:
            return True
        if extra_missing_tokens and stripped.lower() in {
            str(t).strip().lower() for t in extra_missing_tokens
        }:
            return True
    return False


def pd_isna(val: Any) -> bool:  # pragma: no cover - trivial import shim
    import pandas as pd

    return bool(pd.isna(val))


# ---------------------------------------------------------------------------
# Validators (deterministic; same code embedded in generated script)
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def is_valid_email(value: Any) -> bool:
    if value is None or is_missing_value(value):
        return True  # missing handled by missing rules, not email validator
    return bool(_EMAIL_RE.match(str(value).strip()))


def is_valid_phone(value: Any) -> bool:
    """Lenient phone check: digits/+/space/dash/- minimum 7 digits."""
    if value is None or is_missing_value(value):
        return True
    digits = re.sub(r"[^0-9]", "", str(value))
    return 7 <= len(digits) <= 15


def is_valid_phone_for_country(
    value: Any,
    country: Any,
    country_rules: dict[str, Any] | None = None,
) -> bool:
    """Validate national phone length and international prefix when country is known."""
    if value is None or is_missing_value(value):
        return True
    if country is None or is_missing_value(country):
        return is_valid_phone(value)

    country_token = str(country).strip().casefold()
    rule = (country_rules or {}).get(country_token)
    if rule is None:
        return is_valid_phone(value)

    calling_code = str(rule.get("calling_code", ""))
    national_lengths = tuple(int(length) for length in rule.get("national_lengths", ()))
    national_prefixes = tuple(
        str(prefix) for prefix in rule.get("national_prefixes", ())
    )
    if not calling_code or not national_lengths:
        raise ValueError(f"Regla telefónica incompleta para el país {country_token!r}.")
    raw = str(value).strip()
    international = raw.startswith("+") or raw.startswith("00")
    digits = re.sub(r"[^0-9]", "", raw)
    if raw.startswith("00"):
        digits = digits[2:]
    if international:
        if not digits.startswith(calling_code):
            return False
        digits = digits[len(calling_code):]
    elif len(digits) > max(national_lengths) and digits.startswith(calling_code):
        digits = digits[len(calling_code):]

    if len(digits) not in national_lengths:
        return False
    return not national_prefixes or any(
        digits.startswith(prefix) for prefix in national_prefixes
    )


def parse_money(value: Any, currency: str | None = None) -> float | None:
    """Locale-aware currency/number parsing.

    Handles "1,850.50" (en us), "89.990,00" (es), "3,150.75" (es),
    "-15,000", "45,990" and bare integers. Returns None when unparseable.
    """
    if value is None or is_missing_value(value):
        return None
    s = str(value).strip()
    s = re.sub(r"^(?:USD|CLP|EUR)\s*", "", s, flags=re.IGNORECASE)
    s = s.replace(" ", "").replace("$", "").replace("%", "")
    if s in ("", "N/A", "NULL", "Null", "nan", "NaN"):
        return None
    # Mixed thousands+decimal: decide by the last separator.
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            # es style: 89.990,00 -> 89990.0 ; decimal is the comma
            s = s.replace(".", "").replace(",", ".")
        else:
            # en style: 1,850.50 -> 1850.5 ; decimal is the dot
            s = s.replace(",", "")
    elif "," in s:
        # Repeated separators with a short last group use that group as decimals.
        parts = s.split(",")
        if len(parts) > 2 and 0 < len(parts[-1]) <= 2:
            s = "".join(parts[:-1]) + "." + parts[-1]
        elif len(parts) > 2:
            s = "".join(parts)
        elif len(parts) == 2 and len(parts[1]) == 3 and currency is not None:
            # treat as thousands only for known big-money columns
            s = s.replace(",", "")
        elif len(parts) == 2 and len(parts[1]) <= 2:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "." in s:
        parts = s.split(".")
        if len(parts) == 2 and len(parts[1]) == 3:
            s = s.replace(".", "")  # thousands only
    try:
        return float(s)
    except ValueError:
        return None


def currency_outlier_records(
    frame: Any,
    amount_column: str,
    spec: dict[str, Any],
    missing_extra: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Return positive amount outliers grouped by currency using the configured IQR."""
    import pandas as pd

    currency_column = spec.get("currency_column")
    if amount_column not in frame.columns or currency_column not in frame.columns:
        return []

    groups: dict[str, list[tuple[Any, Any, float]]] = {}
    for idx, raw in frame[amount_column].items():
        currency = frame.at[idx, currency_column]
        if is_missing_value(raw, missing_extra) or is_missing_value(
            currency, missing_extra
        ):
            continue
        amount = parse_money(raw)
        if amount is None or amount <= 0:
            continue
        token = str(currency).strip().upper()
        groups.setdefault(token, []).append((idx, raw, amount))

    minimum_size = int(spec.get("minimum_group_size", 8))
    multiplier = float(spec.get("iqr_multiplier", 1.5))
    records: list[dict[str, Any]] = []
    for currency, values in groups.items():
        if len(values) < minimum_size:
            continue
        amounts = pd.Series([amount for _, _, amount in values], dtype=float)
        q1, q3 = amounts.quantile(0.25), amounts.quantile(0.75)
        upper = float(q3 + multiplier * (q3 - q1))
        for idx, raw, amount in values:
            if amount > upper:
                records.append({
                    "index": idx,
                    "currency": currency,
                    "value": raw,
                    "amount": amount,
                    "threshold": upper,
                    "group_size": len(values),
                })
    return records


def paid_zero_quantity_rows(
    frame: Any,
    spec: dict[str, Any],
    missing_extra: tuple[str, ...] = (),
) -> list[Any]:
    quantity_column = spec.get("quantity_column")
    status_column = spec.get("status_column")
    if quantity_column not in frame.columns or status_column not in frame.columns:
        return []
    paid_values = {str(value).strip().casefold() for value in spec.get("paid_values", ())}
    rows = []
    for idx, quantity in frame[quantity_column].items():
        status = frame.at[idx, status_column]
        if is_missing_value(quantity, missing_extra) or is_missing_value(
            status, missing_extra
        ):
            continue
        parsed = parse_money(quantity)
        if (
            parsed == 0
            and str(status).strip().casefold() in paid_values
        ):
            rows.append(idx)
    return rows


# ---------------------------------------------------------------------------
# Main entry: apply schema rules to a frame; returns (frame, quarantine)
# ---------------------------------------------------------------------------

_QUARANTINE_FIELDS = ("row", "column", "value", "rule", "severity")


def apply_rules(
    frame: Any,
    schema: dict[str, Any],
    *,
    missing_extra: tuple[str, ...] = (),
    quarantine_mode: Literal["audit", "extract"] = "audit",
) -> tuple[Any, list[dict[str, Any]]]:
    """Apply all schema rules to *frame*.

    Returns a new frame and a quarantine list with
    {row, column, value, rule, severity} entries. Never mutates ``frame``.

    quarantine_mode:
      - "audit" (default): rows kept in main output, errors logged in quarantine list.
      - "extract": rows with format errors and quarantinable range violations are
        removed from main output and collected into quarantine.
    """
    import pandas as pd

    data = frame.copy()
    quarantine: list[dict[str, Any]] = []
    rules: dict[str, Any] = schema.get("rules", {})
    rows_to_extract: set[int] = set()

    def _note(row: int, column: str, value: Any, rule: str, severity: str) -> None:
        quarantine.append(
            {
                "row": int(row),
                "column": str(column),
                "value": str(value),
                "rule": str(rule),
                "severity": str(severity),
            }
        )

    # 1. Catalogs / mappings
    catalogs: dict[str, Any] = rules.get("catalogs", {}) or {}
    for column, mapping in catalogs.items():
        if column not in data.columns:
            continue
        alias: dict[str, str] = mapping.get("aliases", {}) or {}
        casefold = bool(mapping.get("casefold", True))
        fallback: str | None = mapping.get("fallback")
        for idx, raw in data[column].items():
            if is_missing_value(raw, missing_extra):
                continue
            token = str(raw).strip().lower() if casefold else str(raw).strip()
            if token in alias:
                data.at[idx, column] = alias[token]
            elif fallback is not None:
                data.at[idx, column] = fallback
            else:
                _note(idx, column, raw, f"catalog:{column}", "error")

    # 2. Formats (email, phone)
    formats: dict[str, Any] = rules.get("formats", {}) or {}
    phone_country_rules: dict[str, Any] = rules.get("phone_country_rules", {}) or {}
    for column, fmt in formats.items():
        if column not in data.columns:
            continue
        kind = fmt.get("type")
        flag_column = fmt.get("flag_column")
        format_flags = (
            pd.Series(pd.NA, index=data.index, dtype="boolean")
            if flag_column
            else None
        )
        for idx, raw in data[column].items():
            if is_missing_value(raw, missing_extra):
                continue
            is_err = False
            country_column = fmt.get("country_column")
            country = (
                data.at[idx, country_column]
                if country_column in data.columns
                else None
            )
            if kind == "email" and not is_valid_email(raw):
                _note(idx, column, raw, "format:email", "error")
                is_err = True
            elif kind == "phone" and not is_valid_phone_for_country(
                raw, country, phone_country_rules
            ):
                _note(idx, column, raw, "format:phone", "error")
                is_err = True
            if kind in {"email", "phone"} and format_flags is not None:
                format_flags.at[idx] = not is_err
            if is_err and quarantine_mode == "extract":
                rows_to_extract.add(idx)
        if format_flags is not None:
            data[flag_column] = format_flags

    # 3. Ranges (min/max)
    ranges: dict[str, Any] = rules.get("ranges", {}) or {}
    for column, spec in ranges.items():
        if column not in data.columns:
            continue
        how = spec.get("on_violation", spec.get("on_error", "quarantine"))
        flag_column = spec.get("flag_column")
        range_flags = (
            pd.Series(pd.NA, index=data.index, dtype="boolean")
            if flag_column
            else None
        )
        for idx, raw in data[column].items():
            if is_missing_value(raw, missing_extra):
                continue
            parsed = parse_money(raw, currency=spec.get("currency"))
            if parsed is None:
                _note(idx, column, raw, "range:parse", "error")
                if quarantine_mode == "extract":
                    rows_to_extract.add(idx)
                continue
            lo, hi = spec.get("min"), spec.get("max")
            out = (lo is not None and parsed < lo) or (hi is not None and parsed > hi)
            if range_flags is not None:
                range_flags.at[idx] = out
            if out:
                if how == "review":
                    _note(idx, column, raw, "range:out", "warning")
                elif how == "quarantine":
                    _note(idx, column, raw, "range:out", "error")
                    if quarantine_mode == "extract":
                        rows_to_extract.add(idx)
                else:
                    raise ValueError(
                        f"Acción de rango no admitida para «{column}»: {how!r}."
                    )
        if range_flags is not None:
            data[flag_column] = range_flags

    # 4. Currency-aware outlier review
    currency_outlier_specs: dict[str, Any] = rules.get("currency_outliers", {}) or {}
    for column, spec in currency_outlier_specs.items():
        if column not in data.columns:
            continue
        outliers = currency_outlier_records(data, column, spec, missing_extra)
        flag_column = spec.get("flag_column")
        if flag_column:
            outlier_flags = pd.Series(pd.NA, index=data.index, dtype="boolean")
            currency_column = spec.get("currency_column")
            if currency_column in data.columns:
                for idx, raw in data[column].items():
                    currency = data.at[idx, currency_column]
                    if not is_missing_value(raw, missing_extra) and not is_missing_value(
                        currency, missing_extra
                    ) and parse_money(raw) is not None:
                        outlier_flags.at[idx] = False
            for record in outliers:
                outlier_flags.at[record["index"]] = True
            data[flag_column] = outlier_flags
        for record in outliers:
            _note(
                record["index"],
                column,
                record["value"],
                "currency:outlier",
                "warning",
            )

    if quarantine_mode == "extract" and rows_to_extract:
        data = data.drop(index=list(rows_to_extract)).copy()

    # 5. Numeric coercion for declared numeric columns
    numeric_specs: dict[str, Any] = schema.get("numeric_columns", {}) or {}
    for column, spec in numeric_specs.items():
        if column not in data.columns:
            continue
        parsed_col: list[Any] = []
        for idx, raw in data[column].items():
            if is_missing_value(raw, missing_extra):
                parsed_col.append(None)
                continue
            parsed = parse_money(raw, currency=spec.get("currency"))
            if parsed is None:
                _note(idx, column, raw, spec.get("rule", "numeric:parse"), "error")
                parsed_col.append(None)
            else:
                parsed_col.append(parsed)
        data[column] = parsed_col

    # 6. Cross-column business checks
    business_checks: dict[str, Any] = rules.get("business_checks", {}) or {}
    for name, spec in business_checks.items():
        quantity_column = spec.get("quantity_column")
        status_column = spec.get("status_column")
        flag_column = spec.get("flag_column")
        if quantity_column not in data.columns or status_column not in data.columns:
            continue
        check_flags = pd.Series(pd.NA, index=data.index, dtype="boolean")
        for idx, quantity in data[quantity_column].items():
            status = data.at[idx, status_column]
            if is_missing_value(quantity, missing_extra) or is_missing_value(
                status, missing_extra
            ):
                continue
            parsed = parse_money(quantity)
            if parsed is None:
                continue
            flagged = (
                parsed == 0
                and str(status).strip().casefold()
                in {str(value).strip().casefold() for value in spec.get("paid_values", ())}
            )
            check_flags.at[idx] = flagged
            if flagged:
                _note(idx, quantity_column, quantity, f"business:{name}", "warning")
        if flag_column:
            data[flag_column] = check_flags

    # 7. Duplicates by normalized key
    dup_spec: dict[str, Any] = rules.get("dedup", {}) or {}
    if dup_spec.get("enabled") and dup_spec.get("key_columns"):
        keys = [c for c in dup_spec["key_columns"] if c in data.columns]
        if keys:
            keep = dup_spec.get("keep", "first")
            normalize = str(dup_spec.get("normalize", "casefold")).lower()
            temp_key = "__dqt_dedup_key__"
            complete_keys = ~data[keys].apply(
                lambda column: column.map(
                    lambda value: is_missing_value(value, missing_extra)
                )
            ).any(axis=1)
            if normalize == "none":
                data[temp_key] = pd.Series(
                    [
                        str(tuple(data.at[i, c] for c in keys)).strip()
                        for i in data.index
                    ],
                    index=data.index,
                )
            else:
                data[temp_key] = pd.Series(
                    [
                        str(tuple(data.at[i, c] for c in keys)).strip().lower()
                        for i in data.index
                    ],
                    index=data.index,
                )
            drop_rows = pd.Series(False, index=data.index)
            eligible = data.loc[complete_keys]
            drop_rows.loc[eligible.index] = eligible.duplicated(
                subset=[temp_key], keep=keep
            )
            for idx in data.index[drop_rows]:
                _note(
                    idx,
                    "(" + ", ".join(keys) + ")",
                    str(tuple(data.at[idx, c] for c in keys)),
                    "dedup:key",
                    "error",
                )
            data = data.loc[~drop_rows].copy()
            data = data.drop(columns=[temp_key])

    data = data.reset_index(drop=True)
    return data, quarantine


def plan_with_schema(plan: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of *plan* with the versioned declarative schema attached."""
    merged = dict(plan)
    merged["declarative"] = load_rules_schema()
    return merged


def rules_runtime_source() -> str:
    """Return the Python source of the rules logic for embedding in scripts."""
    import inspect

    consts = (
        'DEFAULT_MISSING_TOKENS = ' + repr(tuple(DEFAULT_MISSING_TOKENS)) + "\n\n\n"
        + "import re as _dqt_re\n"
        + "_EMAIL_RE = _dqt_re.compile(" + repr(_EMAIL_RE.pattern) + ")\n\n\n"
    )
    return consts + "\n\n".join(
        inspect.getsource(fn)
        for fn in (
            is_missing_value,
            pd_isna,
            is_valid_email,
            is_valid_phone,
            is_valid_phone_for_country,
            parse_money,
            currency_outlier_records,
            paid_zero_quantity_rows,
            apply_rules,
        )
    )