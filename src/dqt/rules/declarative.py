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

import phonenumbers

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

_EMAIL_RE = re.compile(
    r"^(?!.*\.\.)[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
)


def is_valid_email(value: Any) -> bool:
    if value is None or is_missing_value(value):
        return True  # missing handled by missing rules, not email validator
    return bool(_EMAIL_RE.match(str(value).strip()))


def _parse_phone_number(value: Any, region: str | None = None) -> Any | None:
    """Parse a phone token with an optional ISO 3166-1 alpha-2 region."""
    if value is None or is_missing_value(value):
        return None
    token = str(value).strip()
    if not re.fullmatch(r"\+?[\d\s().-]+", token):
        return None
    digits = re.sub(r"\D", "", token)
    if not 7 <= len(digits) <= 15:
        return None
    if token.startswith("00"):
        token = "+" + re.sub(r"^00\s*", "", token)
    parse_region = None if token.startswith("+") else region
    try:
        return phonenumbers.parse(token, parse_region)
    except phonenumbers.NumberParseException:
        return None


def is_valid_phone(value: Any, region: str | None = None) -> bool:
    """Validate phone syntax and number assignment using libphonenumber."""
    if value is None or is_missing_value(value):
        return True
    parsed = _parse_phone_number(value, region)
    return parsed is not None and phonenumbers.is_valid_number(parsed)


def phone_region_for_country(
    country: Any,
    country_rules: dict[str, Any] | None = None,
) -> str | None:
    """Resolve a configured country name or ISO alpha-2 token to a phone region."""
    if country is None or is_missing_value(country):
        return None
    token = str(country).strip().casefold()
    rule = (country_rules or {}).get(token, {})
    region = str(rule.get("region_code", "")).upper()
    if not region and len(token) == 2:
        region = {"uk": "GB"}.get(token, token.upper())
    return region if region in phonenumbers.SUPPORTED_REGIONS else None


def is_valid_phone_for_country(
    value: Any,
    country: Any,
    country_rules: dict[str, Any] | None = None,
) -> bool:
    """Validate a phone with libphonenumber against a country or ISO region."""
    if value is None or is_missing_value(value):
        return True
    region = phone_region_for_country(country, country_rules)
    if region is None:
        return is_valid_phone(value)
    parsed = _parse_phone_number(value, region)
    if parsed is None or not phonenumbers.is_valid_number(parsed):
        return False
    return phonenumbers.region_code_for_number(parsed) == region


ISO_CURRENCY_CODES = frozenset(
    "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND "
    "BOB BOV BRL BSD BTN BWP BYN BYR BZD CAD CDF CHE CHF CHW CLF CLP CNY COP "
    "COU CRC CUC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL "
    "GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD "
    "JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL "
    "MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR MZN NAD NGN NIO NOK NPR "
    "NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG "
    "SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY "
    "TTD TWD TZS UAH UGX USD USN UYI UYU UYW UZS VED VES VND VUV WST XAF XAG "
    "XAU XBA XBB XBC XBD XCD XCG XDR XOF XPD XPF XPT XSU XTS XUA XXX YER ZAR "
    "ZMW ZWG".split()
)
_CURRENCY_CODE_PATTERN = "(?:" + "|".join(sorted(ISO_CURRENCY_CODES)) + ")"


def parse_money(value: Any, currency: str | None = None) -> float | None:
    """Locale-aware currency/number parsing.

    Handles "1,850.50" (en us), "89.990,00" (es), "3,150.75" (es),
    "-15,000", "45,990" and bare integers. Returns None when unparseable.
    """
    if value is None or is_missing_value(value):
        return None
    s = str(value).strip()
    s = re.sub(
        rf"^{_CURRENCY_CODE_PATTERN}(?=\s|[+-]?\d)\s*",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        rf"\s*{_CURRENCY_CODE_PATTERN}$",
        "",
        s,
        flags=re.IGNORECASE,
    )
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
        if len(parts) > 2:
            if (
                0 < len(parts[-1]) <= 2
                and all(len(group) == 3 for group in parts[1:-1])
            ):
                s = "".join(parts[:-1]) + "." + parts[-1]
            elif all(len(group) == 3 for group in parts[1:]):
                s = "".join(parts)
        elif len(parts) == 2 and len(parts[1]) == 3:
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
    """Find positive amount outliers per currency with robust relative floors."""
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
    mad_multiplier = float(spec.get("mad_multiplier", 3.5))
    relative_floor_multiplier = float(
        spec.get("relative_floor_multiplier", 5.0)
    )
    spike_ratio = float(spec.get("repeated_spike_ratio", 10.0))
    records: list[dict[str, Any]] = []
    for currency, values in groups.items():
        if len(values) < minimum_size:
            continue
        amounts = pd.Series([amount for _, _, amount in values], dtype=float)
        q1, q3 = amounts.quantile(0.25), amounts.quantile(0.75)
        median = float(amounts.median())
        mad = float((amounts - median).abs().median())
        upper_iqr = float(q3 + multiplier * (q3 - q1))
        upper_mad = median + mad_multiplier * 1.4826 * mad
        upper = max(
            upper_iqr,
            upper_mad,
            median * relative_floor_multiplier,
        )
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

        maximum = max(amount for _, _, amount in values)
        repeated_maximum = [
            item for item in values if item[2] == maximum
        ]
        lower_amounts = [amount for _, _, amount in values if amount < maximum]
        if len(repeated_maximum) >= 2 and lower_amounts:
            baseline_median = float(pd.Series(lower_amounts, dtype=float).median())
            spike_threshold = baseline_median * spike_ratio
            if maximum > spike_threshold:
                recorded_indices = {
                    record["index"] for record in records
                    if record["currency"] == currency
                }
                for idx, raw, amount in repeated_maximum:
                    if idx in recorded_indices:
                        continue
                    records.append({
                        "index": idx,
                        "currency": currency,
                        "value": raw,
                        "amount": amount,
                        "threshold": spike_threshold,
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
            pd.Series(False, index=data.index, dtype=bool)
            if flag_column
            else None
        )
        country_flag_column = fmt.get("country_flag_column")
        country_flags = (
            pd.Series(False, index=data.index, dtype=bool)
            if country_flag_column
            else None
        )
        for idx, raw in data[column].items():
            if is_missing_value(raw, missing_extra):
                if format_flags is not None:
                    format_flags.at[idx] = False
                continue
            is_err = False
            country_column = fmt.get("country_column")
            country = (
                data.at[idx, country_column]
                if country_column in data.columns
                else None
            )
            if kind == "email":
                is_err = not is_valid_email(raw)
                if is_err:
                    _note(idx, column, raw, "format:email", "error")
            elif kind == "phone":
                country_region = phone_region_for_country(
                    country, phone_country_rules
                )
                phone_valid = is_valid_phone(raw, country_region)
                is_err = not phone_valid
                if is_err:
                    if country_flags is not None:
                        country_flags.at[idx] = False
                    _note(idx, column, raw, "format:phone", "error")
                elif country_flags is not None and country_region is not None:
                    matches_country = is_valid_phone_for_country(
                        raw, country, phone_country_rules
                    )
                    country_flags.at[idx] = matches_country
                    if not matches_country:
                        _note(
                            idx,
                            column,
                            raw,
                            "format:phone_country",
                            "warning",
                        )
                elif country_flags is not None and not is_missing_value(
                    country, missing_extra
                ):
                    country_flags.at[idx] = False
            if kind in {"email", "phone"} and format_flags is not None:
                format_flags.at[idx] = bool(
                    is_valid_email(raw)
                    if kind == "email"
                    else is_valid_phone(raw, country_region)
                )
            if is_err and quarantine_mode == "extract":
                rows_to_extract.add(idx)
        if format_flags is not None:
            data[flag_column] = format_flags
        if country_flags is not None:
            data[country_flag_column] = country_flags

    # 3. Ranges (min/max)
    ranges: dict[str, Any] = rules.get("ranges", {}) or {}
    for column, spec in ranges.items():
        if column not in data.columns:
            continue
        how = spec.get("on_violation", spec.get("on_error", "quarantine"))
        flag_column = spec.get("flag_column")
        range_flags = (
            pd.Series(False, index=data.index, dtype=bool)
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
            outlier_flags = pd.Series(False, index=data.index, dtype=bool)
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
        check_flags = pd.Series(False, index=data.index, dtype=bool)
        for idx, quantity in data[quantity_column].items():
            status = data.at[idx, status_column]
            if is_missing_value(quantity, missing_extra) or is_missing_value(
                status, missing_extra
            ):
                check_flags.at[idx] = False
                continue
            parsed = parse_money(quantity)
            if parsed is None:
                check_flags.at[idx] = False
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
        + "_CURRENCY_CODE_PATTERN = " + repr(_CURRENCY_CODE_PATTERN) + "\n\n\n"
        + "import phonenumbers\n"
        + "import re as _dqt_re\n"
        + "_EMAIL_RE = _dqt_re.compile(" + repr(_EMAIL_RE.pattern) + ")\n\n\n"
    )
    return consts + "\n\n".join(
        inspect.getsource(fn)
        for fn in (
            is_missing_value,
            pd_isna,
            is_valid_email,
            phone_region_for_country,
            _parse_phone_number,
            is_valid_phone,
            is_valid_phone_for_country,
            parse_money,
            currency_outlier_records,
            paid_zero_quantity_rows,
            apply_rules,
        )
    )