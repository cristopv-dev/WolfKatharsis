"""Registry of deterministic transformations available to plans."""

from __future__ import annotations

from typing import Any, Mapping

import pandas as pd

from .copying import deep_copy_frame
from .spec import (
    OperationSpec,
    OperationParamError,
    ParamSpec,
    validate_params,
)
from .text import (
    normalize_columns,
    normalize_unicode,
    normalize_whitespace,
    trim_whitespace,
)
from .types import convert_types


_OPERATION_SPECS: tuple[OperationSpec, ...] = (
    OperationSpec(
        id="trim_whitespace",
        name="Eliminar espacios iniciales y finales",
        description=(
            "Aplica `strip()` a los valores de texto seleccionados. Los valores "
            "no texto y los faltantes quedan intactos."
        ),
        params=(
            ParamSpec(
                "columns",
                "string_list",
                required=True,
                min_items=1,
                description="Columnas de texto sobre las que aplicar trim.",
            ),
        ),
        risk="low",
        reversible=False,
        recovery=(
            "No es reversible en la copia: los espacios eliminados no se recuperan. "
            "El frame original permanece intacto y la copia puede descartarse."
        ),
        apply=trim_whitespace,
    ),
    OperationSpec(
        id="normalize_whitespace",
        name="Normalizar espacios repetidos",
        description=(
            "Colapsa secuencias de whitespace a un solo espacio y elimina los "
            "espacios iniciales/finales de los valores de texto seleccionados."
        ),
        params=(
            ParamSpec(
                "columns",
                "string_list",
                required=True,
                min_items=1,
                description="Columnas de texto sobre las que aplicar la normalización.",
            ),
        ),
        risk="low",
        reversible=False,
        recovery=(
            "No es reversible en la copia: los espacios originales no se recuperan. "
            "El frame original permanece intacto y la copia puede descartarse."
        ),
        apply=normalize_whitespace,
    ),
    OperationSpec(
        id="normalize_unicode",
        name="Normalizar Unicode (NFKC/NFC/NFD)",
        description=(
            "Aplica una forma Unicode explícita a los valores de texto seleccionados. "
            "No se aplica sin indicar la forma."
        ),
        params=(
            ParamSpec(
                "columns",
                "string_list",
                required=True,
                min_items=1,
                description="Columnas de texto sobre las que aplicar la normalización.",
            ),
            ParamSpec(
                "form",
                "choice",
                default="NFKC",
                choices=("NFKC", "NFC", "NFD"),
                description="Forma de normalización Unicode.",
            ),
        ),
        risk="low",
        reversible=False,
        recovery=(
            "No es reversible en la copia: la forma original no se recupera. "
            "El frame original permanece intacto y la copia puede descartarse."
        ),
        apply=normalize_unicode,
    ),
    OperationSpec(
        id="normalize_columns",
        name="Normalizar nombres de columnas",
        description=(
            "Normaliza los nombres indicados (o todas las columnas), colapsa "
            "espacios, opcionalmente aplica Unicode y/minúsculas, y resuelve "
            "colisiones con sufijos numéricos deterministas."
        ),
        params=(
            ParamSpec(
                "columns",
                "string_list",
                required=False,
                default=None,
                nullable=True,
                description=(
                    "Columnas a normalizar. Si es vacío/nulo, se normalizan todas."
                ),
            ),
            ParamSpec(
                "form",
                "choice",
                default="none",
                choices=("none", "NFKC", "NFC", "NFD"),
                description="Forma Unicode para los nombres; `none` no normaliza.",
            ),
            ParamSpec(
                "lowercase",
                "boolean",
                default=False,
                description="Convertir nombres a minúsculas.",
            ),
        ),
        risk="medium",
        reversible=True,
        recovery=(
            "La operación es reversible en el sentido de que el mapa de nombres es "
            "determinístico y el frame original permanece intacto; la copia puede "
            "descartarse o reconstruirse desde el original."
        ),
        apply=normalize_columns,
    ),
    OperationSpec(
        id="convert_types",
        name="Convertir tipos",
        description=(
            "Convierte una columna a numérico, fecha, booleano o texto con formato "
            "y reglas explícitas. Falla de forma toda-o-nada si algún valor no "
            "convertible existe."
        ),
        params=(
            ParamSpec(
                "column",
                "string",
                required=True,
                description="Columna a convertir.",
            ),
            ParamSpec(
                "target_type",
                "choice",
                required=True,
                choices=("numeric", "datetime", "boolean", "text"),
                description="Tipo destino.",
            ),
            ParamSpec(
                "datetime_format",
                "string",
                required=False,
                default=None,
                nullable=True,
                description=(
                    "Formato datetime explícito (opcional). Si se omite, se usa "
                    "parseo mixto y se rechazan fechas ambiguas."
                ),
            ),
            ParamSpec(
                "numeric_unit",
                "choice",
                required=False,
                default=None,
                nullable=True,
                choices=("seconds", "milliseconds", "nanoseconds"),
                description=(
                    "Unidad explícita para convertir una columna datetime a numérico. "
                    "Obligatoria para ese caso."
                ),
            ),
            ParamSpec(
                "true_values",
                "string_list",
                required=False,
                default=None,
                nullable=True,
                description=(
                    "Valores booleanos verdaderos para conversión booleana. "
                    "Por defecto: true."
                ),
            ),
            ParamSpec(
                "false_values",
                "string_list",
                required=False,
                default=None,
                nullable=True,
                description=(
                    "Valores booleanos falsos para conversión booleana. "
                    "Por defecto: false."
                ),
            ),
        ),
        risk="medium",
        reversible=False,
        recovery=(
            "No es reversible en la copia: el formato original puede perderse. "
            "El frame original permanece intacto y la copia puede descartarse."
        ),
        apply=convert_types,
    ),
)

_REGISTRY: dict[str, OperationSpec] = {spec.id: spec for spec in _OPERATION_SPECS}


def list_operations() -> tuple[OperationSpec, ...]:
    """Return the immutable operation catalog in declaration order."""

    return _OPERATION_SPECS


def get_operation(operation_id: str) -> OperationSpec:
    """Return a registered operation or raise a clear parameter error."""

    try:
        return _REGISTRY[operation_id]
    except KeyError as exc:
        raise OperationParamError(f"Operación desconocida: {operation_id!r}.") from exc


def validate_params_for(
    operation_id: str,
    raw: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Validate parameters against a registered operation."""

    return validate_params(get_operation(operation_id), raw)


def apply_operation(
    operation_id: str,
    frame: pd.DataFrame,
    raw_params: Mapping[str, Any] | None,
) -> pd.DataFrame:
    """Validate parameters and apply one operation to an independent copy."""

    spec = get_operation(operation_id)
    params = validate_params(spec, raw_params)
    return spec.apply(deep_copy_frame(frame), params)