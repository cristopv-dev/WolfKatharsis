"""Tests for CSV ingestion."""

from __future__ import annotations

from pathlib import Path

import pytest

from dqt.errors import EmptyDatasetError, FileTooLargeError, UnsupportedFormatError
from dqt.ingestion import read_table


def _write(path: Path, text: str, encoding: str = "utf-8") -> Path:
    path.write_text(text, encoding=encoding)
    return path


def test_read_csv_comma_and_missing_values(tmp_path: Path) -> None:
    path = _write(tmp_path / "clean.csv", "id,name,value\n1,Ana,10\n2,Luis,\n3,Santi,30\n")

    dataset = read_table(path, file_name="clean.csv")

    assert dataset.source_type == "csv"
    assert dataset.encoding == "utf-8-sig"
    assert dataset.delimiter == ","
    assert dataset.frame.shape == (3, 3)
    assert dataset.frame.loc[1, "value"] != dataset.frame.loc[1, "value"]  # NaN
    assert dataset.frame.loc[0, "id"] == "1"


def test_read_csv_semicolon_and_latin1(tmp_path: Path) -> None:
    path = tmp_path / "latin.csv"
    path.write_bytes("id;name\n1;José\n2;Ana\n".encode("latin-1"))

    dataset = read_table(path, file_name="latin.csv")

    assert dataset.delimiter == ";"
    assert dataset.frame.loc[0, "name"] == "José"


def test_read_csv_tab_separator(tmp_path: Path) -> None:
    path = _write(tmp_path / "tab.csv", "id\tname\n1\tAna\n2\tLuis\n")

    dataset = read_table(path, file_name="tab.csv")

    assert dataset.delimiter == "\t"
    assert dataset.frame.shape == (2, 2)
    assert dataset.frame.loc[1, "name"] == "Luis"


def test_read_csv_uses_clevercsv_for_broken_quotes(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "complex.csv",
        'record;label;detail\n'
        '1;"Ana; María";"dijo "hola" ayer"\n'
        '2;Luis;"texto normal"\n',
    )

    dataset = read_table(path, file_name="complex.csv")

    assert dataset.delimiter == ";"
    assert dataset.frame.iloc[0].tolist() == [
        "1", "Ana; María", 'dijo "hola" ayer',
    ]
    assert dataset.frame.iloc[1].tolist() == ["2", "Luis", "texto normal"]


def test_read_csv_falls_back_to_pandas_when_clevercsv_fails(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import clevercsv

    def fail_sniff(self, sample, delimiters=None, verbose=False):
        raise ValueError("simulated CleverCSV detection failure")

    monkeypatch.setattr(clevercsv.Sniffer, "sniff", fail_sniff)
    path = _write(tmp_path / "fallback.csv", "record,label\n1,Ana\n2,Luis\n")

    dataset = read_table(path, file_name="fallback.csv")

    assert dataset.delimiter == ","
    assert dataset.frame.shape == (2, 2)
    assert dataset.frame.iloc[0].tolist() == ["1", "Ana"]


def test_read_csv_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")

    with pytest.raises(EmptyDatasetError):
        read_table(path, file_name="empty.csv")


def test_read_csv_header_only(tmp_path: Path) -> None:
    path = _write(tmp_path / "header.csv", "a,b\n")

    with pytest.raises(EmptyDatasetError):
        read_table(path, file_name="header.csv")


def test_read_csv_size_limit(tmp_path: Path) -> None:
    path = _write(tmp_path / "big.csv", "a,b\n" + "1,2\n" * 20)

    with pytest.raises(FileTooLargeError):
        read_table(path, file_name="big.csv", max_file_bytes=50)


def test_read_csv_unnamed_columns(tmp_path: Path) -> None:
    path = _write(tmp_path / "unnamed.csv", ",name,\n1,Ana,2\n")

    dataset = read_table(path, file_name="unnamed.csv")

    assert list(dataset.frame.columns) == ["Column_1", "name", "Column_3"]


def test_read_csv_unicode_values(tmp_path: Path) -> None:
    path = _write(tmp_path / "unicode.csv", "name\nJosé 🚀\nSantiago\n")

    dataset = read_table(path, file_name="unicode.csv")

    assert dataset.frame.loc[0, "name"] == "José 🚀"


def test_read_table_unsupported_extension(tmp_path: Path) -> None:
    path = _write(tmp_path / "data.json", '{"a": 1}')

    with pytest.raises(UnsupportedFormatError):
        read_table(path, file_name="data.json")