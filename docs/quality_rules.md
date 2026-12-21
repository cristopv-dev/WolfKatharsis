# Quality rules and score documentation

## 1. Heuristic score

```
Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)
```

| Component | Meaning | Denominator |
|---|---|---|
| N | proportion of missing values | total cells (rows × columns) |
| D | proportion of duplicate rows | total rows (extra rows only) |
| T | proportion of values with invalid types | total cells |
| C | proportion of values affected by format inconsistencies | total cells |

Components are clamped to [0, 1]. Q is clamped to [0, 100]. Each category uses a disjoint mask, so a cell/row is not counted twice within that category. Possible duplicate keys are not included in D.

Score bands (communicative):

| Band | Score | Label |
|---|---|---|
| excellent | 90–100 | Excelente |
| good | 75–89.99 | Bueno |
| fair | 60–74.99 | Regular |
| poor | 40–59.99 | Deficiente |
| critical | 0–39.99 | Crítico |

This is a triage heuristic, not a certification or a guarantee of fitness for a specific use.

## 2. Severity definitions

- **high:** likely material issue (e.g., ≥50% missing in a column, invalid values in an otherwise typed column).
- **medium:** notable issue needing review (duplicates, mixed types, date ambiguity, ≥10% missing).
- **low:** localized/consistency issue (spaces, case variants, a few numeric-format variants).
- **info:** informational (constant columns).

Severity can be rule-specific (missing uses thresholds); the table below notes the main behavior.

## 3. Rules

### MISSING_VALUES — Valores faltantes (missing)

- **Scope:** per column.
- **Detection:** nulls, empty strings, whitespace-only strings (`missing_mask`).
- **Affected count:** number of missing cells in the column.
- **Severity:** high ≥50% of rows, medium ≥10%, low otherwise.
- **Score:** contributes to N.
- **Notes:** empty/whitespace-only values are not also counted in C. Tokens such as `NA` are not automatically treated as missing unless they are empty/null in the source.

### DUPLICATES_EXACT — Registros duplicados exactos (duplicates)

- **Scope:** whole dataset, all columns.
- **Detection:** `DataFrame.duplicated(keep="first")`.
- **Affected count:** extra rows beyond the first in each duplicate group.
- **Severity:** medium.
- **Score:** contributes to D (extra rows / total rows).
- **Notes:** the first occurrence is not counted. NaN values are treated as equal by pandas duplication semantics.

### POSSIBLE_DUPLICATE_KEY — Posibles claves duplicadas (duplicates)

- **Scope:** candidate columns and pairs.
- **Candidate columns:** ≤10% missing and uniqueness ratio ≥0.50; top 5 by uniqueness/name.
- **Detection:** duplicates on single columns and pairs among candidates.
- **Affected count:** extra rows on that key combination.
- **Severity:** low.
- **Score:** not included (hypothesis, not confirmed duplicate).
- **Notes:** results are limited to the top 8 by extra rows, then key size, then columns. A pair is more informative than a single low-cardinality column. Always validate with business logic.

### INVALID_DATA_TYPE — Valores incompatibles con el tipo esperado (data_type)

- **Scope:** per column.
- **Detection:** a clear expected type (numeric/datetime) with values that do not conform; or a text column with ≥80% numeric/date-like values and at least one non-conforming value.
- **Affected count:** nonconforming non-missing cells.
- **Severity:** high.
- **Score:** contributes to T.
- **Notes:** missing cells are excluded. Leading-zero strings are treated as text, not numeric.

### MIXED_DATA_TYPE — Tipos mezclados (data_type)

- **Scope:** per column.
- **Detection:** Python-level mixed types (e.g., numbers and strings), or mixed numeric/date-like groups with a meaningful minority (thresholds: ≥20% share and either ≥50% majority or ≥2 values per group).
- **Affected count:** cells not conforming to the dominant expected type (or the minority group, depending on the rule branch).
- **Severity:** medium.
- **Score:** contributes to T.
- **Notes:** a column with a few numeric-looking identifiers and many text values may still be text; leading zeros are not numeric.

### AMBIGUOUS_DATE_FORMAT — Fechas ambiguas (data_type)

- **Scope:** per column.
- **Detection:** date-like values in `DD/MM/YYYY` or `MM/DD/YYYY` form where both components are ≤12, making day/month order unresolvable.
- **Affected count:** date-like cells in the column (when the column is otherwise a date column).
- **Severity:** medium.
- **Score:** contributes to T.
- **Notes:** business context is required to resolve day/month order.

### INCONSISTENT_DATE_FORMAT — Formatos de fecha heterogéneos (data_type)

- **Scope:** per column.
- **Detection:** date-like values using different patterns (e.g., `YYYY-MM-DD` vs `DD/MM/YYYY`).
- **Affected count:** date-like cells in the column.
- **Severity:** medium.
- **Score:** contributes to T.
- **Notes:** standardize one explicit format (preferably ISO 8601) after confirming semantics.

### FORMAT_INCONSISTENCIES — Consistencia de formato (consistency)

- **Scope:** per column.
- **Detection:** leading/trailing whitespace; case variants of the same trimmed value; numeric values with formatting (`1,234`, currency, percent, parentheses) mixed with plain numeric values.
- **Affected count:** union of affected cells (a cell with multiple issues counts once).
- **Severity:** low; medium when numeric-format heterogeneity is present.
- **Score:** contributes to C.
- **Notes:** missing/whitespace-only values are already in N and are excluded here. Standardization should happen in the source with validation.

### CONSTANT_COLUMN — Columnas constantes (constant)

- **Scope:** per column.
- **Detection:** one distinct non-missing value.
- **Affected count:** non-missing rows (all rows carrying the constant value).
- **Severity:** info.
- **Score:** not included.
- **Notes:** confirm whether the column is relevant; consider removing it from analysis, not editing the source.

## 4. Non-double-counting rules

- Missing mask is computed once and used by N and by the missing rule.
- Whitespace-only values are missing; they are excluded from consistency masks.
- Invalid-type masks exclude missing cells.
- Exact duplicate score uses only extra rows, not all rows in groups.
- Possible key findings do not feed D.
- Consistency masks are unioned, so multiple format issues in one cell count once in C.
- N/T/C use cells; D uses rows. This mixed denominator is intentional and documented.

## 5. Examples

For a 3×2 frame:

```
a: 1, 1, 1
b: None, x, x
```

- Missing cells: 1 of 6 -> N = 1/6.
- Extra duplicate rows: 1 of 3 -> D = 1/3.
- Q = 100 × (1 − 0.4×(1/6) − 0.3×(1/3)) ≈ 83.33.
- The missing cell is not counted as inconsistent format.

## 6. Extending the rules

1. Subclass `dqt.rules.base.Rule`; set `code`, `name`, `category`, `severity`.
2. Implement `check(frame) -> list[RuleFinding]`.
3. Attach `cell_mask` and/or `row_mask` so the score can compute exact denominators.
4. Add the instance to `DEFAULT_RULES` in `rules/engine.py`.
5. Add a pytest case with independent expected counts/severity and, if scored, a score assertion.

Keep rules side-effect-free: do not modify the input DataFrame.