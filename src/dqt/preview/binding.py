"""Preview/apply binding based on plan content and dataset fingerprint."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, time, timedelta

import pandas as pd

from ..operations.comparability import FrameFingerprintError, ensure_fingerprintable
from ..pipeline.plan import Plan


def _stable_value(value: object) -> object:
    if value is None or value is pd.NA or value is pd.NaT:
        return {"__type__": "missing"}
    if isinstance(value, float) and math.isnan(value):
        return {"__type__": "float_nan"}
    if isinstance(value, complex) and (math.isnan(value.real) or math.isnan(value.imag)):
        return {"__type__": "complex_nan"}
    if isinstance(value, dict):
        return {_stable_value(key): _stable_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_stable_value(item) for item in value]
    if isinstance(value, (str, bool, int, float, complex, datetime, date, time, timedelta)):
        return value
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except Exception:
            pass
    raise FrameFingerprintError("Valor no serializable para la huella del frame.")


def _json_default(value: object) -> object:
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except Exception:
            pass
    raise FrameFingerprintError("Valor no serializable para la huella del frame.")


def _canonical_frame(frame: pd.DataFrame) -> dict[str, object]:
    return {
        "shape": list(frame.shape),
        "columns": [_stable_value(column) for column in frame.columns],
        "dtypes": [str(dtype) for dtype in frame.dtypes],
        "index_name": _stable_value(frame.index.name),
        "index": [_stable_value(value) for value in frame.index],
        "rows": [
            [_stable_value(value) for value in row]
            for row in frame.to_numpy(dtype=object)
        ],
    }


def frame_fingerprint(frame: pd.DataFrame) -> str:
    """Return a stable fingerprint of the frame's schema, index and values."""

    ensure_fingerprintable(frame)
    digest = hashlib.sha256()
    digest.update(str(frame.shape).encode("utf-8"))
    digest.update("|".join(str(column) for column in frame.columns).encode("utf-8"))
    digest.update("|".join(str(dtype) for dtype in frame.dtypes).encode("utf-8"))
    digest.update(str(frame.index.name).encode("utf-8"))
    try:
        values = pd.util.hash_pandas_object(frame, index=True).to_numpy()
        digest.update(values.tobytes())
    except Exception as exc:
        try:
            canonical = _canonical_frame(frame)
        except Exception as canonical_exc:
            raise FrameFingerprintError(
                "No se puede calcular una huella determinista del frame."
            ) from canonical_exc
        raw = json.dumps(
            canonical,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=_json_default,
        )
        digest.update(raw.encode("utf-8"))
    return digest.hexdigest()


def preview_hash(plan: Plan, fingerprint: str) -> str:
    """Hash the exact plan/version and dataset a preview was built for."""

    payload = {
        "plan_id": plan.plan_id,
        "content_hash": plan.content_hash,
        "frame_fingerprint": fingerprint,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()