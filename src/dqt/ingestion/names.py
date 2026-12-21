"""Column-name normalization for ingested tables."""

from __future__ import annotations

import pandas as pd


def normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Make column labels unique, non-empty and easy to reference.

    Blank Excel headers and pandas' ``Unnamed: N`` placeholders become
    ``Column_<position>``. Duplicate names receive a numeric suffix.
    """

    seen: dict[str, int] = {}
    names: list[str] = []

    for position, original in enumerate(frame.columns, start=1):
        name = str(original).strip()
        if not name or name.lower().startswith("unnamed:"):
            name = f"Column_{position}"

        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1

        names.append(name)

    normalized = frame.copy()
    normalized.columns = names
    return normalized