"""Storage public API."""

from __future__ import annotations

from .history import HistoryRecord, HistoryStore

__all__ = ["HistoryStore", "HistoryRecord"]