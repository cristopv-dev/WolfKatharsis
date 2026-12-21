# Architecture — Data Quality Toolkit

## 1. Purpose and scope

DQT is a local, modular engine for profiling CSV/XLSX data and running explainable quality checks. It provides two interfaces (Streamlit and CLI) over the same engine. The engine has no dependency on Streamlit and no network/telemetry behavior.

In scope:

- CSV and XLSX ingestion, encoding/delimiter detection, sheet selection.
- Column profiling with type-appropriate statistics.
- Independent, reusable rules with structured findings and masks.
- A documented heuristic score.
- HTML and Excel reports.
- Optional local SQLite metadata history.

Out of scope: automatic correction/imputation, cloud services, paid APIs, arbitrary file formats, Excel macros, and modifying source files.

## 2. Design principles

1. **Engine independent of interface.** `dqt.application.analyze` works without Streamlit.
2. **Explicit and explainable.** Every finding has a code, rule, category, column, severity, affected count, description, explanation and recommendation.
3. **No silent data changes.** Inputs are read-only; DQT reports and recommends.
4. **No double counting.** Rule results carry masks; the score unions masks per category.
5. **Privacy by default.** Local processing, no telemetry, no cell values in reports, metadata-only history.
6. **Small, testable units.** Rules and readers are pure functions over a DataFrame/bytes, with pytest coverage.

## 3. Repository layout

```
app.py                         Streamlit entry point
main.py                        CLI entry point
src/dqt/config.py              constants, limits, weights, AnalysisConfig
src/dqt/demo_data.py            synthetic clean/dirty datasets, CSV/XLSX bytes
src/dqt/errors.py              domain exceptions
src/dqt/models.py              Severity, ColumnProfile, Finding, QualityComponents, QualityResult, Dataset
src/dqt/quality.py             score calculation from RuleOutcome
src/dqt/application/analyze.py read_source -> analyze_dataset -> QualityResult
src/dqt/ingestion/             CSV reader, XLSX reader, column-name normalization, dispatcher
src/dqt/profiling/             missing mask, type inference, column/dataframe profiling
src/dqt/rules/                 rule base, individual rules, engine/mask union
src/dqt/reporting/             report data, HTML exporter, Excel exporter
src/dqt/storage/history.py     SQLite metadata store
tests/                         unit/integration/sample tests
sample_data/                   synthetic CSV/XLSX fixtures
docs/                          architecture, rules, limitations, stage-0 audit
reports/                       generated reports (gitignored except .gitkeep)
```

### Justified additions to the initial structure

- `models.py`: shared dataclasses avoid circular imports between profiling, rules and reporting.
- `quality.py`: keeps the formula/weights in one testable place.
- `rules/engine.py`: centralizes mask union, exact-duplicate scoring mask and stable finding order.
- `rules/constant_columns.py`: implements rule E as a separate reusable rule.
- `ingestion/names.py`: centralizes blank/unnamed/duplicate column normalization for CSV and XLSX.
- `demo_data.py`: keeps synthetic demo fixtures in code so the portable build does not depend on `sample_data/`.
- Package `__init__` exports: stable public imports.

## 4. Execution flow

```
source (path/bytes)
  -> read_table (format/sheet/size validation)
  -> Dataset (DataFrame + provenance)
  -> analyze_dataset
       -> profile_dataframe (ColumnProfile per column)
       -> run_rules (RuleOutcome: findings + masks)
       -> compute_quality_components (N, D, T, C, score)
  -> QualityResult
  -> UI / CLI / exporters / optional history
```

`analyze_source` handles path/bytes and resolves the format from the extension or explicit `source_type`. The CLI/app pass bytes or a path; the original file is never opened for writing.

## 5. Ingestion

### CSV

- Raw bytes are checked for emptiness and size.
- Decoding tries UTF-8 BOM, UTF-8, Windows-1252, Latin-1 (last-resort replacement).
- Delimiter candidates: comma, semicolon, tab, pipe. `csv.Sniffer` is used first; a line-count fallback handles ambiguous samples.
- Reading uses `dtype=str`, `keep_default_na=False`, `na_values=[""]` so empty fields become null but tokens like `NA` are not silently guessed as missing.
- Column names are stripped; blank/`Unnamed: N` become `Column_<position>`; duplicates get a numeric suffix.

### XLSX

- OpenPyXL is opened read-only with `data_only=True` for cached values.
- Sheet names are listed without loading all cells.
- A selected sheet is matched exactly, then case-insensitively; missing sheets raise `SheetNotFoundError` with available names.
- The sheet is read with Pandas/openpyxl; column normalization applies as above.
- Empty sheets/header-only sheets raise `EmptyDatasetError`.

### Limits and errors

- `MAX_FILE_BYTES` (default 50 MiB, `DQT_MAX_FILE_MB`) and `MAX_ROWS` (1,000,000) are centralized in `config.py`.
- Domain errors (`EmptyDatasetError`, `FileTooLargeError`, `ReadFileError`, `SheetNotFoundError`, `UnsupportedFormatError`) are caught by the UI/CLI and shown as controlled messages.

## 6. Profiling

`missing_mask` treats nulls, empty strings and whitespace-only strings as missing. `infer_type` returns `empty`, `boolean`, `numeric`, `datetime` or `text`:

- Numeric values include plain numeric strings, but not strings with leading zeros (preserves identifiers).
- Boolean-like values (`true/false/yes/no/y/n`) are detected before numeric.
- Datetime inference requires every non-missing value to be date-like and parseable with `format="mixed"`.

`ColumnProfile` includes inferred type, row count, missing count/percent, unique count, cardinality (unique count / row count), min/max (numeric/datetime), numeric mean/median/std/Q1/Q3, exploratory IQR outlier count, and text min/max length. Inappropriate statistics are left null (e.g., no mean for text, no lengths for numeric).

`profiling/details.py` derives aggregation-ready `ColumnDetail` objects: numeric histograms, top categorical frequencies plus an "Otros" bucket, monthly date periods, invalid/ambiguous date counts, and per-column finding counts. These are aggregates only; the result never stores original cell values or row samples.

Cardinality is explicitly `unique_count / row_count`, so missing values reduce it; `unique_count` remains the absolute distinct count.

## 7. Rules and masks

Every rule implements `Rule.check(frame) -> list[RuleFinding]`. A `RuleFinding` carries a `Finding` plus optional:

- `cell_mask`: DataFrame of affected cells.
- `row_mask`: Series of affected rows.

`rules/engine.py` runs the default rules, unions cell masks by category (`data_type` -> invalid-type mask, `consistency` -> consistency mask), and records the exact-duplicate row mask. It sorts findings by severity, code and column.

Category semantics:

- **Missing:** N = missing cells / total cells. Missing whitespace is not also counted as format.
- **Duplicates:** D = extra duplicate rows / total rows. Only `DUPLICATES_EXACT` contributes; possible key hypotheses are informational and not scored.
- **Invalid type:** T = invalid cells / total cells. Missing cells are excluded from invalid-type masks.
- **Consistency:** C = format-affected cells / total cells. Masks are unioned so a cell with multiple format issues is counted once.

Constant columns are reported but do not affect the score.

### Rules

See `quality_rules.md` for the full table, logic, severity and score impact. Summary:

- `MISSING_VALUES`: per column; high ≥50%, medium ≥10%, low otherwise.
- `DUPLICATES_EXACT`: full-row duplicates, extras only.
- `POSSIBLE_DUPLICATE_KEY`: candidate columns with ≤10% missing and ≥50% uniqueness (top 5), singles/pairs, top 8 by extras then key size; low; not scored.
- `INVALID_DATA_TYPE`: clear majority type with invalid values; high.
- `MIXED_DATA_TYPE`: Python mixed types or mixed groups; medium.
- `AMBIGUOUS_DATE_FORMAT` / `INCONSISTENT_DATE_FORMAT`: ambiguous slash dates or mixed patterns; medium.
- `FORMAT_INCONSISTENCIES`: whitespace, case variants, mixed numeric formats; low/medium.
- `CONSTANT_COLUMN`: one non-null distinct value; info.

## 8. Score

`quality.compute_quality_components` uses:

```
N = missing_cells / (rows * columns)
D = duplicate_extra_rows / rows
T = invalid_type_cells / (rows * columns)
C = consistency_cells / (rows * columns)

Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)
```

All components are clamped to [0, 1], and Q is clamped to [0, 100]. The formula is documented as heuristic triage, not certification.

Score bands: ≥90 excellent, ≥75 good, ≥60 fair, ≥40 poor, below 40 critical. These labels are communicative.

## 9. Reporting and export

- `report_builder.py` builds dataframes/counts without mutating the result.
- `html_exporter.py` produces a standalone HTML document with embedded CSS/JS, no external requests. It includes summary, score/formula, profile table and filterable issue cards. All dynamic text is HTML-escaped. It does not include cell values.
- `excel_exporter.py` writes three sheets (`Resumen`, `Perfilado`, `Incidencias`) via openpyxl. Text values/headers starting with `= + - @ tab CR` are prefixed with an apostrophe to reduce formula injection. Numeric negatives are not strings and are not prefixed.
- Export paths are timestamped and new; the CLI/UI can choose an output directory. Input files are never overwritten.

## 10. History

`storage/history.py` uses SQLite with an `analyses` table containing id, timestamp, file name, source type, sheet, rows, columns, score and issue count. It does not store rows, values, samples or queries. The UI/CLI treat history errors as warnings; analysis continues. Records can be listed and deleted.

## 11. Security and privacy controls

- No network calls, telemetry, credentials or paid services in the application.
- Streamlit usage stats disabled via `.streamlit/config.toml`.
- Inputs read-only; exports written separately with timestamped names.
- Reports escape HTML and omit cell values by design.
- Excel formula-like text is prefixed.
- File/row limits and controlled exceptions reduce accidental resource exhaustion.
- Synthetic samples/tests only.

These are safeguards, not a substitute for organizational policy or code review.

## 12. Testing strategy

- Unit tests per reader/rule/profiler/export with independently expected values.
- Integration tests: CSV/XLSX ingestion, analysis, exports, source hash immutability, large input, empty/invalid files.
- Score tests for formula/denominators and non-double-counting (missing whitespace vs format).
- History tests for metadata-only schema and record/delete behavior.
- Sample tests for the bundled synthetic datasets.
- Streamlit `AppTest` smoke test for the dashboard flow (upload, run, metrics, tables).
- Synthetic demo-data tests for clean/dirty datasets, issue categories, Excel roundtrip and the dashboard demo buttons.

Run: `python -m pytest -q`.

## 13. Extension points

- Add a rule: subclass `Rule`, implement `check`, return `RuleFinding` with masks, and add it to `rules/engine.py::DEFAULT_RULES`. Add a test with expected counts/severity.
- Add an input format: implement a reader returning `Dataset`, dispatch it in `ingestion/__init__.py`, and document the format/limit. The current spec intentionally restricts CSV/XLSX.
- Add an export: build a dataframe/string from `QualityResult` and write it without touching inputs.
- Add expected-type metadata later: extend `Dataset`/`AnalysisConfig` and pass it into rules; keep inference as the default.

## 14. Known constraints

- XLSX only, no legacy `.xls`/macros/password-protected workbooks.
- Default 50 MiB / 1,000,000-row caps.
- Pattern-based inference and date ambiguity need human review.
- Possible duplicate keys are hypotheses and not scored.
- Reports omit cell values; history stores metadata only.
- No distributed/cluster processing or streaming for very large inputs.

## 15. Starter executable

`IniciarDQT.py` / `IniciarDQT.exe` is a small PyInstaller launcher, not a bundled application. It verifies the project virtualenv, starts Streamlit on a free localhost port, waits for `/_stcore/health`, opens the default browser, and terminates the child server when the launcher exits. Keep the exe with `app.py` and `.venv`. Rebuild with `build_exe.bat` after installing PyInstaller. The launcher was verified with `--check` and by starting the real server and receiving HTTP 200 on the health endpoint and index. Actual default-browser launching was not manually verified in this environment.

## 16. Portable single executable

`DQT_Portable.exe` is a PyInstaller onefile build containing the Python runtime, Streamlit, the engine and `app.py`. It was tested with `.venv` hidden: it started, served HTTP 200 on `/_stcore/health` and `/`, and `--check` reported `frozen: True` with the project root next to the exe. Reports/history are written next to the exe.

The build is about 102 MB. Final startup measured about 15.6 s; earlier runs took 39-48 s because onefile extracts the bundle to temp and antivirus can scan the files. An `--onedir` build (about 256 MB folder, not a single exe) started in about 1.3 s. The portable build opens the default browser and is not a native desktop window. Rebuild with `build_portable.bat`.