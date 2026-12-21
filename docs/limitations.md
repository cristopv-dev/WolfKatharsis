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

22. Reports do not show real cell values by design; investigation requires the source file.
23. HTML reports are standalone but static; filters run in the browser and do not contact a server.
24. Excel exports prefix text starting with `= + - @ tab CR` with an apostrophe. This is defense-in-depth, not a guarantee against every Excel/integration risk.
25. History stores metadata only (timestamp, file name, source type, sheet, dimensions, score, issue count). It cannot reconstruct values or support data-level queries.
26. History is local SQLite; if it is unavailable/unwritable, analysis continues with a warning.
27. Report filenames include timestamps; repeated exports create new files rather than overwriting prior reports.

## Operational

28. The dashboard is local and single-user-oriented; authentication/authorization is not included.
29. Streamlit usage statistics are disabled via config, but the hosting/runtime environment may have its own logging; review deployment settings.
30. The toolkit is not a substitute for data governance, access control, backups or business validation.
31. No external data sharing, paid APIs or credential-based services are used by design; adding any would require a security/privacy review.
32. `IniciarDQT.exe` is a launcher for the project, not a standalone bundled application. It requires the project folder and `.venv`; if moved alone it reports a clear error instead of running.
33. `DQT_Portable.exe` is a onefile build of about 102 MB. Startup is slower because PyInstaller extracts the bundle to temp; measured about 15.6 s in the final run and 39-48 s in earlier runs. An `--onedir` folder build starts faster but is not a single exe.
34. `DQT_Portable.exe` opens the default browser and is not a native desktop window. It must be placed in a writable folder because it writes `.data` and `reports/` next to the exe.
35. Demo datasets are synthetic and generated in memory. The dirty demo intentionally contains defects to illustrate rules; it is not real business data, and the clean demo is only a reference.