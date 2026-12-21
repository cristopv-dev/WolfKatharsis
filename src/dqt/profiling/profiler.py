"""Public profiling facade.

The implementation lives in :mod:`dqt.profiling.statistics`; this module keeps
the public import path stable and makes the profiling layer easy to replace.
"""

from __future__ import annotations

from .statistics import infer_type, missing_mask, profile_column, profile_dataframe

__all__ = [
    "infer_type",
    "missing_mask",
    "profile_column",
    "profile_dataframe",
]