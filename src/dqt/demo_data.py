"""Synthetic demo datasets for the Data Quality Toolkit.

The demo data is generated locally and contains no real personal or business
data. It is intended to let a first-time user explore the profiling, rules and
reports without uploading a file.
"""

from __future__ import annotations

import io
from typing import Literal

import pandas as pd

DemoKind = Literal["dirty", "clean"]

DEMO_LABELS = {
    "dirty": "Sucio (muestra incidencias)",
    "clean": "Limpio (referencia)",
}

_DIRTY_COLUMNS = [
    "id",
    "customer",
    "email",
    "city",
    "amount",
    "order_date",
    "country",
    "code",
    "promo_date",
]

_CLEAN_COLUMNS = [
    "id",
    "customer",
    "email",
    "city",
    "amount",
    "order_date",
    "country",
    "code",
]

_DIRTY_ROWS = [
    [1, "Ana Pérez", "ana@example.com", " Madrid ", 120.50, "2024-01-05", "ES", "001", "01/02/2024"],
    [2, "Luis Gómez", "luis@example.com", "Barcelona", 80.00, "2024-01-06", "ES", "002", "03/04/2024"],
    [3, "Santi Ruiz", "santi@example.com", "madrid", None, "2024-01-07", "ES", "003", None],
    [4, "Iara Torres", "iara@example.com", "Valencia", 60.00, "2024-01-08", "ES", "004", None],
    [1, "Ana Pérez", "ana@example.com", " Madrid ", 120.50, "2024-01-05", "ES", "001", "01/02/2024"],
    [2, "Luis Gómez", "luis@example.com", "Barcelona", 80.00, "2024-01-06", "ES", "002", "03/04/2024"],
    [7, "Marta López", "marta@example.com", "Sevilla", "abc", "2024-01-09", "ES", "007", None],
    [8, "Nico Fernández", "nico@example.com", " Santiago ", 45.00, "2024-01-10", "ES", "008", "02/03/2024"],
    [9, "Eva Martín", "eva@example.com", "MADRID", 90.00, "2024-01-11", "ES", "009", None],
    [10, "Pablo Ortiz", "pablo@example.com", "Bilbao", None, "2024-01-12", "ES", "010", None],
    [11, "Ana Ruiz", "ana.ruiz@example.com", "Madrid", 70.00, "2024-01-13", "ES", "011", None],
    [12, "Leo Díaz", "leo@example.com", "Valencia", 55.00, "2024-01-14", "ES", "012", None],
]

_CLEAN_ROWS = [
    [1, "Ana Pérez", "ana.perez@example.com", "Madrid", 120.50, "2024-01-05", "ES", "001"],
    [2, "Luis Gómez", "luis.gomez@example.com", "Barcelona", 80.00, "2024-01-06", "ES", "002"],
    [3, "Santi Ruiz", "santi.ruiz@example.com", "Lima", 45.25, "2024-01-07", "PE", "003"],
    [4, "Iara Torres", "iara.torres@example.com", "Santiago", 300.00, "2024-01-08", "CL", "004"],
    [5, "Marta López", "marta.lopez@example.com", "Madrid", 99.99, "2024-01-09", "ES", "005"],
    [6, "Nico Fernández", "nico.fernandez@example.com", "Bogotá", 150.00, "2024-01-10", "CO", "006"],
    [7, "Eva Martín", "eva.martin@example.com", "Lima", 75.00, "2024-01-11", "PE", "007"],
    [8, "Pablo Ortiz", "pablo.ortiz@example.com", "Santiago", 210.00, "2024-01-12", "CL", "008"],
    [9, "Ana Ruiz", "ana.ruiz@example.com", "Madrid", 65.00, "2024-01-13", "ES", "009"],
    [10, "Leo Díaz", "leo.diaz@example.com", "Bogotá", 88.80, "2024-01-14", "CO", "010"],
    [11, "Santi Ruiz", "santi.ruiz2@example.com", "Lima", 12.50, "2024-01-15", "PE", "011"],
    [12, "Iara Torres", "iara.torres2@example.com", "Madrid", 310.00, "2024-01-16", "ES", "012"],
]


def build_demo_dataset(kind: DemoKind) -> pd.DataFrame:
    """Return a synthetic clean or dirty demo dataset."""

    if kind == "dirty":
        frame = pd.DataFrame(_DIRTY_ROWS, columns=_DIRTY_COLUMNS)
    elif kind == "clean":
        frame = pd.DataFrame(_CLEAN_ROWS, columns=_CLEAN_COLUMNS)
    else:
        raise ValueError(f"Tipo de demo desconocido: {kind}")

    # Prefijo para que los códigos se conserven como texto incluso en Excel.
    frame["code"] = "C-" + frame["code"].astype(str)
    return frame


def demo_csv_bytes(frame: pd.DataFrame) -> bytes:
    """Serialize a demo frame to UTF-8 CSV bytes."""

    return frame.to_csv(index=False).encode("utf-8")


def demo_excel_bytes(frame: pd.DataFrame) -> bytes:
    """Serialize a demo frame to an XLSX bytes object with one sheet."""

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Datos", index=False)
    return buffer.getvalue()


def demo_filename(kind: str, suffix: str) -> str:
    """Return a stable, synthetic filename for a demo dataset."""

    label = "sucios" if kind == "dirty" else "limpios"
    return f"datos_{label}_sintetico_demo.{suffix}"