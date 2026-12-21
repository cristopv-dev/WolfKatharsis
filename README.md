# Data Quality Toolkit

**Data Quality Toolkit (DQT)** is a local, open-source Python tool for profiling CSV and Excel files, running explicit data-quality checks, and generating downloadable HTML/Excel reports. It is designed as a practical toolkit for business analysts, not as a broad data-platform framework.

The project is 100% local: no file contents leave the machine, no external services are called, and no telemetry is collected. All examples and tests use synthetic data.

- **Engine:** Python + Pandas, independent of the interface.
- **Interfaces:** Streamlit dashboard, CLI, lightweight starter and single-file portable build (`DQT_Portable.exe`).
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
├── IniciarDQT.py                  # launcher source
├── IniciarDQT.exe                 # lightweight starter (launcher)
├── build_exe.bat                  # rebuild the lightweight launcher
├── standalone_entry.py            # PyInstaller entry for the portable build
├── DQT_Portable.exe               # single-file portable build
├── build_portable.bat             # rebuild the portable build
├── pyproject.toml
├── requirements.txt
├── .gitignore
├── LICENSE
├── README.md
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
│   │   ├── labels.py                # Spanish labels and filter options
│   │   ├── profiling.py             # Data Profiling page and table helpers
│   │   └── __init__.py
│   ├── ingestion/
│   │   ├── csv_reader.py
│   │   ├── excel_reader.py
│   │   ├── names.py                 # column normalization
│   │   └── __init__.py              # read_table dispatcher
│   ├── profiling/
│   │   ├── statistics.py            # missing mask, type inference, profiles
│   │   ├── details.py               # aggregate numeric/categorical/date details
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

Justified additions beyond the initial structure: `models.py` (shared result types), `quality.py` (score separated from rules), `rules/engine.py` (mask union and stable ordering), `rules/constant_columns.py` (rule E), `ingestion/names.py` (consistent column normalization), `profiling/details.py` (aggregation-ready column details) and `ui/profiling.py` (Data Profiling presentation/table helpers), plus the package `__init__` exports. These keep the engine testable and the interface independent.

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
- Altair 5.x/6.x (tested with 6.4.0) for interactive charts.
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
cd C:\Users\Zhafx\Desktop\DataQualityToolkit
uv venv
uv pip install -e ".[dev]"
```

Using standard Python/pip:

```bat
cd C:\Users\Zhafx\Desktop\DataQualityToolkit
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

Open the local URL shown by Streamlit, choose a section from the sidebar, upload a `.csv` or `.xlsx`, choose a sheet for Excel, and press **Ejecutar análisis**. Use **Data Profiling** to explore the loaded result, **Analizar datos** for the score/columns/issues/report exports, and the filters/downloads as applicable. The dashboard ships with functional **Dashboard**, **Analizar datos** and **Data Profiling** sections; the other sections are clearly marked as prepared for later development.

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

### Lightweight launcher (`IniciarDQT.exe`)

`IniciarDQT.exe` is a small PyInstaller launcher for the project. Double-click it from the project root and it will:

1. Verify `app.py` and `.venv\Scripts\python.exe`.
2. Pick a free localhost port (default behavior; `--port` fixes one).
3. Start Streamlit bound to `127.0.0.1` with telemetry disabled.
4. Open the default browser at the local URL.
5. Keep the console open with the server URL; closing the window stops the platform.

It is a **starter**, not a standalone bundled application: keep the `.exe` together with `app.py`, the project folder and `.venv`. If dependencies are missing, the launcher prints the install command instead of silently downloading anything.

Useful options (also forwarded by the exe):

```bat
IniciarDQT.exe --check
IniciarDQT.exe --no-browser --port 8765
```

`--check` validates the environment; `--no-browser` is useful for testing/remote sessions; `--port` avoids automatic port selection.

Rebuild the executable after changing the launcher:

```bat
uv pip install --python .venv\Scripts\python.exe pyinstaller
build_exe.bat
```

`build_exe.bat` runs PyInstaller in one-file/console mode, copies `dist\IniciarDQT.exe` to the project root, and cleans temporary build folders. The built launcher was verified with `--check` and by starting the real server and receiving HTTP 200 on `/_stcore/health` and `/`.

### Portable single executable (`DQT_Portable.exe`)

`DQT_Portable.exe` is a PyInstaller **onefile** build with the Python runtime, Streamlit, the engine and `app.py` embedded. It does not need `.venv` or the source folders. Double-click it and it starts a local server and opens the default browser.

The demo datasets are generated in code by `src/dqt/demo_data.py`, so the portable build does not need the `sample_data/` folder.

- Size: about 102 MB.
- Reports/history are written next to the `.exe` (`.data`, `reports/`), because a frozen build must use a writable project root.
- Startup measured at about **15.6 s** in the final test with `.venv` hidden; onefile extraction varied between roughly 15 and 48 s depending on temp extraction/antivirus. This is the main tradeoff versus a folder build.
- An `--onedir` build (about 256 MB folder, not a single exe) started in about **1.3 s** in the same test. If startup time matters more than a single file, that folder is the faster option.
- It opens the default browser; it is not a native desktop window.

Options:

```bat
DQT_Portable.exe --check
DQT_Portable.exe --no-browser --port 8775
```

`--check` verifies that the build is frozen and prints the runtime/project/data paths. `--no-browser` is useful for testing; `--port` fixes the local port.

Rebuild:

```bat
uv pip install --python .venv\Scripts\python.exe pyinstaller
build_portable.bat
```

`build_portable.bat` runs PyInstaller with the required Streamlit/data collections, copies `dist\DQT_Portable.exe` to the project root, and cleans temporary folders. The final executable was tested with `.venv` hidden: it started, served HTTP 200 on `/_stcore/health` and `/`, and `--check` reported `frozen: True` with the project root next to the exe.

## 10. Example analysis

The repository includes synthetic samples:

- `sample_data/clean_dataset.csv` — expected to score 100 with no findings.
- `sample_data/dirty_dataset.csv` — intentional missing values, duplicates, mixed types, ambiguous dates, spacing/case issues and a constant column.
- `sample_data/mixed_dataset.xlsx` — sheets `Ventas` (clean), `Clientes` (dirty) and `Notas` (constant/notes).

Run the dirty sample and inspect the generated `reports/dqt_report_dirty_*.html` or `.xlsx`. The sample results are deterministic for the current code and test suite; scores are heuristic and documented as such.

The dashboard also generates synthetic demo datasets: `dirty` (12 rows × 9 columns, with intentional missing values, duplicates, invalid amounts, ambiguous dates, spacing/case issues and a constant column) and `clean` (12 rows × 8 columns, expected 100/0). Use **Datos de prueba** in the sidebar to load and analyze one without uploading, or download it as CSV/XLSX. The dirty demo is useful to see every rule family; the clean demo shows a 100/100 result.

## 11. Tests

```bat
python -m pytest -q
```

The suite covers CSV encodings/delimiters/empty files/size limits, XLSX sheets/unnamed columns/empty sheets/invalid files, profiling, missing values, exact/partial duplicates, data types/ambiguous dates, formatting/constant columns, score math and non-double-counting, HTML/Excel exports, formula protection, source immutability, large input within limits, history metadata-only behavior, the synthetic samples, the dashboard `AppTest` (including the demo dirty/clean flow, incident filters, Data Profiling navigation/column selection and page-navigation behavior), the starter launcher in source mode, and the portable entry `--check`.

At the time of writing, the suite passes locally (89 tests). Test expectations are defined from intended behavior, not by replaying implementation details.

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
- Demo datasets are synthetic; the dirty demo intentionally contains defects, and the clean demo is a reference, not real business data.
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
cd C:\Users\Zhafx\Desktop\DataQualityToolkit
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

En el panel izquierdo, el expandible **Datos de prueba** incluye dos datasets sintéticos: `sucio` (12×9, con valores faltantes, duplicados, tipos inválidos, fechas ambiguas, espacios/mayúsculas y una columna constante) y `limpio` (12×8, espera 100/0). Usa **Cargar y analizar datos de prueba** para explorar la app sin subir nada, o **Descargar CSV/XLSX** para obtener el archivo y subirlo después. Los datos son sintéticos y no contienen información real.

**Ejecutar por línea de comandos:**

```bat
python main.py sample_data\dirty_dataset.csv --format both --out reports
```

**Inicio con doble clic:** doble clic en `IniciarDQT.exe` desde la raiz del proyecto. Verifica el entorno, elige un puerto libre, inicia Streamlit en `127.0.0.1`, abre el navegador y deja la consola abierta; cierra la ventana para detenerlo. Es un iniciador, no un .exe independiente: mantener junto `app.py` y `.venv`. Opciones: `--check`, `--no-browser`, `--port`. Para reconstruirlo: `uv pip install --python .venv\Scripts\python.exe pyinstaller` y `build_exe.bat`.

**Versión portable:** `DQT_Portable.exe` es un único .exe con Python y Streamlit embebidos; no necesita `.venv` ni las carpetas fuente. Pesa unos 102 MB y guarda reportes/historial junto a él. El arranque medido fue de ~15.6 s en la prueba final, con variación de ~15-48 s según extracción temporal/antivirus; una build `--onedir` (carpeta de ~256 MB) arranca en ~1.3 s, pero no es un único .exe. Opciones: `--check`, `--no-browser`, `--port`. Para reconstruirlo: `uv pip install --python .venv\Scripts\python.exe pyinstaller` y `build_portable.bat`. Abre el navegador por defecto; no es una ventana nativa.

**Tests:**

```bat
python -m pytest -q
```

**Privacidad:** todo el procesamiento es local. No hay telemetría ni llamadas de red. El historial SQLite guarda solo metadatos (fecha, nombre, filas, columnas, puntuación y cantidad de incidencias), nunca datos ni muestras. Los reportes no muestran valores reales de celdas por defecto. Los archivos de entrada no se modifican.

**Puntuación:** es heurística (`Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)`) y sirve para triage, no como certificación. Revisa las incidencias y el contexto de negocio.

**Prohibido en este proyecto:** publicar en GitHub, hacer push/releases, contactar clientes o enviar datos a servicios externos. Esas acciones requieren autorización explícita del propietario.