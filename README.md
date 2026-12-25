# Data Quality Toolkit

**Data Quality Toolkit (DQT)** is a local, open-source Python tool for profiling CSV and Excel files, running explicit data-quality checks, and generating downloadable HTML/Excel reports. It is designed as a practical toolkit for business analysts, not as a broad data-platform framework.

The project is designed to run locally: no file contents are sent out, no external services are called, and no telemetry is collected. All examples and tests use synthetic data.

- **Engine:** Python + Pandas, independent of the interface.
- **Interfaces:** Streamlit dashboard, CLI, and a single-file executable (`DQT.exe`) for Windows.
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
- Column profiling: inferred type, rows, missing count/percent, unique count, cardinality, min/max, numeric mean/median/std/quartiles and exploratory IQR outlier count; text length extremes.
- Data Profiling: aggregate summary, filterable/sortable column table, numeric histograms, categorical frequencies, temporal periods, quartiles/outliers, invalid/ambiguous date counts and per-column findings, all from the last analysis without re-reading the file.
- Extended diagnostics (Fase 7.1, non-destructive): missing-pattern combinations, per-column Unicode/whitespace/NFKC counts, MAD and MAD outlier counts, exploratory correlations and functional dependencies, and XLSX structural metadata (merged cells, possible title rows, blank/duplicate headers, separator rows).
- Contracts: declarative JSON validation for the current in-memory dataset (`not_null`, `unique`, `min`, `max`, `allowed_values`, `regex`, `type`), with counts and metadata only; it never modifies data or the Quality Score.
- Transformaciones (Fase 7.2, controlled scope): declarative plans of deterministic operations (trim, whitespace normalization, Unicode NFKC/NFC/NFD, column-name normalization with deterministic collision suffixes, and explicit type conversion), a preview with row/cell counts and bounded before/after examples, explicit approval, application only to an in-memory copy, post-validation, and metadata-only audit. No automatic cleaning, imputation, deduplication, export or overwrite.
- Rules:
  - missing values (nulls, empty strings, whitespace-only strings);
  - exact duplicate rows (counting only extra rows);
  - possible duplicate keys (single columns and pairs, clearly marked as hypotheses);
  - invalid/mixed data types and ambiguous/inconsistent date formats;
  - format inconsistencies (leading/trailing spaces, case variants, mixed numeric formats);
  - constant columns.
- Structured findings with code, rule, category, column, severity, affected count, description, explanation, recommendation and optional row references.
- Heuristic 0–100 score using `Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)`, with normalized, non-overlapping category masks.
- Streamlit dashboard with KPI cards, column table, severity/category filters, issue detail, score explanation and HTML/Excel downloads.
- Incidencias: stable IDs, severity/category/column/state filters, search and sorting, severity/category/column charts, incident detail with explanation, recommendation and technical data, affected row indices when the engine provides them, and pending/reviewed state in session without re-analysis. The page explicitly distinguishes reviewed from corrected data.
- Historial: metadata plus aggregated findings in local SQLite, same-dataset/version comparisons, new/resolved/persistent incidents, dimension deltas, score and issue-count evolution, and individual deletion with confirmation.
- Reportes: executive/technical preview from the real analysis, score/issue/profile summaries, HTML/Excel exports, and a disabled sample-annex option because original data is never exported.
- Configuración: active rules, reference thresholds, session preferences (language, CSV separator), persisted local retention and local storage/limits. Language and CSV separator are session-only; retention persists locally. Preferences do not alter the engine's rule set or scores.
- CLI for repeatable local runs.
- HTML report with summary, score, profile table and filterable issue cards.
- Excel report with `Resumen`, `Perfilado` and `Incidencias` sheets.
- Text formula-injection protection in Excel exports.
- Local SQLite history with metadata only; records can be listed and deleted. History failures do not stop analysis.
- Synthetic sample datasets and a full pytest suite.
- Synthetic demo datasets (clean/dirty) available in the dashboard: load and analyze without uploading, or download as CSV/XLSX.

DQT intentionally does **not** impute, correct, deduplicate in place or modify input files. It reports and recommends.

## 4. Screenshots

No screenshots are included in this repository. The interface is local and may change with Streamlit versions; running `streamlit run app.py` is the reliable way to see the current dashboard. This avoids inventing visual claims or stale images.

## 5. Architecture

```
data-quality-toolkit/
├── app.py                         # Streamlit dashboard
├── main.py                        # CLI
├── dqt_entry.py                   # PyInstaller entry point (unified executable)
├── DQT.exe                        # single-file executable (build output, not versioned)
├── build_dqt.bat                  # rebuild DQT.exe
├── build_info.txt                 # build traceability (timestamp + commit)
├── IniciarDQT.py                  # legacy launcher source (kept for reference)
├── standalone_entry.py            # legacy PyInstaller entry (kept for reference)
├── build_exe.bat                  # legacy launcher build script (kept for reference)
├── build_portable.bat             # legacy portable build script (kept for reference)
├── pyproject.toml
├── uv.lock                       # locked dependencies of the dev environment
├── .gitignore
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.yml
│   │   └── feature_request.yml
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
│       └── ci.yml                # CI: 3 OS × Python 3.11–3.14
├── LICENSE
├── README.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── src/dqt/
│   ├── config.py                  # paths, limits, score weights
│   ├── demo_data.py               # synthetic clean/dirty datasets and bytes
│   ├── errors.py                    # user-facing exceptions
│   ├── models.py                    # dataclasses (profiles, findings, results)
│   ├── quality.py                   # score calculation
│   ├── application/analyze.py       # read -> profile -> rules -> result
│   ├── ui/
│   │   ├── charts.py                # Altair charts fed by real analysis data
│   │   ├── components.py            # KPI/header/download presentation helpers
│   │   ├── theme.py                 # shared Stitch-derived visual system and tokens
│   │   ├── labels.py                # Spanish labels and filter options
│   │   ├── profiling.py             # Data Profiling page and table helpers
│   │   ├── diagnostics.py           # extended diagnostics UI
│   │   ├── contracts.py             # declarative contracts page
│   │   ├── transforms.py             # plan/preview/apply-on-copy page
│   │   ├── incidents.py             # Incidencias page and chart helpers
│   │   ├── history.py               # Historial page and comparison UI
│   │   ├── reports.py               # Reportes preview/export page
│   │   ├── configuration.py         # Configuración rules/settings page
│   │   └── __init__.py
│   ├── incidents/
│   │   ├── logic.py                 # stable IDs, filters, sorting, state, stats
│   │   └── __init__.py
│   ├── history/
│   │   ├── comparison.py            # comparison scope, dimensions, incident sets
│   │   └── __init__.py
│   ├── ingestion/
│   │   ├── csv_reader.py
│   │   ├── excel_reader.py
│   │   ├── names.py                 # column normalization
│   │   └── __init__.py              # read_table dispatcher
│   ├── profiling/
│   │   ├── statistics.py            # missing mask, type inference, profiles
│   │   ├── details.py               # aggregate numeric/categorical/date details
│   │   ├── diagnostics.py           # missing/Unicode/MAD/dependency/Excel aggregates
│   │   ├── profiler.py              # public profiling facade
│   │   └── __init__.py
│   ├── contracts/
│   │   └── __init__.py              # declarative rules and non-mutating validation
│   ├── operations/
│   │   ├── spec.py                  # operation/parameter contracts
│   │   ├── registry.py              # catalog and validated application
│   │   ├── text.py                  # trim/whitespace/Unicode/column names
│   │   ├── types.py                 # explicit type conversion
│   │   └── __init__.py
│   ├── pipeline/
│   │   ├── plan.py                  # declarative plans, approval and lifecycle
│   │   ├── engine.py                # copy-only execution, post-validation and audit hooks
│   │   └── __init__.py
│   ├── preview/
│   │   ├── build.py                 # non-mutating simulation and counts
│   │   ├── model.py                 # preview/result/example models
│   │   └── __init__.py
│   ├── audit/
│   │   ├── store.py                 # metadata-only audit records/SQLite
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
│   ├── storage/
│   │   ├── history.py               # SQLite metadata and aggregated findings
│   │   └── __init__.py
├── tests/
├── sample_data/
├── docs/
├── reports/.gitkeep
└── .streamlit/config.toml
```

Justified additions beyond the initial structure: `models.py` (shared result types), `quality.py` (score separated from rules), `rules/engine.py` (mask union and stable ordering), `rules/constant_columns.py` (rule E), `ingestion/names.py` (consistent column normalization), `profiling/details.py` (aggregation-ready column details), `profiling/diagnostics.py` (missing patterns, Unicode counts, MAD, exploratory dependencies and Excel structure aggregates), `contracts/__init__.py` (declarative, non-mutating validation), `operations/` (operation/parameter contracts, deterministic text/type operations and catalog), `pipeline/` (declarative plans, explicit approval, copy-only execution, post-validation and audit hooks), `preview/` (non-mutating simulation with counts and bounded examples), `audit/store.py` (metadata-only audit records and optional separate SQLite table), `ui/transforms.py` (plan/preview/apply-on-copy workspace), `incidents/logic.py` (stable incident IDs, filters, sorting, state and stats), `ui/profiling.py` (Data Profiling presentation/table helpers), `ui/diagnostics.py` (extended diagnostics presentation), `ui/contracts.py` (contracts workspace), `ui/incidents.py` (Incidencias presentation), `ui/theme.py` (shared design tokens and KPI/badge/table utilities), `ui/reports.py` (Reportes preview/export page), `ui/configuration.py` (Configuración preferences and local retention) and `ui/history.py` (Historial presentation), plus the package `__init__` exports. These keep the engine testable and the interface independent.

Data flow:

1. **Ingest** a CSV/XLSX bytes object or path; validate size and format.
2. **Normalize** column names and keep the original file untouched.
3. **Profile** each column with type-appropriate statistics.
4. **Run rules**; each rule returns findings plus exact cell/row masks.
5. **Union masks by category** so a cell/row is not counted twice within its category.
6. **Compute** N, D, T and C, then the 0–100 score.
7. **Report** through HTML/Excel or the Streamlit UI; optionally store metadata, a content hash and aggregated findings in SQLite.

The engine never receives a writable handle to the original file. CSV/Excel data is read into memory; exports are written separately.

Detailed design and rule documentation: [`docs/architecture.md`](docs/architecture.md), [`docs/design_system.md`](docs/design_system.md), [`docs/quality_rules.md`](docs/quality_rules.md), [`docs/limitations.md`](docs/limitations.md), [`docs/privacy_retention.md`](docs/privacy_retention.md), [`docs/fase6_historial.md`](docs/fase6_historial.md) and [`docs/audit_stage0.md`](docs/audit_stage0.md).

## 6. Technologies

- Python 3.11–3.14 (declared); only 3.14.3 has been verified in the project venv.
- pandas 3.x (tested with 3.1.2).
- openpyxl 3.x (tested with 3.1.5) for XLSX.
- Streamlit 1.x (tested with 1.68.0) for the local dashboard.
- Altair 5.x/6.x (tested with 6.4.0) for interactive charts.
- pytest 8+/9 (tested with 9.2.0).
- SQLite (standard library) for optional metadata history.
- HTML/CSS/vanilla JavaScript for the standalone report (no external CDN).

No paid services, API keys, wallets or cloud dependencies are used.

## 7. Requirements

- Python 3.11–3.14 is declared by the project; only Python 3.14.3 has been verified in this environment. Other versions are not claimed as compatible until they are tested or pass CI.
- Free dependencies are declared in `pyproject.toml` (canonical). `requirements.txt` was removed in P0.2 because `pyproject.toml` is the source of truth; there is no duplicate requirements manifest. Install with `.[dev,app]` for development or `.[build]` for PyInstaller builds.
- Approximately 50 MB default input limit per file, configurable with `DQT_MAX_FILE_MB` or `--max-mb`.
- Optional local SQLite history (standard library; no server).

## 8. Installation

Using [uv](https://docs.astral.sh/uv/) (recommended; `pyproject.toml` is canonical):

```bat
uv venv
uv pip install -e ".[dev,app]"
```

The project includes `uv.lock`, which locks the resolved dependencies of the development environment so they can be reproduced. Keep it synchronized with the dependencies declared in `pyproject.toml`: when those change, regenerate it with `uv lock` instead of editing it by hand:

```bat
uv lock
uv sync --locked
```

`uv lock` resolves dependencies from `pyproject.toml` and may require network access. `uv sync --locked` installs from the lock file and fails if the lock is out of date with `pyproject.toml`. `uv sync --extra dev` is a development flow that also resolves dependencies and may require network access if the packages are not available locally; it is not a locked install.

Using standard Python/pip (alternative):

Windows:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -U pip
pip install -e ".[dev,app]"
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
pip install -e ".[dev,app]"
```

The editable install exposes the `dqt` package from `src/`. If you prefer not to install, run from the project root with `PYTHONPATH=src` (or add `src` to `sys.path`).

## 9. Storage configuration

DQT centralizes its storage paths to support different execution modes:

### Execution modes

| Mode | Data dir (`DQT_DATA_DIR`) | Reports dir (`DQT_REPORTS_DIR`) |
|---|---|---|
| **Source / editable** | `<repo>/.data` | `<repo>/reports` |
| **Conventional install** | `%LOCALAPPDATA%\DQT`<br>`~/.local/share/dqt` (Linux)<br>`~/Library/Application Support/DQT` (macOS) | `<data_dir>/reports` |
| **Portable (PyInstaller)** | Same as conventional (user data directory) | `<data_dir>/reports` |

- **History** is stored in `<data_dir>/history.db` (SQLite, metadata only).
- **Reports** are written as timestamped HTML/XLSX files in `<reports_dir>/`.

### Environment variables

Override the defaults per user:

```bat
set DQT_DATA_DIR=C:\my\data
set DQT_REPORTS_DIR=C:\my\reports
```

```bash
export DQT_DATA_DIR=/home/user/dqt_data
export DQT_REPORTS_DIR=/home/user/dqt_reports
```

### CLI arguments

Configure per execution:

```bat
python main.py input.csv --data-dir C:\my\data --reports-dir C:\my\reports --no-history
python main.py input.csv --out ./custom_output --data-dir ./data
```

| Argument | Effect |
|---|---|
| `--data-dir` | Sets the history/database directory for this run |
| `--reports-dir` | Sets the default reports directory (overridden by `--out`) |
| `--out` | Overrides `--reports-dir` for this execution's report output |
| `--no-history` | Skips history storage entirely |

### Precedence

CLI arguments > environment variables > mode defaults.

### Examples

```bat
REM Use default locations for the modalidad
python main.py data.csv

REM Set locations via environment
set DQT_DATA_DIR=D:\analisis\dqt_data
set DQT_REPORTS_DIR=D:\analisis\dqt_reports
python main.py data.csv

REM Set locations per run
python main.py data.csv --data-dir ./my_data --reports-dir ./my_reports

REM Override reports output for a single run
python main.py data.csv --out ./quick_reports --data-dir ./archive

REM Skip history (useful for automated runs)
python main.py data.csv --no-history

REM Paths with spaces are supported
python main.py "C:\My Data\file.csv" --data-dir "C:\My Data\DQT Data"
```

## 10. Execution

Dashboard:

```bat
streamlit run app.py
```

Or, with uv:

```bat
uv run streamlit run app.py
```

Open the local URL shown by Streamlit, choose a section from the sidebar, upload a `.csv` or `.xlsx`, choose a sheet for Excel, and press **Ejecutar análisis**. Use **Data Profiling** to explore the loaded result and its extended diagnostics (missing patterns, Unicode/whitespace, MAD, exploratory dependencies and XLSX structure), **Contratos** to validate the current in-memory dataset against a declarative JSON contract, **Transformaciones** to build a plan, preview exact row/cell changes with bounded examples, explicitly approve and apply it only to an in-memory copy, and review metadata-only audit records, **Incidencias** to filter, prioritize, inspect and mark incidents as reviewed, **Historial** to review previous analyses, compare two versions of the same dataset, follow score/issue trends and delete individual records with confirmation, **Reportes** to preview and export the analysis as HTML/Excel, **Configuración** to review rules and session preferences, and **Analizar datos** for the score/columns/issues/report exports. All nine sections are functional; **Configuración** preferences are session-only and do not alter the engine's rules or scores.

The dashboard sidebar also has a **Datos de prueba** expander with two synthetic datasets (`dirty` and `clean`). **Cargar y analizar datos de prueba** runs the analysis locally and shows the synthetic-data banner; the same expander provides **Descargar CSV** and **Descargar XLSX** so you can inspect or upload the files separately.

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

### Single executable (`DQT.exe`)

`DQT.exe` is a PyInstaller **onefile** build with the Python runtime, Streamlit, the engine and `app.py` embedded. It is the **official** way to run DQT on Windows: it does not need `.venv`, the source folder or a Python installation. It is the successor of the legacy `IniciarDQT.exe` launcher and `DQT_Portable.exe` builds (kept in the repository for reference, but not needed).

Double-click it from anywhere and it starts a local server, then opens the default browser **only after** the server health check (`/_stcore/health`) confirms it is ready (timeout 60 s).

Modes:

| Command | Behaviour |
|---|---|
| `DQT.exe` | Starts the Streamlit UI, per-user storage (`%LOCALAPPDATA%\DQT`). |
| `DQT.exe --portable` | Starts the UI with storage next to the executable (`.data/`, `reports/`). |
| `DQT.exe --cli [args]` | Delegates the remaining arguments to the DQT CLI (`analyze`, `backup-history`, …). |
| `DQT.exe --check` | Verifies the frozen environment and prints runtime/storage paths. Useful for support. |
| `DQT.exe --no-browser` | Starts the server without opening the default browser (testing, remote sessions). |
| `DQT.exe --port N` | Fixes the local port instead of auto-selecting a free one. |

Examples:

```bat
DQT.exe --check
DQT.exe --portable
DQT.exe --cli analyze sample_data\clean_dataset.csv
DQT.exe --no-browser --port 8765
```

Storage:

- **Default (per-user):** data and reports go to `%LOCALAPPDATA%\DQT` (`history.db`, `reports/`). This keeps the executable folder clean and is the recommended mode.
- **Portable:** `DQT.exe --portable` stores data in a `.data/` folder next to the executable. The storage folder is the **real** executable directory — never PyInstaller's temporary `_MEIPASS` extraction directory.
- `DQT_DATA_DIR` / `DQT_REPORTS_DIR` environment variables are honored when set explicitly (they take precedence over the defaults; `--portable` overrides them to the executable folder).

First startup notes:

- **Startup time:** about **16 s** on this machine after onefile extraction (extraction varies ~15–48 s depending on disk/antivirus). The console shows progress messages; the browser opens only when the server is actually ready.
- **Windows SmartScreen:** the executable is not code-signed, so on first run Windows may warn "Windows protected your PC". Click **More info → Run anyway**. This is expected for an unsigned local build.
- It opens the default browser; it is not a native desktop window. Close the console window (or Ctrl+C) to stop the server — no background processes remain.

Rebuild (Windows):

```bat
uv pip install --python .venv\Scripts\python.exe ".[build]"
build_dqt.bat
```

`build_dqt.bat` runs PyInstaller in one-file/console mode (`--collect-all dqt/pandas/openpyxl/streamlit/altair`, embeds `app.py`), copies `dist\DQT.exe` to the project root, and writes `build_info.txt` with the build timestamp and source commit for traceability.

> **Legacy launchers.** `IniciarDQT.exe` (lightweight starter requiring `.venv`) and `DQT_Portable.exe` (previous portable build without per-user/portable mode separation) remain in the repository for reference. New deployments should use `DQT.exe`.

The repository's `.bat` build scripts are Windows-only; on macOS/Linux use PyInstaller with a platform-specific command or script.

## 11. Example analysis

The repository includes synthetic samples:

- `sample_data/clean_dataset.csv` — expected to score 100 with no findings.
- `sample_data/dirty_dataset.csv` — intentional missing values, duplicates, mixed types, ambiguous dates, spacing/case issues and a constant column.
- `sample_data/mixed_dataset.xlsx` — sheets `Ventas` (clean), `Clientes` (dirty) and `Notas` (constant/notes).

Run the dirty sample and inspect the generated `reports/dqt_report_dirty_*.html` or `.xlsx`. The sample results are deterministic for the current code and test suite; scores are heuristic and documented as such.

The dashboard also generates synthetic demo datasets: `dirty` (12 rows × 9 columns, with intentional missing values, duplicates, invalid amounts, ambiguous dates, spacing/case issues and a constant column) and `clean` (12 rows × 8 columns, expected 100/0). Use **Datos de prueba** in the sidebar to load and analyze one without uploading, or download it as CSV/XLSX. The dirty demo is useful to see every rule family; the clean demo shows a 100/100 result.

## 12. Tests

```bat
uv run pytest -q
```

If you use an active project virtual environment, the equivalent command is `python -m pytest -q`.

The suite covers CSV encodings/delimiters/empty files/size limits, XLSX sheets/unnamed columns/empty sheets/invalid files, profiling, missing values, exact/partial duplicates, data types/ambiguous dates, formatting/constant columns, score math and non-double-counting, HTML/Excel exports, formula protection, source immutability, large input within limits, history metadata-only schema, content hashes and aggregated findings, comparison scope/rejection, new/resolved/persistent sets, dimension deltas, evolution grouping, record deletion, retention 30/90/unlimited, boundary/invalid timestamps, atomic cleanup failure and idempotent runs, the Fase 7.2 plan/preview/copy-only execution/audit tests (including no original mutation, cancellation, approval/version binding, conversion failure, metadata-only SQLite audit and preview/apply count agreement), the synthetic samples, the dashboard `AppTest` (including the demo dirty/clean flow, incident filters/state persistence, Data Profiling navigation/column selection and extended diagnostics, Contract page validation with the current in-memory frame, Transformaciones preview/apply-on-copy flow, Reportes export actions with the sample annex disabled, Configuration session/retention persistence, history list/comparison/evolution, sidebar/page delete confirmation, retention cleanup, report min/max protection and the 10-row threshold), the starter launcher in source mode, and the portable entry `--check`.

At the time of writing, the suite passes locally (201 tests). Test expectations are defined from intended behavior, not by replaying implementation details.

## 13. Privacy and security

- **Local processing:** CSV/XLSX bytes are read and processed in memory; no network calls are made by the application.
- **No telemetry:** Streamlit usage statistics are disabled in `.streamlit/config.toml`; the project collects no analytics.
- **No external services:** no APIs, credentials, wallets or cloud uploads.
- **Input protection:** files are opened read-only; DQT never overwrites or edits them.
- **Reports do not show cell values by default:** they include metadata, profiles and issue text/row references. HTML, Excel and Data Profiling mask `min`/`max` for datasets below 10 rows and explain it; `mean`/`median` may remain visible. Row references and key columns can enable indirect re-identification in small or singular datasets; hiding `min`/`max` does not make a report anonymous, and the 10-row threshold is exposure reduction, not an anonymization guarantee. The original values stay in the source file.
- **History:** SQLite stores timestamp, file name, source type, sheet, dimensions, score, issue counts, a content hash and aggregated findings, plus an additive retention setting. No data, cell values or samples are stored. File names/sheet names can still be identifying. History errors are non-fatal.
- **Retention and deletion:** retention can be 30, 90 days or unlimited; cleanup is atomic, idempotent and skips naive/invalid timestamps. Persisted 0/negative or unrecognized retention values raise a controlled HistoryError instead of silently changing the policy; a missing key defaults to 90. Both the sidebar and Historial require an explicit confirmation bound to the currently selected record and its findings; changing the selection clears the confirmation, deleting resets it, and cancel leaves the history intact.
- **Excel safety:** text values starting with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with an apostrophe to reduce formula-injection risk. HTML is escaped.
- **Limits:** configurable file size and row caps; invalid files produce controlled errors without stack traces in the UI/CLI.
- **Synthetic data:** all bundled examples and tests are synthetic.

This is a privacy-conscious design, not a guarantee against every misuse. Review the code and your organization's policies before processing sensitive files.

## 14. History management (Fase 2B.5)

DQT includes a complete history management subsystem to detect legacy SQLite history databases, create verified backups, migrate histories to the current location, and verify migrations.

### 14.1 CLI commands

Four new subcommands are available:

| Command | Purpose |
|---------|---------|
| `dqt detect-history` | Scans known legacy locations for DQT history databases, shows validity and metadata |
| `dqt backup-history <source> [--backup-dir DIR]` | Creates a verified backup of a history database |
| `dqt migrate-history <source> <dest> [--backup-dir DIR]` | Migrates a legacy history to the current location (transactional, with mandatory backup and pre-commit verification) |
| `dqt verify-migration <source> <dest>` | Verifies integrity and equivalence between two history databases |

#### Examples

```bat
REM Detect legacy histories
dqt detect-history

REM Create a backup of the current history
dqt backup-history --source .data/history.db --backup-dir ./backups

REM Create a backup of a legacy history
dqt backup-history --source "C:\Old\DQT\history.db"

REM Migrate a legacy history to the current location
dqt migrate-history --source "C:\Old\DQT\history.db" --dest ".data/history.db"

REM Migrate with custom backup directory
dqt migrate-history --source "C:\Old\DQT\history.db" --dest ".data/history.db" --backup-dir "./migration_backups"

REM Verify a migration
dqt verify-migration --source "C:\Old\DQT\history.db" --dest ".data/history.db"

REM Non-interactive migration (for scripts)
dqt migrate-history --source legacy.db --dest current.db --yes
```

#### Backward compatibility

The original positional-argument CLI still works for the `analyze` command:

```bat
REM Both forms work
dqt analyze sample_data/dirty_dataset.csv --format both
dqt sample_data/dirty_dataset.csv --format both
```

### 14.2 Streamlit interface

A **Gestión de Historiales** section is integrated into the **Configuración** page, organized in four tabs:

1. **Detectar** — Lists all detected legacy histories with path, validity, analysis/findings counts, size, and last activity date.
2. **Backup** — Specify a history file and optional backup directory; creates a verified backup with integrity check and content comparison.
3. **Migrar** — Select source and destination, review a summary, confirm explicitly, then execute. Shows backup location and migrated counts on success.
4. **Verificar** — Independent verification of integrity and equivalence between two history databases.

Safety rules in the UI:
- No operation runs on app start or tab switch
- Migration requires explicit checkbox confirmation before execution
- Streamlit reruns never trigger duplicate operations
- No sensitive data (cell values, row samples) is displayed
- Destination with existing data is never overwritten
- Original histories and backups are never auto-deleted

### 14.3 Technical details

**Detection** scans known historical locations (previous DQT data directories, portable build locations, user profile directories). Each candidate is validated for schema completeness (`analyses`, `analysis_findings`, `app_settings` tables) and reported with metadata.

**Backup** creates a timestamped copy, runs `PRAGMA integrity_check`, and verifies content equivalence (row counts, hashes) between source and backup. The backup filename format is `history_backup_YYYYMMDD_HHMMSS.db`.

**Migration** is fully transactional:
1. Validates both source and destination schemas
2. Checks destination is empty (zero rows in all three tables)
3. Creates a mandatory verified backup of the source
4. Begins a SQLite transaction
5. Copies `analyses`, `analysis_findings`, and `app_settings` with ID preservation
6. Runs `verify_migration()` inside the transaction (before COMMIT)
7. Commits only if verification passes; otherwise rolls back
8. Destination is never modified on failure; backup is preserved

**Verification** checks:
- SQLite `integrity_check` on both databases
- Schema compatibility
- Row count equality for all three tables
- Content equivalence via content hashes
- Primary key (ID) preservation
- `app_settings` value equivalence

**Recovery limitations:**
- If `COMMIT` fails (disk full, power loss, SQLite I/O error), the destination may contain partial data. The source and backup remain intact.
- After a failed migration, the destination file may exist with partial writes. Delete it manually before retrying.
- Abrupt process termination during migration leaves the transaction uncommitted (rolled back by SQLite on next connection); destination is clean.
- WAL mode is not explicitly enabled; recovery behavior depends on SQLite's default journal mode.

### 14.4 Restoring from backup

If a migration fails or produces unexpected results:
1. The original source history is unchanged (migration never modifies it)
2. A verified backup exists at the path shown during migration/backup
3. Copy the backup to the desired location manually:
   ```bat
   copy "C:\backups\history_backup_20241219_143022.db" ".data\history.db"
   ```
4. Verify with `dqt verify-migration <backup> <destination>`

### 14.5 Difference summary

| Operation | Modifies source? | Modifies destination? | Creates backup? | Requires confirmation? |
|-----------|------------------|----------------------|-----------------|------------------------|
| `detect-history` | No | No | No | No |
| `backup-history` | No | No (creates new file) | Yes (is the operation) | No |
| `migrate-history` | No | Yes (if confirmed) | Yes (mandatory) | Yes (explicit checkbox) |
| `verify-migration` | No | No | No | No |

---

## 15. Limitations

- The score is a heuristic triage signal, not a universal certification or a measure of business fitness.
- Type inference uses pattern rules; identifiers with leading zeros are treated as text, and unusual formats may need review.
- Ambiguous dates (for example `01/02/2024`) cannot be resolved without business context.
- Possible duplicate keys are hypotheses, not confirmed keys; they are not included in the score.
- DQT does not impute, correct or remove data automatically.
- XLSX only (`.xlsx`), not legacy `.xls`, Excel macros or password-protected workbooks.
- Large files are capped (default 50 MB / 1,000,000 rows); streaming/very large-file handling is out of scope for this version.
- Reports intentionally omit cell values; detailed investigation requires the source file.
- History stores metadata only, so it cannot reconstruct what was in a file.
- Demo datasets are synthetic; the dirty demo intentionally contains defects, and the clean demo is a reference, not real business data.
- Excel formula protection prefixes risky text; it is defense-in-depth, not a substitute for validating untrusted workbooks.

See `docs/limitations.md` for the full list.

## 16. Roadmap

Possible, explicitly optional next steps:

- Expected-type configuration per column (rather than inference-only).
- Saved rule sets and scheduled local runs (still offline).
- More export formats (only with a justified need).
- Improved visual profiling and exportable filter presets.
- Packaging/console entry point and release notes.

No cloud service, paid dependency or external data sharing is planned.

## 17. License

MIT License. See `LICENSE`.

## 18. Guías de la comunidad

Las contribuciones se aceptan mediante Issues y Pull Requests, sujetos a revisión. Antes de contribuir, consulta:

- [CONTRIBUTING.md](CONTRIBUTING.md) — configuración del entorno, cómo ejecutar los tests y el proceso de contribución.
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) — el Contributor Covenant v2.1 que sigue este proyecto.
- [SECURITY.md](SECURITY.md) — estado y política de reporte de vulnerabilidades.

---

## Guía en español

**Qué es:** Data Quality Toolkit es una herramienta local para analizar CSV/XLSX, detectar problemas de calidad y generar reportes HTML/Excel. Funciona sin conexión, sin servicios externos y sin modificar el archivo original.

**Instalación (uv):**

```bat
uv venv
uv pip install -e ".[dev,app]"
```

El proyecto dispone de `uv.lock`, que fija las dependencias resueltas del entorno de desarrollo para que puedan reproducirse. Su contenido debe mantenerse sincronizado con las dependencias declaradas en `pyproject.toml`: cuando estas cambien, regéneralo con `uv lock` en lugar de editarlo a mano:

```bat
uv lock
uv sync --locked
```

`uv lock` resuelve las dependencias desde `pyproject.toml` y puede requerir acceso a red. `uv sync --locked` instala desde el archivo bloqueado y falla si está desactualizado respecto a `pyproject.toml`. `uv sync --extra dev` es un flujo de desarrollo que también resuelve dependencias y puede requerir red si los paquetes no están disponibles localmente; no es una instalación locked.

Con pip (alternativa):

Windows:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -U pip
pip install -e ".[dev,app]"
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
pip install -e ".[dev,app]"
```

`requirements.txt` se eliminó en P0.2 porque `pyproject.toml` es la fuente canónica; no se necesita un archivo de requisitos separado.

**Ejecutar el dashboard:**

```bat
streamlit run app.py
```

Carga un archivo CSV o XLSX, selecciona la hoja (si aplica) y pulsa **Ejecutar análisis**. Verás la puntuación, el perfil por columna y las incidencias; puedes filtrar por severidad/categoría y descargar el reporte.

En el panel izquierdo, el expandible **Datos de prueba** incluye dos datasets sintéticos: `sucio` (12×9, con valores faltantes, duplicados, tipos inválidos, fechas ambiguas, espacios/mayúsculas y una columna constante) y `limpio` (12×8, espera 100/0). Usa **Cargar y analizar datos de prueba** para explorar la app sin subir nada, o **Descargar CSV/XLSX** para obtener el archivo y subirlo después. Los datos son sintéticos y no contienen información real.

**Ejecutar por línea de comandos:**

```bat
python main.py sample_data\dirty_dataset.csv --format both --out reports
```

**Inicio con doble clic:** doble clic en `DQT.exe` desde cualquier carpeta. Es un ejecutable autocontenido con Python y Streamlit embebidos: no necesita `.venv`, el código fuente ni Python instalado. Inicia el servidor en `127.0.0.1`, espera a que esté realmente listo (comprobación de salud, hasta 60 s) y solo entonces abre el navegador. Cierra la consola (o Ctrl+C) para detenerlo; no quedan procesos en segundo plano.

Por defecto guarda datos e historial en `%LOCALAPPDATA%\DQT`; con `--portable` los guarda en una carpeta `.data/` junto al ejecutable. Opciones:

```bat
DQT.exe                  DQT.exe --portable        DQT.exe --cli analyze sample_data\clean_dataset.csv
DQT.exe --check          DQT.exe --no-browser      DQT.exe --port 8765
```

- `--check`: verifica el entorno empaquetado e imprime rutas de almacenamiento (soporte).
- `--portable`: almacenamiento junto al ejecutable (`.data/`, `reports/`), nunca en la carpeta temporal de extracción.
- `--cli ...`: delega los argumentos restantes a la CLI (`analyze`, `backup-history`, …).
- `--no-browser`: no abre el navegador (pruebas, sesiones remotas).
- `--port N`: fija el puerto local en lugar de elegir uno libre.

Primer arranque: tarda ~16 s en esta máquina (extracción del onefile, ~15-48 s según disco/antivirus). El ejecutable no está firmado; Windows SmartScreen puede avisar "Windows protegió su equipo" → **Más información → Ejecutar de todas formas**. Solo se descarga/reconstruye en Windows; en macOS/Linux usa PyInstaller con un comando específico de la plataforma.

Para reconstruirlo en Windows:

```bat
uv pip install --python .venv\Scripts\python.exe ".[build]"
build_dqt.bat
```

`build_dqt.bat` genera `DQT.exe` (un solo archivo) y escribe `build_info.txt` con la fecha del build y el commit del código fuente para trazabilidad. Los scripts `.bat` del repositorio son solo de Windows; en macOS/Linux usa PyInstaller con un comando o script específico de la plataforma.

**Tests:**

```bat
uv run pytest -q
```

Si usas un entorno virtual activo del proyecto, el comando equivalente es `python -m pytest -q`.

**Privacidad:** DQT procesa localmente; no hay telemetría ni llamadas de red. El historial SQLite guarda metadatos (fecha, nombre de archivo/hoja, filas, columnas, puntuación, incidencias, hash y hallazgos agregados), no valores de celdas ni muestras. Esos metadatos pueden incluir nombres identificables. En datasets con menos de 10 filas, los reportes HTML y Excel ocultan `min`/`max` para no revelar datos; con 10 o más se muestran. La retención local puede configurarse a 30, 90 días o sin límite; la limpieza es atómica, repetible y conserva registros con fecha inválida o sin zona horaria. Historial y barra lateral exigen confirmación explícita para borrar un registro; cancelar no elimina nada. Los archivos de entrada no se modifican.

**Puntuación:** es heurística (`Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)`) y sirve para triage, no como certificación. Revisa las incidencias y el contexto de negocio.

**Contribuciones:** las contribuciones se aceptan mediante Issues y Pull Requests, sujetos a revisión. Consulta [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) y [SECURITY.md](SECURITY.md).