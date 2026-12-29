"""Automated parity test for frontend/src/i18n.tsx (es <-> en)."""

from __future__ import annotations

import re
from pathlib import Path


def _extract_dict_entries(block: str) -> dict[str, str]:
    entries: dict[str, str] = {}
    for match in re.finditer(r"^\s+([a-z0-9_]+):\s*'((?:\\'|[^'])*)'", block, re.M):
        entries[match.group(1)] = match.group(2)
    return entries


def test_i18n_es_and_en_have_strict_key_parity_and_non_empty_values() -> None:
    i18n_path = Path(__file__).resolve().parents[1] / "frontend" / "src" / "i18n.tsx"
    text = i18n_path.read_text(encoding="utf-8")

    messages_match = re.search(r"const MESSAGES = \{(.*)\n\} as const", text, re.S)
    assert messages_match, "Could not locate MESSAGES object in i18n.tsx"
    messages_body = messages_match.group(1)

    es_match = re.search(r"\n  es:\s*\{(.*?)\n  \},", messages_body, re.S)
    en_match = re.search(r"\n  en:\s*\{(.*?)\n  \},", messages_body, re.S)
    assert es_match and en_match, "Could not locate es/en blocks in MESSAGES"

    es_entries = _extract_dict_entries(es_match.group(1))
    en_entries = _extract_dict_entries(en_match.group(1))

    assert len(es_entries) > 50, "Unexpectedly few ES entries parsed"
    assert set(es_entries.keys()) == set(en_entries.keys()), (
        f"Key mismatch: only_es={sorted(set(es_entries) - set(en_entries))}, "
        f"only_en={sorted(set(en_entries) - set(es_entries))}"
    )

    empty_es = [k for k, v in es_entries.items() if not v.strip()]
    empty_en = [k for k, v in en_entries.items() if not v.strip()]
    assert not empty_es, f"Empty ES values: {empty_es}"
    assert not empty_en, f"Empty EN values: {empty_en}"
