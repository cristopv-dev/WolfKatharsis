# Architecture — Data Quality Toolkit

## 1. Purpose and scope

DQT is a local, modular engine for profiling CSV/XLSX data and running explainable quality checks. It provides two interfaces (Streamlit and CLI) over the same engine. The engine has no dependency on Streamlit and no network/telemetry behavior.

In scope:

- CSV and XLSX ingestion, encoding/delimiter detection, sheet selection.
- Column profiling with type-appropriate statistics.
- Independent, reusable rules with structured findings and masks.
- A documented heuristic score.
- HTML and Excel reports.
- Optional local SQLite metadata and aggregated findings history with comparisons and evolution.

Out of scope: automatic correction/imputation, cloud services, paid APIs, arbitrary file formats, Excel macros, and modifying source files.

## 2. Design principles

1. **Engine independent of interface.** `dqt.application.analyze` works without Streamlit.
2. **Explicit and explainable.** Every finding has a code, rule, category, column, severity, affected count, description, explanation and recommendation.
3. **No silent data changes.** Inputs are read-only; DQT reports and recommends.
4. **No double counting.** Rule results carry masks; the score unions masks per category.
5. **Privacy by default.** Local processing, no telemetry, no cell values in reports; history stores metadata and aggregates only, plus an additive retention setting. HTML, Excel and Data Profiling mask `min`/`max` for datasets below 10 rows.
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
src/dqt/ingestion/             CSV reader, XLSX reader, column-name normalization, structure inspection, dispatcher
src/dqt/profiling/             missing mask, type inference, column/dataframe profiling, extended diagnostics
src/dqt/contracts/             declarative rules and non-mutating validation
src/dqt/operations/             operation/parameter specs, catalog, deterministic text/type operations
src/dqt/pipeline/               plans, approval, copy-only execution, post-validation, audit hooks
src/dqt/preview/                non-mutating plan simulation, counts and bounded examples
src/dqt/audit/                  metadata-only audit records and optional separate SQLite store
src/dqt/rules/                 rule base, individual rules, engine/mask union
src/dqt/reporting/             report data, HTML exporter, Excel exporter
src/dqt/history/comparison.py  comparison scope, dimensions, incident sets
src/dqt/storage/history.py     SQLite metadata and aggregated findings store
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
- `ingestion/structure.py`: reads XLSX structural metadata (merged cells, possible title rows, blank/duplicate headers, separator rows) in a separate normal workbook pass, leaving the data read on the existing read-only path.
- `profiling/diagnostics.py`: builds aggregate missing patterns, Unicode/whitespace/NFKC counts, MAD and candidate correlations/functional dependencies without touching the frame or storing cell values.
- `contracts/`: explicit user-supplied rules validated after analysis; validation is non-mutating and excluded from the Quality Score.
- `operations/`, `pipeline/`, `preview/` and `audit/`: deterministic operation catalog, declarative plans with explicit approval, copy-only execution/post-validation, non-mutating previews, and metadata-only audit records.
- `demo_data.py`: keeps synthetic demo fixtures in code so the portable build does not depend on `sample_data/`.
- Package `__init__` exports: stable public imports.

## 4. Execution flow

```
source (path/bytes)
  -> read_table (format/sheet/size validation)
  -> Dataset (DataFrame + provenance)
  -> analyze_dataset
       -> profile_dataframe (ColumnProfile per column, including MAD)
       -> run_rules (RuleOutcome: findings + masks)
       -> compute_quality_components (N, D, T, C, score)
       -> build_data_diagnostics (aggregates only)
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

- `incidents/logic.py` adds stable incident IDs derived from engine findings, filter/sort helpers, pending/reviewed state helpers and aggregate statistics. State is held in Streamlit Session State for the current analysis and resets when a new result timestamp is loaded; it is not a database schema change. The UI only reads engine findings and, when present, the engine's row indices; it never reconstructs row values or modifies source data.
- `history/comparison.py` decides whether two analyses may be compared, computes dimension deltas and classifies findings as new, resolved or persistent using fingerprints independent of row positions. `storage/history.py` persists aggregated findings and component values; original data, cell values and row indices are never stored.

Cardinality is explicitly `unique_count / row_count`, so missing values reduce it; `unique_count` remains the absolute distinct count.

### 6.1 Extended diagnostics and contracts (Fase 7.1)

`profiling/diagnostics.py` adds non-destructive aggregates:

- `MissingPatternSummary`: complete rows, rows with any/all missing, columns always empty, and the top missing-column combinations. It never stores cell values.
- `UnicodeProfile`: per-column counts of leading/trailing whitespace, repeated whitespace, non-breaking spaces, format/invisible characters, control characters and cells that would change under NFKC. It does not normalize the data.
- `ColumnProfile.mad` / `mad_outlier_count`: median absolute deviation and a modified-z outlier count (`0.6745 × (x − median) / MAD > 3.5`) for numeric columns. This is exploratory and separate from the IQR count.
- `DependencyDiagnostics`: up to ten strong absolute Pearson correlations (`|r| ≥ 0.9`) and up to ten candidate functional dependencies (determinant → dependent, zero violations, capped search). Correlations are not causation; dependencies are hypotheses, not proof of keys.
- `ingestion/structure.py` / `ExcelStructure`: XLSX merged-cell count/ranges, possible leading title rows, blank/duplicate headers, separator rows and possible multiple tables. The data read remains on the read-only path; structure inspection uses a separate normal workbook and is non-fatal.

`contracts/` implements declarative JSON rules: `not_null`, `unique`, `min`, `max`, `allowed_values`, `regex` and `type` (`numeric`, `datetime`, `boolean`, `text`). `validate_contract` returns violations with counts, rule metadata and recommendations. It never mutates the DataFrame and does not contribute to `QualityComponents` or the score; the Contracts page validates the current in-memory frame only.

The `Data Profiling` page renders the extended aggregates below the column table. The new **Contratos** section validates a user-supplied JSON contract. Both paths are covered by unit and `AppTest` tests.

### 6.2 Transformation plans, preview and copy-only execution (Fase 7.2)

`operations/` defines deterministic operation specs with identifiers, parameter schemas, risk, reversibility and recovery text. The initial catalog is `trim_whitespace`, `normalize_whitespace`, `normalize_unicode` (NFKC/NFC/NFD), `normalize_columns` (optional column subset, Unicode form, lowercase, deterministic collision suffixes) and `convert_types` (numeric/datetime/boolean/text with optional datetime format and explicit boolean value maps). Conversion is all-or-nothing: any non-missing failure raises before returning a result.

`pipeline/plan.py` builds declarative plans (`Plan` with ordered `OperationStep`s and a content hash), validates parameters/columns against a concrete frame, tracks draft/applied/cancelled status, and requires an `Approval` bound to the exact plan ID and content hash. `pipeline/engine.py` applies operations to a deep copy only after approval; it never mutates the source frame or writes input files. It runs post-validation (row/column counts, no duplicate columns, no missing-count change), records a metadata-only audit entry on success or failure, and raises an execution error without returning a partial result. The audit store keeps operation metadata and aggregate counts, never cell values, samples or dataset content; it can be in-memory or a separate SQLite table (`dqt_audit_events`), leaving the history schema untouched.

`preview/build.py` applies the plan to an internal copy, computes per-operation and aggregate row/cell counts, column changes and bounded before/after examples. It does not mutate the original, generate files or write audit records. The **Transformaciones** page exposes the operation catalog, JSON plan editor, preview, explicit approval and copy-only apply, plus metadata-only audit history.

The suite passes with 201 tests, including P0.1 retention/privacy/report checks.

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

`storage/history.py` uses SQLite with three tables:

- `analyses`: id, timestamp, file name, source type, sheet, rows, columns, score, issue count, SHA-256 content hash, engine version and a JSON object of component values (ratios, penalties and score).
- `analysis_findings`: one row per aggregated finding fingerprint, with code, rule, category, column, severity, affected count and key columns.
- `app_settings`: key/value storage for the retention policy (`30`, `90` or `none`).

The finding fingerprint is based on code, rule, category, column and key columns, not row indices or affected counts. This keeps an issue comparable when its count changes but not when only row positions change. Original data, cell values, row samples and row indices are never stored. Content hashes are used to distinguish the same version, a modified version of the same file/sheet, and unrelated datasets.

Comparisons are allowed only when content hashes are identical, or when the file/sheet and hashes differ (modified version of the same dataset). Different files/sheets with different content are rejected with an explicit reason. If a hash is unavailable, comparisons fall back to file/sheet and say that exact version equality cannot be confirmed.

Evolution is grouped by file/sheet and requires at least two analyses; charts show score and issue counts over time without mixing datasets. Retention (30, 90 or no limit) is stored in `app_settings`; cleanup runs when History, Dashboard recent analyses or Configuration is opened, deletes expired analyses and their findings in one transaction, skips naive/malformed timestamps and is idempotent. The UI deletes one analysis at a time only after an explicit confirmation bound to the selected record in both the sidebar and the Historial page; changing the selection clears the confirmation and deleting resets it. Deletion also removes its aggregated findings. History failures do not stop analysis.

Detailed privacy, metadata classification, retention/report/delete rules and limitations: [`docs/privacy_retention.md`](privacy_retention.md).

## 11. Security and privacy controls

- No network calls, telemetry, credentials or paid services in the application.
- Streamlit usage stats disabled via `.streamlit/config.toml`.
- Inputs read-only; exports written separately with timestamped names.
- Reports escape HTML and omit cell values by design; `min`/`max` are masked for datasets below 10 rows.
- Excel formula-like text is prefixed.
- File/row limits and controlled exceptions reduce accidental resource exhaustion.
- Synthetic samples/tests only.

These are safeguards, not a substitute for organizational policy or code review.

## 12. Testing strategy

- Unit tests per reader/rule/profiler/export with independently expected values.
- Integration tests: CSV/XLSX ingestion, analysis, exports, source hash immutability, large input, empty/invalid files.
- Score tests for formula/denominators and non-double-counting (missing whitespace vs format).
- History tests for metadata-only schema, content hashes, aggregated findings, legacy-schema migration, comparison scope/rejection, new/resolved/persistent sets, dimension deltas, evolution grouping, record deletion, retention 30/90/unlimited, boundary/invalid timestamps, atomic cleanup failure, idempotent runs and persisted settings.
- Sample tests for the bundled synthetic datasets.
- Streamlit `AppTest` smoke test for the dashboard flow (upload, run, metrics, tables), including incident filtering/state persistence, Data Profiling navigation, history list/comparison/evolution, sidebar/page delete confirmation, retention cleanup and configuration retention persistence.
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
- Reports omit cell values; history stores metadata, content hashes and aggregated findings only, never row data.
- Comparisons require the same content hash or the same file/sheet with different content; unrelated datasets are rejected rather than compared as evolution.
- No distributed/cluster processing or streaming for very large inputs.

## 15. Single executable (`DQT.exe`)

`DQT.exe` is the official distribution executable — a PyInstaller onefile build containing the Python runtime, Streamlit, the engine and `app.py`. It replaces the two previous launchers: the lightweight `IniciarDQT.exe` (a starter requiring the project folder and `.venv`) and the earlier portable build (`DQT_Portable.exe`), which are no longer distributed.

It does not need `.venv`, the source folders or a Python installation. Double-click it from anywhere: it starts Streamlit bound to `127.0.0.1` on a free localhost port, waits for `/_stcore/health` (up to 60 s) and only then opens the default browser. Closing the console (or Ctrl+C) stops the server and no background processes remain. Startup was measured at ~16 s (onefile extraction varies ~15-48 s depending on disk/antivirus).

Storage separation (handled by `src/dqt/config.py`):

- **Default (per-user):** data and reports go to `%LOCALAPPDATA%\DQT`.
- **Portable (`--portable`):** data goes to a `.data/` folder next to the executable — the real executable directory, never PyInstaller's temporary `_MEIPASS` extraction directory.
- `DQT_DATA_DIR` / `DQT_REPORTS_DIR` environment variables take precedence when set explicitly; `--portable` overrides them to the executable folder.

Entry point and build:

- `dqt_entry.py` is the single PyInstaller entry point. Modes: `DQT.exe` (UI, per-user), `--portable` (UI, storage next to exe), `--cli [args]` (delegates to the DQT CLI), `--check` (frozen environment and storage diagnostic), `--no-browser`, `--port N`.
- `build_dqt.bat` builds the onefile executable (`--collect-all dqt/pandas/openpyxl/streamlit/altair`, embeds `app.py`), copies `dist\DQT.exe` to the project root, and writes `build_info.txt` (build timestamp + source commit) for traceability.
- Verified by `DQT.exe --check`, real server startup with HTTP 200 on `/_stcore/health`, CLI delegation (`--cli --help`, `--cli analyze`), per-user and portable storage persistence, and clean shutdown with no orphan processes.

## 17. Interface design system

The Stitch-approved screens are implemented through a shared visual layer rather
than per-page CSS:

- `ui/theme.py` contains the palette, typography stack, page header, KPI cards,
  badges, severity bars, empty states and Streamlit component overrides.
- `ui/components.py` retains download/placeholder helpers and now uses the
  theme KPI/header behavior.
- `ui/reports.py` renders the Reportes preview/export workspace.
- `ui/configuration.py` renders the Configuración page; preferences are stored
  only in `st.session_state` and do not change the engine's rules or scores.

The layouts remain functional and desktop-first. All metrics come from the real
`QualityResult` or SQLite aggregates; sample mockup values are not injected.
`Reportes` never exports cell values and disables the sample-annex checkbox.
`Configuración` explicitly identifies its thresholds as reference values and
says the engine does not consume them yet. The design note is in
`docs/design_system.md`.