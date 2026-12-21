#!/usr/bin/env python
"""Command-line interface for the Data Quality Toolkit.

Examples:
    python main.py data.csv
    python main.py data.xlsx --sheet Ventas --format both --out reports
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dqt.application.analyze import analyze_source
from dqt.config import REPORTS_DIR, AnalysisConfig
from dqt.errors import DataQualityError
from dqt.reporting.excel_exporter import export_excel
from dqt.reporting.html_exporter import export_html
from dqt.storage.history import HistoryError, HistoryStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dqt",
        description="Perfilado y control de calidad local de archivos CSV/XLSX.",
    )
    parser.add_argument("input", type=Path, help="Archivo CSV o XLSX a analizar")
    parser.add_argument("--sheet", help="Hoja Excel a analizar (opcional)")
    parser.add_argument(
        "--format",
        choices=("html", "excel", "both"),
        default="html",
        help="Tipo de reporte a generar (por defecto: html)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=REPORTS_DIR,
        help="Directorio de salida (por defecto: reports/)",
    )
    parser.add_argument(
        "--max-mb",
        type=float,
        help="Sobrescribe el límite de tamaño en MB",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="No guarda metadatos en el historial local",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not args.input.exists():
        print(f"Error: no existe el archivo: {args.input}", file=sys.stderr)
        return 2

    config = None
    if args.max_mb is not None:
        config = AnalysisConfig(max_file_bytes=int(args.max_mb * 1024 * 1024))

    try:
        result = analyze_source(
            args.input,
            sheet_name=args.sheet,
            config=config,
        )

        outputs = []
        if args.format in {"html", "both"}:
            outputs.append(export_html(result, args.out, args.input.name))
        if args.format in {"excel", "both"}:
            outputs.append(export_excel(result, args.out, args.input.name))

        if not args.no_history:
            try:
                HistoryStore().record(result)
            except HistoryError as exc:
                print(f"Advertencia: {exc}", file=sys.stderr)

        print(f"Archivo: {result.file_name}")
        print(f"Filas: {result.rows:,} | Columnas: {result.columns:,}")
        print(f"Puntuación: {result.components.score:.2f}/100")
        print(f"Incidencias: {len(result.findings)}")
        for output in outputs:
            print(f"Reporte: {output}")
        return 0
    except DataQualityError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Error inesperado: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())