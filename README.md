# Data Quality Toolkit

**Data Quality Toolkit (DQT)** is a local, open-source Python tool for profiling CSV and Excel files, running explicit data-quality checks, and generating downloadable HTML/Excel reports. It is designed as a practical toolkit for business analysts, not as a broad data-platform framework.

The project is 100% local: no file contents leave the machine, no external services are called, and no telemetry is collected. All examples and tests use synthetic data.

- **Engine:** Python + Pandas, independent of the interface.
- **Interfaces:** Streamlit dashboard and a command-line interface.
- **Outputs:** standalone HTML report and multi-sheet Excel report.
- **History:** optional local SQLite metadata only (no rows, values or samples).
- **Tests:** pytest unit and integration suites.

---

## 1. Name and description

Data Quality Toolkit helps answer a simple question: *what should I review in this file before using it?* It profiles columns, detects missing values, exact duplicates, possible duplicate keys, invalid/mixed types, date-format problems, inconsistent formatting and constant columns. Each finding is structured with a code, severity, explanation and a recommendation, without modifying the source file.

The score is a transparent heuristic for triage. It is not a certification and does not replace business validation.

## 2. Problem it solves

Business files often arrive with inconsistent nulls, duplicated records, mixed types, text with stray spaces, ambiguous dates and columns that never vary. Manual review is slow and easy to standardize poorly. DQT provides a repeatable local check that produces a readable summary, a column profile and a prioritized issue list, while keeping the original file untouched.

Typical uses:

- Pre-analytical review of CSV/XLSX exports.
- Teaching and demonstration of data-quality concepts.
- A portfolio/demonstration project for Python, Pandas and automation.
- A starting point for internal quality checks in a controlled environment.

## 3. Features

- CSV reading with delimiter and encoding detection (UTF-8, UTF-8 BOM, Windows-1252, Latin-1 fallback).
- XLSX reading with sheet selection; header normalization for blank/unnamed columns.
- Configurable maximum file size and row count.
- Column profiling: inferred type, rows, missing count/percent, unique count, cardinality, min/max, numeric mean/median, and text length extremes.
- Rules:
  - missing values (nulls, empty strings, whitespace-only strings);
  - exact duplicate rows (counting only extra rows);
  - possible duplicate keys (single columns and pairs, clearly marked as hypotheses);
  - invalid/mixed data types and ambiguous/inconsistent date formats;
  - format inconsistencies (leading/trailing spaces, case variants, mixed numeric formats);
  - constant columns.
- Structured findings with code, rule, category, column, severity, affected count, description, explanation, recommendation and optional row references.
- Heuristic 0–100 score using `Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)`, with normalized, non-overlapping category masks.
- Streamlit dashboard with metrics, column table, severity/category filters, issue detail, score explanation and HTML/Excel downloads.
- CLI for repeatable local runs.
- HTML report with summary, score, profile table and filterable issue cards.
- Excel report with `Resumen`, `Perfilado` and `Incidencias` sheets.
- Text formula-injection protection in Excel exports.
- Local SQLite history with metadata only; records can be listed and deleted. History failures do not stop analysis.
- Synthetic sample datasets and a full pytest suite.

DQT intentionally does **not** impute, correct, deduplicate in place or modify input files. It reports and recommends.

## 4. Screenshots

No screenshots are included in this repository. The interface is local and may change with Streamlit versions; running `streamlit run app.py` is the reliable way to see the current dashboard. This avoids inventing visual claims or stale images.

## 5. Architecture

```
data-quality-toolkit/
├── app.py                         # Streamlit dashboard
├── main.py                        # CLI
├── pyproject.toml
├── requirements.txt
├── .gitignore
├── LICENSE
├── README.md
├── src/dqt/
│   ├── config.py                  # paths, limits, score weights
│   ├── errors.py                    # user-facing exceptions
│   ├── models.py                    # dataclasses (profiles, findings, results)
│   ├── quality.py                   # score calculation
│   ├── application/analyze.py       # read -> profile -> rules -> result
│   ├── ingestion/
│   │   ├── csv_reader.py
│   │   ├── excel_reader.py
│   │   ├── names.py                 # column normalization
│   │   └── __init__.py              # read_table dispatcher
│   ├── profiling/
│   │   ├── statistics.py            # missing mask, type inference, profiles
│   │   ├── profiler.py              # public profiling facade
│   │   └── __init__.py
│   ├── rules/
│   │   ├── base.py                  # Rule/RuleFinding contract
│   │   ├── missing_values.py
│   │   ├── duplicates.py
│   │   ├── data_types.py
│   │   ├── consistency.py
│   │   ├── constant_columns.py
│   │   ├── engine.py                # mask union and finding order
│   │   └── __init__.py
│   ├── reporting/
│   │   ├── report_builder.py        # dataframes/counts for exporters/UI
│   │   ├── html_exporter.py         # standalone HTML
│   │   ├── excel_exporter.py        # XLSX with formula protection
│   │   └── __init__.py
│   └── storage/
│       ├── history.py               # SQLite metadata
│       └── __init__.py
├── tests/
├── sample_data/
├── docs/
├── reports/.gitkeep
└── .streamlit/config.toml
```

Justified additions beyond the initial structure: `models.py` (shared result types), `quality.py` (score separated from rules), `rules/engine.py` (mask union and stable ordering), `rules/constant_columns.py` (rule E), `ingestion/names.py` (consistent column normalization) and the package `__init__` exports. These keep the engine testable and the interface independent.

Data flow:

1. **Ingest** a CSV/XLSX bytes object or path; validate size and format.
2. **Normalize** column names and keep the original file untouched.
3. **Profile** each column with type-appropriate statistics.
4. **Run rules**; each rule returns findings plus exact cell/row masks.
5. **Union masks by category** so a cell/row is not counted twice within its category.
6. **Compute** N, D, T and C, then the 0–100 score.
7. **Report** through HTML/Excel or the Streamlit UI; optionally store metadata in SQLite.

The engine never receives a writable handle to the original file. CSV/Excel data is read into memory; exports are written separately.

Detailed design and rule documentation: [`docs/architecture.md`](docs/architecture.md), [`docs/quality_rules.md`](docs/quality_rules.md), [`docs/limitations.md`](docs/limitations.md), and [`docs/audit_stage0.md`](docs/audit_stage0.md).

## 6. Technologies

- Python 3.11+ (developed/tested with 3.14.3 in the project venv).
- pandas 3.x (tested with 3.1.2).
- openpyxl 3.x (tested with 3.1.5) for XLSX.
- Streamlit 1.x (tested with 1.68.0) for the local dashboard.
- pytest 8+/9 (tested with 9.2.0).
- SQLite (standard library) for optional metadata history.
- HTML/CSS/vanilla JavaScript for the standalone report (no external CDN).

No paid services, API keys, wallets or cloud dependencies are used.

## 7. Requirements

- Python 3.11–3.14 (the project declares `>=3.11,<3.15`).
- Free dependencies listed in `requirements.txt` / `pyproject.toml`.
- Approximately 50 MB default input limit per file, configurable with `DQT_MAX_FILE_MB` or `--max-mb`.
- Optional local SQLite history (standard library; no server).

## 8. Installation

Using [uv](https://docs.astral.sh/uv/) (recommended in this environment):

```bat
cd C:\Users\Zhafx\DataQualityToolkit
uv venv
uv pip install -e ".[dev]"
```

Using standard Python/pip:

```bat
cd C:\Users\Zhafx\DataQualityToolkit
python -m venv .venv
.venv\Scripts\activate
python -m pip install -U pip
pip install -e ".[dev]"
```

The editable install exposes the `dqt` package from `src/`. If you prefer not to install, run from the project root with `PYTHONPATH=src` (or add `src` to `sys.path`).

## 9. Execution

Dashboard:

```bat
streamlit run app.py
```

Open the local URL shown by Streamlit, upload a `.csv` or `.xlsx`, choose a sheet for Excel, and press **Ejecutar análisis**. Use the filters and download buttons to export reports.

CLI:

```bat
python main.py sample_data\dirty_dataset.csv --format both --out reports
```

Options:

- `--sheet` for a specific XLSX sheet.
- `--format html|excel|both`.
- `--out` output directory (default `reports/`).
- `--max-mb` override the size limit.
- `--no-history` skip SQLite metadata.

The CLI prints the score and issue count and writes new timestamped reports; it never writes to the input file.

## 10. Example analysis

The repository includes synthetic samples:

- `sample_data/clean_dataset.csv` — expected to score 100 with no findings.
- `sample_data/dirty_dataset.csv` — intentional missing values, duplicates, mixed types, ambiguous dates, spacing/case issues and a constant column.
- `sample_data/mixed_dataset.xlsx` — sheets `Ventas` (clean), `Clientes` (dirty) and `Notas` (constant/notes).

Run the dirty sample and inspect the generated `reports/dqt_report_dirty_*.html` or `.xlsx`. The sample results are deterministic for the current code and test suite; scores are heuristic and documented as such.

## 11. Tests

```bat
python -m pytest -q
```

The suite covers CSV encodings/delimiters/empty files/size limits, XLSX sheets/unnamed columns/empty sheets/invalid files, profiling, missing values, exact/partial duplicates, data types/ambiguous dates, formatting/constant columns, score math and non-double-counting, HTML/Excel exports, formula protection, source immutability, large input within limits, history metadata-only behavior, and the synthetic samples. The dashboard is also smoke-tested with Streamlit's `AppTest`.

At the time of writing, the suite passes locally (62 tests). Test expectations are defined from intended behavior, not by replaying implementation details.

## 12. Privacy and security

- **Local processing:** CSV/XLSX bytes are read and processed in memory; no network calls are made by the application.
- **No telemetry:** Streamlit usage statistics are disabled in `.streamlit/config.toml`; the project collects no analytics.
- **No external services:** no APIs, credentials, wallets or cloud uploads.
- **Input protection:** files are opened read-only; DQT never overwrites or edits them.
- **Reports do not show cell values by default:** they include metadata, profiles and issue text/row references. The original values stay in the source file.
- **History:** SQLite stores timestamp, file name, source type, sheet, dimensions, score and issue counts only. No data, values or samples are stored. History errors are non-fatal.
- **Excel safety:** text values starting with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with an apostrophe to reduce formula-injection risk. HTML is escaped.
- **Limits:** configurable file size and row caps; invalid files produce controlled errors without stack traces in the UI/CLI.
- **Synthetic data:** all bundled examples and tests are synthetic.

This is a privacy-conscious design, not a guarantee against every misuse. Review the code and your organization's policies before processing sensitive files.

## 13. Limitations

- The score is a heuristic triage signal, not a universal certification or a measure of business fitness.
- Type inference uses pattern rules; identifiers with leading zeros are treated as text, and unusual formats may need review.
- Ambiguous dates (for example `01/02/2024`) cannot be resolved without business context.
- Possible duplicate keys are hypotheses, not confirmed keys; they are not included in the score.
- DQT does not impute, correct or remove data automatically.
- XLSX only (`.xlsx`), not legacy `.xls`, Excel macros or password-protected workbooks.
- Large files are capped (default 50 MB / 1,000,000 rows); streaming/very large-file handling is out of scope for this version.
- Reports intentionally omit cell values; detailed investigation requires the source file.
- History stores metadata only, so it cannot reconstruct what was in a file.
- Excel formula protection prefixes risky text; it is defense-in-depth, not a substitute for validating untrusted workbooks.

See `docs/limitations.md` for the full list.

## 14. Roadmap

Possible, explicitly optional next steps:

- Expected-type configuration per column (rather than inference-only).
- Saved rule sets and scheduled local runs (still offline).
- More export formats (only with a justified need).
- Improved visual profiling and exportable filter presets.
- Packaging/console entry point and release notes.

No cloud service, paid dependency or external data sharing is planned.

## 15. License

MIT License. See `LICENSE`.

---

## Guía en español

**Qué es:** Data Quality Toolkit es una herramienta local para analizar CSV/XLSX, detectar problemas de calidad y generar reportes HTML/Excel. Funciona sin conexión, sin servicios externos y sin modificar el archivo original.

**Instalación (uv):**

```bat
cd C:\Users\Zhafx\DataQualityToolkit
uv venv
uv pip install -e ".[dev]"
```

Con pip:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

**Ejecutar el dashboard:**

```bat
streamlit run app.py
```

Carga un archivo CSV o XLSX, selecciona la hoja (si aplica) y pulsa **Ejecutar análisis**. Verás la puntuación, el perfil por columna y las incidencias; puedes filtrar por severidad/categoría y descargar el reporte.

**Ejecutar por línea de comandos:**

```bat
python main.py sample_data\dirty_dataset.csv --format both --out reports
```

**Tests:**

```bat
python -m pytest -q
```

**Privacidad:** todo el procesamiento es local. No hay telemetría ni llamadas de red. El historial SQLite guarda solo metadatos (fecha, nombre, filas, columnas, puntuación y cantidad de incidencias), nunca datos ni muestras. Los reportes no muestran valores reales de celdas por defecto. Los archivos de entrada no se modifican.

**Puntuación:** es heurística (`Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)`) y sirve para triage, no como certificación. Revisa las incidencias y el contexto de negocio.

**Prohibido en este proyecto:** publicar en GitHub, hacer push/releases, contactar clientes o enviar datos a servicios externos. Esas acciones requieren autorización explícita del propietario.