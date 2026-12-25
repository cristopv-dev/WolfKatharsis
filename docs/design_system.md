# Design system — Data Quality Toolkit

This note records the visual direction taken from the approved Google Stitch
screens and how it is implemented in the current `frontend/` (React + Vite,
TypeScript). Every number in the UI comes from the analysis or history engine,
not from the sample values in the design mockups.

## 1. Visual direction

- **Identity:** restrained navy/blue analytical SaaS, light theme first.
- **Palette:** `#002444` primary, `#1B3A5C` primary container, `#EAF1FF`
  primary soft, neutral backgrounds `#FAF9FC` / `#FFFFFF`, surface low
  `#F4F3F6`, outline variants `#DFE2EB` / `#C3C6CF`.
- **Semantic colors:** success `#166534` / `#DCFCE7`, warning `#92400E` /
  `#FEF3C7`, error `#BA1A1A` / `#FFDAD6`, info `#1D4ED8` / `#DBEAFE`.
- **Typography:** Red Hat Display for display/headlines and Radio Canada Big
  for body/labels, with Red Hat Mono for technical values. The app includes
  font fallbacks when the webfont is unavailable.
- **Shape/spacing:** 8px default radius, 12px cards, 10px KPI cards, generous
  but efficient white space, 1px borders instead of heavy shadows.
- **Density:** desktop-first at 1440px, with compact mobile behavior; tables
  use horizontal scrolling rather than cramped columns.

## 2. Implementation

The design system is implemented in `frontend/src/App.css` and
`frontend/src/index.css`:

- **KPI cards** (`KpiCard`, `KpiGrid`) — five/six-card KPI rows with icon and note.
- **Badges** — neutral, good, warning, bad and info pills.
- **Severity bars** — real severity counts from the filtered view.
- **Empty states** — consistent messaging when data is unavailable.
- **Page headers** — eyebrow, title, subtitle, optional context and status.

`frontend/src/CleaningPanel.tsx` renders the cleaning/plan preview workspace
using the shared KPI and badge components.

## 3. Screen mapping

| Stitch screen | React implementation |
|---|---|
| Dashboard | Executive banner, five real KPIs, quality distribution from components, severity/category/missing/type charts, component table, history trend for the same file/sheet, recent analyses table. |
| Analizar datos | File/sheet metadata, Excel sheet selector, header-row note, run action, status/progress, summary KPIs, column-level preview metadata (no cell values), incidents and report exports. |
| Data Profiling | Six-column summary, filterable/sortable table with the design columns, per-column detail, numeric histogram/categorical frequencies/temporal distribution, incident assignments. |
| Incidencias | Five real KPIs, severity distribution bar, category/column charts, filtered table, master-detail panel, reviewed state and the explicit "reviewed ≠ corrected" note. |
| Historial | Local/SQLite KPIs, recent/analyses table, comparison with scope validation and component deltas, evolution by file/sheet, delete with confirmation. |
| Reportes | Executive/technical preview, score/issue/profile summaries, section checkboxes, disabled sample annex, HTML/Excel downloads. |
| Configuración | Active rules, reference thresholds, session preferences and local storage/limits. |

## 4. Data and privacy rules

- Dashboard/analyzer/history/report screens only use the current `QualityResult`
  or aggregate history metadata. They do not re-read or re-upload source files.
- `Reportes` exports metadata, profiles and aggregated findings; the sample
  annex is disabled because original data is never exported.
- `Configuración` saves preferences only in browser `localStorage`; it does not
  change engine rules, thresholds or scores and does not write a new config
  file. This is intentionally visible in the UI.
- `Historial` continues to store metadata, content hash, component aggregates
  and finding fingerprints without row indices or cell values.

## 5. Known limitations

- The Stitch mockups use illustrative sample values (42 incidents, 88.4%, etc.);
  the app shows the actual analysis values and adapts empty states when data is
  missing.
- The design's drag-and-drop is represented by the React file input; the actual
  upload and processing path remains the existing engine.
- Excel header-row selection from the mockup is not yet configurable; the UI
  states that row 1 is automatic.
- Config thresholds are reference/UX values; engine severity is driven by the
  rules until a future configuration layer is introduced.
