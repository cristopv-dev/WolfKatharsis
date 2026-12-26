# Limitations and known constraints

## Score and interpretation

1. The score is a heuristic triage signal, not a certification or a universal quality standard.
2. Weights (0.4/0.3/0.2/0.1) are policy choices; different business contexts may justify different weights.
3. N/T/C use cell denominators while D uses rows; this is documented but can make scores non-intuitive for very wide/narrow files.
4. Possible duplicate keys are hypotheses and are not scored; a clean score can still contain key ambiguity.
5. Constant columns are informational and do not lower the score.
6. The score does not measure semantic correctness, completeness of business meaning, legality or fitness for a decision.

## Inference and detection

7. Type inference is pattern-based. Identifiers with leading zeros are treated as text; unusual numeric formats may be misclassified.
8. Ambiguous dates (`01/02/2024`) cannot be resolved without business context; the tool flags ambiguity, not the correct interpretation.
9. Date detection is limited to common patterns; non-standard formats may be treated as text.
10. Mixed-type heuristics use thresholds; edge cases (a few numeric values among text, or vice versa) may be flagged or missed.
11. Exact duplicates use pandas duplication semantics across all columns; NaN equality follows pandas behavior.
12. Possible key detection considers only single columns and pairs among up to five candidate columns; larger composite keys may be missed.
13. Format detection covers whitespace, case variants and common numeric formatting; it is not a full grammar/validator for every domain format.
14. Missing detection treats nulls, empty strings and whitespace-only strings as missing; tokens such as `NA` are not automatically treated as missing unless they are null/empty in the source.

## Data and processing

15. Supported formats: CSV and XLSX only. Legacy `.xls`, Excel macros (`.xlsm`), password-protected workbooks and other formats are unsupported.
16. Default limits: 50 MiB per file and 1,000,000 rows; both configurable. Very large/streaming files are out of scope.
17. Processing is in-memory; very large inputs may require more RAM even below the caps.
18. CSV encoding detection is heuristic; malformed encodings may produce replacement characters or parse errors. Delimiter detection can be ambiguous for single-column or quoted files.
19. XLSX reading uses cached values (`data_only=True`); formulas without cached values may appear empty. Macros are not executed.
20. Column names are normalized (blank/`Unnamed` -> `Column_N`, duplicates suffixed); this changes labels but not data values.
21. DQT does not impute, correct, deduplicate or rewrite source data. Reports recommend actions only.

## Reports and history

22. Reports do not show real cell values by design; investigation requires the source file. HTML, Excel and Data Profiling mask `min`/`max` when the dataset has fewer than 10 rows, explaining the protection; `mean`/`median` may still be visible. Reports can include row references and key columns that may enable indirect re-identification in small or singular datasets; hiding `min`/`max` does not make a report anonymous, and the 10-row threshold is exposure reduction, not an anonymization guarantee.
23. HTML reports are standalone but static; filters run in the browser and do not contact a server.
24. Excel exports prefix text starting with `= + - @ tab CR` with an apostrophe. This is defense-in-depth, not a guarantee against every Excel/integration risk.
25. History stores metadata plus aggregate component values and finding fingerprints/factors; it does not store cell values or row indices and cannot reconstruct values or support data-level queries. A separate additive `app_settings` table stores the retention policy (30, 90 or none).
26. History is local SQLite; if it is unavailable/unwritable, analysis continues with a warning.
27. Report filenames include timestamps; repeated exports create new files rather than overwriting prior reports.

## Operational

28. The dashboard is local and single-user-oriented; authentication/authorization is not included.
29. The web frontend (FastAPI) does not collect usage telemetry; the hosting/runtime environment may have its own logging; review deployment settings.
30. The toolkit is not a substitute for data governance, access control, backups or business validation.
31. No external data sharing, paid APIs or credential-based services are used by design; adding any would require a security/privacy review.
32. `DQT.exe` (P0.4.6, not yet published) will be a PyInstaller onefile build embedding Python, FastAPI, the engine and the React frontend. PyInstaller onefile startup is slower than a folder build because the bundle is extracted to a temp directory; the earlier Streamlit-based build measured ~16 s in the final run (39-48 s in earlier runs depending on disk/antivirus). An `--onedir` folder build starts faster but is not a single exe. The current verified delivery is `launch_dqt.py` / `Iniciar_WolfKatharsis.bat` + CLI.
33. By default DQT storage writes to `%LOCALAPPDATA%\DQT` (per-user). With `--portable`, storage is placed in a `.data/` folder next to the executable/launcher; `DQT_DATA_DIR` / `DQT_REPORTS_DIR` take precedence.
34. The web launcher opens the default browser and is not a native desktop window. When `DQT.exe` is published it will be unsigned; Windows SmartScreen may warn on first run ("More info → Run anyway"); closing the console or Ctrl+C stops the server with no background processes left.
35. Demo datasets are synthetic and generated in memory. The dirty demo intentionally contains defects to illustrate rules; it is not real business data, and the clean demo is only a reference.
36. Configuración persists the retention policy locally (30, 90 or none) and most other preferences only in the browser session (localStorage). A persisted 0, negative or unrecognized retention value raises a controlled HistoryError instead of silently becoming another policy; a missing key defaults to 90. It does not change engine rules or apply reference thresholds.
37. The UI states that Excel headers are row 1 (automatic); custom header-row offsets are not configurable.
38. Stitch mockups contain illustrative sample values; the app always uses the current analysis/history and shows empty states when no data exists.
39. MAD and its modified-z outlier count are exploratory; MAD = 0 suppresses the MAD outlier count, and the 3.5 threshold is a convention, not a universal rule.
40. Correlations use pairwise complete numeric values and are capped at the top ten; correlation does not imply causation. Functional-dependency search is capped and heuristic; a candidate is not proof of a key or a business rule.
41. Excel structure detection is heuristic: merged cells, possible title rows, blank/duplicate headers and separator rows are warnings. The reader still assumes header row 1; it does not auto-shift the header or handle multiple tables in one frame.
42. Contracts are user-supplied and do not encode business semantics by themselves. `text` does not reject numeric-looking strings; warnings do not fail validation; only error-severity violations do. Contracts are not written to SQLite or history.
43. Extended diagnostics are computed for the current analysis only and are not stored in history; historical comparisons still use the existing metadata/aggregated findings schema.
44. Unicode diagnostics count and report potential issues; they do not normalize or alter values. NFKC can change visually similar characters and should be reviewed before use.
45. Extended diagnostics add processing time and memory use proportional to the frame; dependency and Excel-structure searches are capped to keep the analysis responsive. Very large files may still need more RAM.
46. Fase 7.2 covers only five deterministic operation families: trim, whitespace normalization, Unicode normalization, column-name normalization and explicit type conversion. There is no fuzzy matching, deduplication, imputation, outlier removal, entity resolution or predictive model, and no automatic cleanup based on heuristics.
47. Preview examples intentionally show cell values for inspection; audit records never do. The preview works on an internal copy and does not write files or audit entries.
48. Type conversion is all-or-nothing: any non-missing failure aborts the plan. Datetime-to-numeric is rejected for timezone-aware datetimes instead of dropping the timezone; naive datetime-to-numeric requires an explicit numeric unit. Without an explicit datetime format, ambiguous day/month-first values are rejected; unambiguous values use mixed parsing. Boolean conversion uses explicit true/false maps or the defaults.
49. `normalize_columns` resolves collisions with deterministic numeric suffixes. Renames can break downstream references or joins; the preview shows old/new names and collisions before apply.
50. The audit store is metadata-only and optional; the UI uses an in-memory store for the session. A separate SQLite database can be supplied with a `dqt_audit_events` table, but the history schema is not modified. Audit records do not contain the full dataset or a restore snapshot.
51. Exporting or overwriting the transformed dataset is out of scope for Fase 7.2. The applied frame remains in session memory only; no download/export or input-file write is provided.
52. Plans are explicit JSON/operations, not recommendations. The UI does not auto-apply a plan and does not persist plans or audit records across server restarts unless an external audit store is configured.
53. Text operations reject categorical columns with a typed error rather than silently converting them. Convert the column to text or use a specific operation; categorical columns not selected remain supported.
54. Datetime-to-numeric is rejected for timezone-aware datetimes; the timezone is not dropped silently. Naive datetime-to-numeric requires an explicit unit.
55. Custom objects without reliable equality/deep-copy semantics are rejected before preview/apply. Objects with stable equality/hash are supported; unsupported cases fail typed instead of producing false validation errors.
56. Fingerprints require deterministic hashing or stable equality/hash for object cells. If no deterministic fingerprint can be computed, preview/apply reject the binding; `repr` with memory identifiers is not used as identity.
73. Retention cleanup runs when History, Dashboard recent analyses or Configuration are opened; it is not a server-side scheduler. With "no limit", records are never removed by age.
74. The retention cutoff is inclusive: a record exactly at the cutoff is considered expired. Naive or malformed timestamps are retained and reported as skipped, never guessed. Persisted values 0 or negative and unrecognized labels raise HistoryError rather than silently changing the policy; a missing key defaults to 90.
75. Retention cleanup is transactional and idempotent; a failure rolls back and leaves existing records intact. The UI reports only counts/policy, not data values.
76. HTML, Excel and Data Profiling mask `min`/`max` for datasets below 10 rows using the same shared helper; `mean`/`median` remain visible. The threshold applies to the dataset, not each column.
77. Deleting history requires an explicit checkbox bound to the currently selected ID, with a disabled button until that confirmation is present, in both the sidebar and the Historial page. Changing the selection clears the confirmation; deleting resets it. Only the selected analysis and its aggregated findings are removed; original files are untouched.
78. Metadata minimization is documentation and schema-additive, not a promise that every metadata field is non-identifying. File names, sheet names, column names and combined aggregates can still be sensitive.
79. P0.1.1 does not add foreign keys, cascades, migrations or automatic repair of inherited orphan findings. Cleanup deletes findings before analyses in one transaction and does not create new orphans, but does not repair pre-existing ones; that improvement is deferred.