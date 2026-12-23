#!/usr/bin/env python
"""Command-line interface for the Data Quality Toolkit.

Examples:
    python main.py data.csv
    python main.py data.xlsx --sheet Ventas --format both --out reports
    dqt detect-history
    dqt backup-history --source ~/.local/share/dqt/history.db
    dqt migrate-history --source legacy.db --dest current.db
    dqt verify-migration --source legacy.db --dest current.db
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _apply_storage_overrides(args: argparse.Namespace) -> None:
    """Apply CLI storage overrides before config resolution.

    Precedence: CLI > environment > defaults.
    Must run before importing dqt.config to take effect.
    Only applies to analyze command which has these arguments.
    """
    data_dir = getattr(args, "data_dir", None)
    reports_dir = getattr(args, "reports_dir", None)
    if data_dir is not None:
        os.environ["DQT_DATA_DIR"] = str(data_dir)
    if reports_dir is not None:
        os.environ["DQT_REPORTS_DIR"] = str(reports_dir)


def _build_analyze_parser(subparsers: argparse._SubParsersAction) -> None:
    """Build the 'analyze' subcommand parser."""
    parser = subparsers.add_parser(
        "analyze",
        help="Analizar un archivo CSV/XLSX",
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
        help="Directorio de salida para reportes (default: reports/ de la modalidad)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="Directorio de datos/historial (default: según modalidad de ejecución)",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        help="Directorio de reportes (default: según modalidad de ejecución)",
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
    parser.set_defaults(command="analyze")


def _build_detect_history_parser(subparsers: argparse._SubParsersAction) -> None:
    """Build the 'detect-history' subcommand parser."""
    parser = subparsers.add_parser(
        "detect-history",
        help="Detectar historiales legados de DQT",
        description="Identifica bases de datos de historial DQT en ubicaciones históricas conocidas.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="Directorio de datos actual (default: según modalidad de ejecución)",
    )
    parser.set_defaults(command="detect-history")


def _build_backup_history_parser(subparsers: argparse._SubParsersAction) -> None:
    """Build the 'backup-history' subcommand parser."""
    parser = subparsers.add_parser(
        "backup-history",
        help="Crear backup verificado de un historial",
        description="Crea una copia consistente y verificada de una base de historial DQT.",
    )
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Ruta al archivo de historial a respaldar",
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        help="Directorio donde guardar el backup (default: mismo directorio que el origen)",
    )
    parser.set_defaults(command="backup-history")


def _build_migrate_history_parser(subparsers: argparse._SubParsersAction) -> None:
    """Build the 'migrate-history' subcommand parser."""
    parser = subparsers.add_parser(
        "migrate-history",
        help="Migrar un historial de ubicación antigua a la actual",
        description="Traslada un historial DQT preservando todos los datos de forma transaccional.",
    )
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Ruta al historial de origen",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        required=True,
        help="Ruta al historial de destino",
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        help="Directorio donde guardar el backup obligatorio (default: mismo directorio que el origen)",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Confirmar automáticamente (no interactivo)",
    )
    parser.set_defaults(command="migrate-history")


def _build_verify_migration_parser(subparsers: argparse._SubParsersAction) -> None:
    """Build the 'verify-migration' subcommand parser."""
    parser = subparsers.add_parser(
        "verify-migration",
        help="Verificar una migración de historial",
        description="Comprueba la integridad y equivalencia entre origen y destino.",
    )
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Ruta al historial de origen",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        required=True,
        help="Ruta al historial de destino",
    )
    parser.set_defaults(command="verify-migration")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dqt",
        description="Data Quality Toolkit - Perfilado y control de calidad local.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    _build_analyze_parser(subparsers)
    _build_detect_history_parser(subparsers)
    _build_backup_history_parser(subparsers)
    _build_migrate_history_parser(subparsers)
    _build_verify_migration_parser(subparsers)

    return parser


def _cmd_analyze(args: argparse.Namespace) -> int:
    from dqt.application.analyze import analyze_source
    from dqt.config import REPORTS_DIR, AnalysisConfig
    from dqt.errors import DataQualityError
    from dqt.reporting.excel_exporter import export_excel
    from dqt.reporting.html_exporter import export_html
    from dqt.storage.history import HistoryError, HistoryStore

    if not args.input.exists():
        print(f"Error: no existe el archivo: {args.input}", file=sys.stderr)
        return 2

    output_dir = args.out if args.out is not None else REPORTS_DIR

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
            outputs.append(export_html(result, output_dir, args.input.name))
        if args.format in {"excel", "both"}:
            outputs.append(export_excel(result, output_dir, args.input.name))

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


def _cmd_detect_history(args: argparse.Namespace) -> int:
    from dqt.config import DATA_DIR
    from dqt.storage.migration import detect_legacy_histories, is_migratable

    data_dir = args.data_dir if args.data_dir is not None else DATA_DIR
    result = detect_legacy_histories(data_dir)

    print(f"Historial actual: {result.current_history_path}")
    print()

    if not result.candidates:
        print("No se encontraron candidatos de historiales legados.")
        return 0

    print(f"Candidatos encontrados ({len(result.candidates)}):")
    print()

    for i, candidate in enumerate(result.candidates, 1):
        status = "VÁLIDO" if candidate.valid else "INVÁLIDO"
        migratable = "Sí" if is_migratable(candidate) else "No"

        print(f"{i}. {candidate.path}")
        print(f"   Tipo: {candidate.source_type}")
        print(f"   Estado: {status}")
        if candidate.reason:
            print(f"   Motivo: {candidate.reason}")
        print(f"   Análisis: {candidate.record_count}")
        print(f"   Hallazgos: {candidate.findings_count}")
        print(f"   Configuraciones: {candidate.settings_count}")
        if candidate.last_analyzed_at:
            print(f"   Última actividad: {candidate.last_analyzed_at}")
        print(f"   Tamaño: {candidate.size_bytes:,} bytes")
        print(f"   Migrable: {migratable}")
        print()

    return 0


def _cmd_backup_history(args: argparse.Namespace) -> int:
    from dqt.storage.migration import BackupError, backup_history

    try:
        backup_path = backup_history(args.source, backup_dir=args.backup_dir)
        print(f"Backup creado: {backup_path}")
        print(f"Tamaño: {backup_path.stat().st_size:,} bytes")
        return 0
    except BackupError as exc:
        print(f"Error en backup: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Error inesperado: {exc}", file=sys.stderr)
        return 1


def _cmd_migrate_history(args: argparse.Namespace) -> int:
    from dqt.storage.migration import MigrationError, MigrationResult, migrate_history

    print("=== Resumen de migración ===")
    print(f"Origen:      {args.source}")
    print(f"Destino:     {args.dest}")
    if args.backup_dir:
        print(f"Directorio backup: {args.backup_dir}")
    print()

    if not args.yes:
        try:
            confirm = input("¿Confirmar migración? [s/N]: ").strip().lower()
            if confirm not in ("s", "si", "sí", "y", "yes"):
                print("Migración cancelada.")
                return 0
        except (EOFError, KeyboardInterrupt):
            print("\nMigración cancelada.")
            return 1

    try:
        result: MigrationResult = migrate_history(
            args.source, args.dest, backup_dir=args.backup_dir
        )
    except MigrationError as exc:
        print(f"Error en migración: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Error inesperado: {exc}", file=sys.stderr)
        return 1

    if result.success:
        print("Migración completada exitosamente.")
        print(f"Registros migrados:  {result.records_migrated}")
        print(f"Hallazgos migrados:  {result.findings_migrated}")
        print(f"Config. migradas:    {result.settings_migrated}")
        if result.backup_path:
            print(f"Backup guardado en:  {result.backup_path}")
        return 0
    else:
        print(f"Migración fallida: {result.error}", file=sys.stderr)
        return 2


def _cmd_verify_migration(args: argparse.Namespace) -> int:
    from dqt.storage.migration import VerificationResult, verify_migration

    try:
        result: VerificationResult = verify_migration(args.source, args.dest)
    except Exception as exc:
        print(f"Error inesperado: {exc}", file=sys.stderr)
        return 1

    print("=== Verificación de migración ===")
    print(f"Origen:  {result.source_path}")
    print(f"Destino: {result.dest_path}")
    print()

    if result.success:
        print("✓ Verificación EXITOSA: origen y destino son equivalentes")
    else:
        print("✗ Verificación FALLIDA: origen y destino difieren")
        if result.error:
            print(f"  Detalle: {result.error}")
    print()

    print(f"Integridad origen:  {result.source_integrity}")
    print(f"Integridad destino: {result.dest_integrity}")
    print(f"Esquema compatible: {'Sí' if result.schema_compatible else 'No'}")
    print(f"Contenido equivalente: {'Sí' if result.content_equivalent else 'No'}")
    print(f"IDs preservados:     {'Sí' if result.ids_preserved else 'No'}")
    print(f"  Analyses:    {'Sí' if result.analyses_match else 'No'}")
    print(f"  Findings:    {'Sí' if result.findings_match else 'No'}")
    print(f"  Settings:    {'Sí' if result.settings_match else 'No'}")

    return 0 if result.success else 2


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()

    # Backward compatibility: if first arg looks like a file path (exists or has .csv/.xlsx extension), prepend 'analyze'
    # Also handle argv=None (when called from __main__) by reading from sys.argv
    effective_argv = list(argv) if argv is not None else sys.argv[1:]

    if effective_argv:
        first = effective_argv[0]
        subcommands = {"analyze", "detect-history", "backup-history", "migrate-history", "verify-migration", "help", "-h", "--help"}
        if not first.startswith("-") and first not in subcommands:
            # Check if it's a file path (existing file or has data file extension)
            is_file = False
            try:
                from pathlib import Path
                p = Path(first)
                if p.exists() or p.suffix.lower() in {".csv", ".xlsx", ".xls", ".db"}:
                    is_file = True
            except Exception:
                pass
            if is_file:
                effective_argv = ["analyze"] + effective_argv

    args = None
    try:
        args = parser.parse_args(effective_argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2

    # Apply CLI overrides before importing config-dependent modules
    _apply_storage_overrides(args)

    command_handlers = {
        "analyze": _cmd_analyze,
        "detect-history": _cmd_detect_history,
        "backup-history": _cmd_backup_history,
        "migrate-history": _cmd_migrate_history,
        "verify-migration": _cmd_verify_migration,
    }

    handler = command_handlers.get(args.command)
    if handler is None:
        parser.print_help()
        return 2

    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())