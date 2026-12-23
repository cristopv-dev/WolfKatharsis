# Design system — Data Quality Toolkit

This note records the visual direction taken from the approved Google Stitch
screens and how it is implemented in the existing Streamlit app. The layouts
remain functional prototypes: every number comes from the analysis or history
engine, not from the sample values in the design mockups.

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

## 2. Shared components

`src/dqt/ui/theme.py` provides:

- `inject_css()` — tokens, page header, KPI cards, badges, progress/severity
  bars, empty states, sidebar/component overrides.
- `page_header()` — eyebrow, page title, subtitle, optional context and status
  badge.
- `kpi_card()` / `kpi_grid()` — five/six-card KPI rows with icon and note.
- `badge()` — neutral, good, warning, bad and info pills.
- `empty_state()` / `note()` / `section_title()` — consistent messaging.
- `severity_bar()` — real severity counts from the filtered view.

`src/dqt/ui/components.py` keeps `downloads()` and the legacy placeholder, and
now reuses the theme KPI/header behavior.

## 3. Screen mapping

| Stitch screen | Streamlit implementation |
|---|---|
| Dashboard | Executive banner, five real KPIs, quality distribution from components, severity/category/missing/type charts, component table, history trend for the same file/sheet, recent analyses table. |
| Analizar datos | Drag-and-drop presentation, file/sheet metadata, Excel sheet selector, header-row note, run action, status/progress, summary KPIs, column-level preview metadata (no cell values), incidents and report exports. |
| Data Profiling | Six-column summary, filterable/sortable table with the design columns, per-column detail, numeric histogram/categorical frequencies/temporal distribution, incident assignments. |
| Incidencias | Five real KPIs, severity distribution bar, category/column charts, filtered table, master-detail panel, reviewed state and the explicit “reviewed ≠ corrected” note. |
| Historial | Local/SQLite KPIs, recent/analyses table, comparison with scope validation and component deltas, evolution by file/sheet, delete with confirmation. |
| Reportes | Executive/technical preview, score/issue/profile summaries, section checkboxes, disabled sample annex, HTML/Excel downloads. |
| Configuración | Active rules, reference thresholds, session preferences and local storage/limits. |

## 4. Data and privacy rules

- Dashboard/analyzer/history/report screens only use the current `QualityResult`
  or aggregate history metadata. They do not re-read or re-upload source files.
- `Reportes` exports metadata, profiles and aggregated findings; the sample
  annex is disabled because original data is never exported.
- `Configuración` saves preferences only in `st.session_state`; it does not
  change engine rules, thresholds or scores and does not write a new config
  file. This is intentionally visible in the UI.
- `Historial` continues to store metadata, content hash, component aggregates
  and finding fingerprints without row indices or cell values.

## 5. Known limitations

- The Stitch mockups use illustrative sample values (42 incidents, 88.4%, etc.);
  the app shows the actual analysis values and adapts empty states when data is
  missing.
- The design’s drag-and-drop is represented by Streamlit’s file uploader; the
  actual upload and processing path remains the existing engine.
- Excel header-row selection from the mockup is not yet configurable; the UI
  states that row 1 is automatic.
- Config thresholds are reference/UX values; engine severity is driven by the
  rules until a future configuration layer is introduced.
- The portable build must be rebuilt after UI changes to include this design
  system.