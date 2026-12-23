"""Storage public API."""

from __future__ import annotations

from .history import HistoryRecord, HistoryStore
from .migration import (
    BackupError,
    DetectionResult,
    LegacyCandidate,
    MigrationError,
    MigrationResult,
    VerificationError,
    VerificationResult,
    backup_history,
    detect_legacy_histories,
    is_migratable,
    migrate_history,
    verify_migration,
)

__all__ = [
    "HistoryStore",
    "HistoryRecord",
    "LegacyCandidate",
    "DetectionResult",
    "MigrationResult",
    "VerificationResult",
    "BackupError",
    "VerificationError",
    "MigrationError",
    "backup_history",
    "detect_legacy_histories",
    "is_migratable",
    "migrate_history",
    "verify_migration",
]