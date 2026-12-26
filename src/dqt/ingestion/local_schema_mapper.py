"""Offline schema inference for multilingual column names and cell contents."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any, Sequence

import pandas as pd

from ..rules.declarative import ISO_CURRENCY_CODES

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
SEMANTIC_WEIGHT = 0.60
CONTENT_WEIGHT = 0.40
DEFAULT_CONFIDENCE_THRESHOLD = 0.58
DEFAULT_MARGIN = 0.06

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "order_id": (
        "order id", "sales order id", "sale id", "id venta", "id de venta",
        "venta id", "numero de venta", "numero de pedido", "pedido id",
        "orden id", "codigo de venta", "nro pedido", "id venda", "numero do pedido",
    ),
    "customer_id": (
        "customer id", "client id", "id cliente", "cliente id", "codigo cliente",
        "identificador cliente", "id consumidor", "id do cliente", "codigo do cliente",
    ),
    "full_name": (
        "full name", "customer name", "client name", "nombre completo",
        "nombre del cliente", "nombre cliente", "razon social",
        "razon social legal", "empresa", "company", "company name",
        "business name", "legal name", "legal entity", "nome completo",
        "nome do cliente", "nome cliente", "razao social", "nome empresarial",
        "ltda", "spa", "s a", "sa",
    ),
    "email": (
        "email", "e mail", "email address", "customer email", "correo",
        "correo electronico", "correio electronico", "email cliente",
        "endereco de email", "e mail cliente",
    ),
    "phone": (
        "phone", "telephone", "mobile", "cell phone", "contact phone", "telefono",
        "celular", "movil", "telefono de contacto", "celular contacto",
        "celular de contacto", "contacto celular", "telefone", "celular contato",
    ),
    "segment": (
        "segment", "customer segment", "client segment", "segmento",
        "segmento cliente", "grupo de clientes", "porte do cliente",
    ),
    "country": (
        "country", "customer country", "pais", "pais del cliente", "pais de origen",
        "pais do cliente", "pais cliente",
    ),
    "created_at": (
        "created at", "created on", "creation date", "date created",
        "fecha creacion", "fecha de creacion", "fecha registro",
        "data criacao", "data de criacao",
    ),
    "order_date": (
        "order date", "sales date", "sale date", "purchase date", "fecha orden",
        "fecha de orden", "fecha pedido", "fecha de pedido", "fecha venta",
        "fecha documento", "fecha doc", "fec doc", "fec emision",
        "fecha emision", "fecha factura", "invoice date", "issue date",
        "data documento",
        "data pedido", "data do pedido", "data venda",
    ),
    "gross_amount": (
        "gross amount", "gross total", "total amount", "order amount",
        "monto bruto", "monto total", "importe bruto", "valor bruto",
        "valor neto", "valor total", "valor do pedido", "preco total",
        "amount", "importe", "amount clp", "amount usd", "gross value",
    ),
    "qty": (
        "quantity", "qty", "units", "item count", "cantidad", "unidades",
        "quantidade", "qtd", "cantidad de productos",
    ),
    "currency": (
        "currency", "currency code", "iso currency", "moneda", "codigo moneda",
        "divisa", "moeda", "codigo da moeda",
    ),
    "channel": (
        "channel", "sales channel", "sale channel", "canal", "canal de venta",
        "canal venta", "canal de vendas", "meio de venda",
    ),
    "status": (
        "status", "order status", "sale status", "state", "estado",
        "estado pedido", "estado de pedido", "situacion", "situacao",
    ),
    "notes": (
        "notes", "note", "comments", "observations", "remarks", "notas",
        "observaciones", "comentarios", "detalle", "observacoes", "comentarios",
    ),
}

FIELD_DESCRIPTIONS: dict[str, str] = {
    "order_id": "Unique identifier for a sale, order, purchase, or transaction.",
    "customer_id": "Identifier or code for a customer, client, or buyer.",
    "full_name": (
        "A person's complete name, customer name, company name, legal business name, "
        "or registered business entity including Ltda, SpA, and S.A. suffixes."
    ),
    "email": "Email address used to contact a person or customer.",
    "phone": "Telephone, mobile, or cellphone contact number.",
    "segment": "Customer segment, market group, or business category.",
    "country": "Country or nation associated with a customer or transaction.",
    "created_at": "Timestamp or date when a record was created or registered.",
    "order_date": (
        "Date when a sale, purchase, order, invoice, or other document was issued."
    ),
    "gross_amount": "Total monetary amount, gross value, or order value.",
    "qty": "Quantity, count, or number of units in an order.",
    "currency": "ISO 4217 currency code or monetary denomination.",
    "channel": "Sales channel, source, or method used for an order.",
    "status": "Current state or status of an order or transaction.",
    "notes": "Free-text comments, observations, notes, details, or remarks.",
}

ISO_CURRENCIES = ISO_CURRENCY_CODES
_CURRENCY_MARKER_RE = re.compile(
    r"\b(?:" + "|".join(sorted(ISO_CURRENCIES)) + r")\b",
    re.IGNORECASE,
)

COUNTRIES = frozenset(
    _name
    for _name in (
        "argentina", "bolivia", "brasil", "brazil", "chile", "colombia",
        "costa rica", "cuba", "ecuador", "el salvador", "espana", "spain",
        "guatemala", "haiti", "honduras", "jamaica", "mexico", "nicaragua",
        "panama", "paraguay", "peru", "republica dominicana",
        "dominican republic", "uruguay", "venezuela", "united states",
        "estados unidos", "canada", "albania", "andorra", "austria", "belarus",
        "belgium", "belgica", "bosnia and herzegovina", "bulgaria", "croatia",
        "cyprus", "czech republic", "czechia", "denmark", "dinamarca", "estonia",
        "finland", "finlandia", "france", "francia", "germany", "alemania",
        "greece", "grecia", "hungary", "hungria", "iceland", "islandia",
        "ireland", "irlanda", "italy", "italia", "latvia", "letonia",
        "liechtenstein", "lithuania", "lituania", "luxembourg", "luxemburgo",
        "malta", "moldova", "monaco", "montenegro", "netherlands", "paises bajos",
        "holland", "north macedonia", "norway", "noruega", "poland", "polonia",
        "portugal", "romania", "rumania", "russia", "rusia", "san marino",
        "serbia", "slovakia", "eslovaquia", "slovenia", "eslovenia", "sweden",
        "suecia", "switzerland", "suiza", "ukraine", "ucrania",
        "united kingdom", "reino unido", "vatican city",
    )
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?[\d\s().-]+$")
_DATE_RE = re.compile(
    r"^(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})$"
)
_SUMMARY_RE = re.compile(r"^\s*(?:total|subtotal|resumen|general)\b", re.IGNORECASE)
_FORMULA_SUM_RE = re.compile(r"^\s*=\s*(?:SUM|SUMA)\s*\(", re.IGNORECASE)


def _normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        if bool(pd.isna(value)):
            return True
    except (TypeError, ValueError):
        pass
    return isinstance(value, str) and value.strip().casefold() in {
        "", "na", "n/a", "nan", "none", "null", "tbd", "-",
    }


def _alias_similarity(column_name: str, alias: str) -> float:
    name = _normalize_text(column_name)
    target = _normalize_text(alias)
    if not name or not target:
        return 0.0
    if name == target:
        return 1.0
    name_tokens = set(name.split())
    target_tokens = set(target.split())
    if len(name_tokens) >= 2 and target_tokens and target_tokens <= name_tokens:
        return 0.92
    if len(name_tokens) >= 2 and name_tokens <= target_tokens:
        return 0.88
    return SequenceMatcher(None, name, target).ratio()


def _lexical_similarity(column_name: str, field: str) -> float:
    aliases = (field, *FIELD_ALIASES[field])
    return max(_alias_similarity(column_name, alias) for alias in aliases)


def _exact_alias_fields(column_name: str) -> list[str]:
    normalized_name = _normalize_text(column_name)
    return [
        field
        for field, aliases in FIELD_ALIASES.items()
        if normalized_name
        in {_normalize_text(field), *(_normalize_text(alias) for alias in aliases)}
    ]


@lru_cache(maxsize=1)
def _load_local_embedding_model() -> tuple[Any, Any, str]:
    """Load embeddings only from the local Hugging Face cache; never access network."""
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None, None, "optional_dependency_missing"

    try:
        model = SentenceTransformer(
            MODEL_NAME,
            device="cpu",
            local_files_only=True,
            trust_remote_code=False,
        )
        descriptions = [
            f"{field}. {FIELD_DESCRIPTIONS[field]} "
            f"Aliases: {', '.join(FIELD_ALIASES[field])}."
            for field in FIELD_ALIASES
        ]
        vectors = model.encode(
            descriptions,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
    except (OSError, RuntimeError, ValueError):
        return None, None, "model_not_available_in_local_cache"
    return model, vectors, "loaded_from_local_cache"


def _semantic_scores(
    column_name: str,
    model: Any,
    field_vectors: Any,
) -> dict[str, float]:
    lexical = {
        field: 0.5 + 0.5 * _lexical_similarity(column_name, field)
        for field in FIELD_ALIASES
    }
    if model is None or field_vectors is None:
        scores = lexical
    else:
        query = model.encode(
            [str(column_name)],
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )[0]
        similarities = field_vectors @ query
        scores = {
            field: max(
                lexical[field],
                max(0.0, min(1.0, 0.5 + 0.5 * float(similarity))),
            )
            for field, similarity in zip(FIELD_ALIASES, similarities)
        }

    exact_matches = _exact_alias_fields(column_name)
    if len(exact_matches) == 1:
        exact_field = exact_matches[0]
        scores[exact_field] = 1.0
        for field in scores:
            if field != exact_field:
                scores[field] = min(scores[field], 0.5)
    return scores


def _ratio(values: list[str], predicate: Any) -> float:
    return (
        sum(1 for value in values if predicate(value)) / len(values)
        if values
        else 0.0
    )


def _content_scores(values: list[Any]) -> dict[str, float]:
    strings = [str(value).strip() for value in values if not _is_missing(value)]
    normalized = [_normalize_text(value) for value in strings]
    if not strings:
        return {field: 0.0 for field in FIELD_ALIASES}

    email_ratio = _ratio(strings, lambda value: bool(_EMAIL_RE.fullmatch(value)))
    phone_ratio = _ratio(
        strings,
        lambda value: bool(_PHONE_RE.fullmatch(value))
        and 7 <= len(re.sub(r"\D", "", value)) <= 15,
    )
    currency_ratio = _ratio(
        strings, lambda value: value.strip().upper() in ISO_CURRENCIES
    )
    country_ratio = _ratio(normalized, lambda value: value in COUNTRIES)
    date_ratio = _ratio(strings, lambda value: bool(_DATE_RE.fullmatch(value)))

    from ..rules.declarative import parse_money

    numeric = [parse_money(value) for value in strings]
    numeric_ratio = sum(value is not None for value in numeric) / len(strings)
    numeric_values = [value for value in numeric if value is not None]
    integer_small_ratio = (
        sum(float(value).is_integer() and abs(value) <= 10000 for value in numeric_values)
        / len(numeric_values)
        if numeric_values
        else 0.0
    )
    money_marker_ratio = _ratio(
        strings,
        lambda value: bool(
            re.search(r"[$€£]", value)
            or _CURRENCY_MARKER_RE.search(value)
        )
        or ("," in value and "." in value),
    )

    categories = {
        "segment": {"smb", "enterprise", "mid market", "retail", "consumer", "b2b", "b2c"},
        "channel": {"web", "online", "retail", "store", "marketplace", "app", "pos", "b2b"},
        "status": {
            "pending", "paid", "cancelled", "canceled", "refunded", "shipped",
            "delivered", "completed", "active", "inactive", "pendiente", "pagado",
        },
    }
    category_scores = {
        field: _ratio(normalized, lambda value, options=options: value in options)
        for field, options in categories.items()
    }
    order_id_ratio = _ratio(
        strings,
        lambda value: bool(
            re.match(r"^(?:vta|ord|order|sale|venta|pedido|fac|inv)[-_]?\w+", value, re.I)
        ),
    )
    customer_id_ratio = _ratio(
        strings,
        lambda value: bool(
            re.match(r"^(?:cli|cust|customer|client|cliente)[-_]?\w+", value, re.I)
        ),
    )
    name_ratio = _ratio(
        strings,
        lambda value: len(re.findall(r"[^\W\d_]+", value, re.UNICODE)) >= 2
        and not any(character.isdigit() for character in value)
        and not bool(_EMAIL_RE.fullmatch(value)),
    )
    long_text_ratio = _ratio(strings, lambda value: len(value) >= 20)
    unique_ratio = len(set(normalized)) / max(len(normalized), 1)

    return {
        "order_id": order_id_ratio,
        "customer_id": customer_id_ratio,
        "full_name": name_ratio,
        "email": 1.0 if email_ratio > 0.5 else email_ratio,
        "phone": 1.0 if phone_ratio > 0.5 else phone_ratio,
        "segment": category_scores["segment"],
        "country": 1.0 if country_ratio > 0.5 else country_ratio,
        "created_at": 1.0 if date_ratio > 0.5 else date_ratio,
        "order_date": 1.0 if date_ratio > 0.5 else date_ratio,
        "gross_amount": numeric_ratio * money_marker_ratio,
        "qty": numeric_ratio * integer_small_ratio * 0.25,
        "currency": 1.0 if currency_ratio > 0.5 else currency_ratio,
        "channel": category_scores["channel"],
        "status": category_scores["status"],
        "notes": long_text_ratio * unique_ratio * 0.5,
    }


def infer_schema_mapping(
    frame: pd.DataFrame,
    *,
    sample_size: int = 30,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    minimum_margin: float = DEFAULT_MARGIN,
    use_embeddings: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Infer canonical fields from headers and sampled values, then rename safely."""
    model, field_vectors, model_status = (
        _load_local_embedding_model() if use_embeddings else (None, None, "disabled")
    )
    occupied = {
        _normalize_text(column).replace(" ", "_")
        for column in frame.columns
        if _normalize_text(column).replace(" ", "_") in FIELD_ALIASES
    }
    proposals: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []

    for column in frame.columns:
        normalized_name = _normalize_text(column).replace(" ", "_")
        sample = frame[column].head(sample_size).tolist()
        semantic = _semantic_scores(str(column), model, field_vectors)
        content = _content_scores(sample)
        combined = {
            field: SEMANTIC_WEIGHT * semantic[field] + CONTENT_WEIGHT * content[field]
            for field in FIELD_ALIASES
        }
        ranked = sorted(combined.items(), key=lambda item: item[1], reverse=True)
        best_field, best_score = ranked[0]
        second_score = ranked[1][1]

        if normalized_name in FIELD_ALIASES:
            continue
        exact_fields = _exact_alias_fields(str(column))
        if len(exact_fields) == 1:
            exact_field = exact_fields[0]
            if exact_field not in occupied:
                proposals.append({
                    "source": str(column),
                    "field": exact_field,
                    "confidence": 1.0,
                    "semantic_score": 1.0,
                    "content_score": content[exact_field],
                })
            continue
        if (
            best_field == "gross_amount"
            and re.search(
                r"\b(?:salary|wage|compensation|discount|tax|shipping|freight|fee|cost)\b",
                _normalize_text(column),
            )
        ):
            continue
        if (
            content["created_at"] > 0.5
            and content["order_date"] > 0.5
            and abs(semantic["created_at"] - semantic["order_date"]) < 0.2
            and max(
                _lexical_similarity(str(column), "created_at"),
                _lexical_similarity(str(column), "order_date"),
            ) < 0.9
        ):
            ambiguous.append({
                "column": str(column),
                "candidates": [
                    {"field": field, "confidence": round(combined[field], 4)}
                    for field in ("created_at", "order_date")
                ],
            })
            continue
        if best_score < confidence_threshold:
            continue
        if best_score - second_score < minimum_margin:
            ambiguous.append({
                "column": str(column),
                "candidates": [
                    {"field": field, "confidence": round(score, 4)}
                    for field, score in ranked[:3]
                ],
            })
            continue
        if best_field not in occupied:
            proposals.append({
                "source": str(column),
                "field": best_field,
                "confidence": best_score,
                "semantic_score": semantic[best_field],
                "content_score": content[best_field],
            })

    proposals.sort(key=lambda item: item["confidence"], reverse=True)
    mapping: dict[str, str] = {}
    confidence: dict[str, float] = {}
    for proposal in proposals:
        field = proposal["field"]
        if field in occupied or field in mapping.values():
            continue
        mapping[proposal["source"]] = field
        confidence[proposal["source"]] = round(proposal["confidence"], 4)
        occupied.add(field)

    prepared = frame.rename(columns=mapping).copy()
    metadata = {
        "mapping": mapping,
        "confidence": confidence,
        "ambiguous": ambiguous,
        "unmapped_columns": [
            str(column) for column in frame.columns
            if str(column) not in mapping
            and _normalize_text(column).replace(" ", "_") not in FIELD_ALIASES
        ],
        "method": (
            "sentence-transformers-local"
            if model is not None
            else "offline-alias-and-content"
        ),
        "model": MODEL_NAME if model is not None else None,
        "model_status": model_status,
        "semantic_weight": SEMANTIC_WEIGHT,
        "content_weight": CONTENT_WEIGHT,
        "confidence_threshold": confidence_threshold,
        "sample_size": sample_size,
        "offline": True,
    }
    return prepared, metadata


def select_header_row(rows: Sequence[Sequence[Any]], *, limit: int = 15) -> int:
    """Choose a dense, text-heavy header with semantic field-name matches."""
    if not rows:
        return 0

    total_columns = max((len(row) for row in rows), default=0)
    if total_columns == 0:
        return 0
    candidates: list[tuple[float, int, int]] = []

    for index, row in enumerate(rows[:limit]):
        cells = [str(value).strip() if value is not None else "" for value in row]
        nonempty = [cell for cell in cells if cell]
        if not nonempty or max(map(len, nonempty)) > 80:
            continue
        density = len(nonempty) / max(len(row), total_columns)
        text_ratio = sum(
            1 for cell in nonempty
            if _normalize_text(cell) and not re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?", cell)
        ) / len(nonempty)
        matched = [
            max(_lexical_similarity(cell, field) for field in FIELD_ALIASES)
            for cell in nonempty
        ]
        semantic_matches = sum(score >= 0.72 for score in matched)
        semantic_ratio = semantic_matches / len(nonempty)
        if semantic_matches < 2 and not (
            total_columns == 1 and semantic_matches == 1 and matched[0] >= 0.9
        ):
            continue
        score = 0.35 * density + 0.20 * text_ratio + 0.45 * semantic_ratio
        candidates.append((score, semantic_ratio, index))

    if candidates:
        best = max(candidates, key=lambda item: (item[0], item[1], -item[2]))
        if best[0] >= 0.42:
            return best[2]

    from .layout import detect_header_row

    return detect_header_row(rows)


def prepare_ingested_frame(
    frame: pd.DataFrame,
    *,
    header_row: int,
    formula_row_positions: set[int] | None = None,
    use_embeddings: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Remove summary rows, infer schema locally, and return transparent metadata."""
    from .layout import drop_empty_rows, drop_summary_rows

    cleaned, summary_removed_positions = drop_summary_rows(
        frame,
        formula_row_positions=formula_row_positions or set(),
    )
    cleaned, empty_removed_positions = drop_empty_rows(cleaned)
    mapped, metadata = infer_schema_mapping(
        cleaned,
        use_embeddings=use_embeddings,
    )
    metadata["header_row"] = int(header_row)
    metadata["summary_row_positions"] = summary_removed_positions
    metadata["summary_rows_removed"] = len(summary_removed_positions)
    metadata["empty_rows_removed"] = len(empty_removed_positions)
    return mapped, metadata
