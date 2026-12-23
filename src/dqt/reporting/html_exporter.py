"""Self-contained HTML report export.

The report is generated offline: no external fonts, scripts or requests.
Cell values are never included, only metadata and aggregate findings.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from ..config import REPORTS_DIR
from ..models import QualityResult, score_band
from .report_builder import (
    build_report,
    min_max_protection_notice,
    profiles_to_dataframe,
)

BAND_LABELS = {
    "excellent": "Excelente",
    "good": "Bueno",
    "fair": "Regular",
    "poor": "Deficiente",
    "critical": "Crítico",
}

SEVERITY_LABELS = {
    "high": "Alta",
    "medium": "Media",
    "low": "Baja",
    "info": "Información",
}

CATEGORY_LABELS = {
    "missing": "Faltantes",
    "duplicates": "Duplicados",
    "data_type": "Tipos de datos",
    "consistency": "Formato",
    "constant": "Constantes",
}


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _clean(value: object) -> object:
    """Convert pandas/NumPy NaN to None so reports do not render literal 'nan'."""

    if value is None:
        return None
    try:
        if value != value:  # NaN
            return None
    except Exception:
        pass
    return value


def _score_color(score: float) -> str:
    band = score_band(score)
    return {
        "excellent": "#1b7f5a",
        "good": "#2f6fbe",
        "fair": "#b7791f",
        "poor": "#b44a3f",
        "critical": "#8f1d1d",
    }[band]


def _badge(severity: str) -> str:
    label = SEVERITY_LABELS.get(severity, severity.title())
    return f'<span class="badge badge-{_e(severity)}">{_e(label)}</span>'


def _issue_card(finding) -> str:
    rows = ""
    if finding.row_indices:
        shown = ", ".join(str(index) for index in finding.row_indices[:20])
        more = "" if not finding.rows_truncated else " …"
        rows = (
            f"<p class=\"rows\"><strong>Filas:</strong> {_e(shown)}{_e(more)}"
            f" (máximo 20 de {finding.affected_count})</p>"
        )
    key_columns = ""
    if finding.key_columns:
        key_columns = (
            "<p class=\"rows\"><strong>Columnas clave:</strong> "
            f"{_e(' + '.join(finding.key_columns))}</p>"
        )

    return f"""
      <article class="issue-card" data-severity="{_e(finding.severity.value)}" data-category="{_e(finding.category)}">
        <div class="issue-head">
          <div>
            <p class="code">{_e(finding.code)} · {_e(finding.rule_name)}</p>
            <h3>{_e(finding.column or 'Dataset completo')}</h3>
          </div>
          {_badge(finding.severity.value)}
        </div>
        <p class="affected">{finding.affected_count:,} registros/celdas afectadas</p>
        <p><strong>Descripción:</strong> {_e(finding.description)}</p>
        <p><strong>Explicación:</strong> {_e(finding.explanation)}</p>
        <p class="recommendation"><strong>Recomendación:</strong> {_e(finding.recommendation)}</p>
        {rows}
        {key_columns}
      </article>
    """


def build_html(result: QualityResult) -> str:
    """Return a complete, standalone HTML document."""

    report = build_report(result)
    components = result.components
    band = score_band(components.score)
    generated = result.generated_at.strftime("%Y-%m-%d %H:%M:%S %Z")
    missing_pct = components.missing_ratio * 100
    duplicate_pct = components.duplicate_ratio * 100

    profile_rows = []
    for row in profiles_to_dataframe(result).to_dict("records"):
        media = _clean(row["media"])
        mediana = _clean(row["mediana"])
        media_text = "—" if media is None else f"{media:.10g}"
        mediana_text = "—" if mediana is None else f"{mediana:.10g}"
        profile_rows.append(
            "<tr>"
            f"<td>{_e(row['columna'])}</td>"
            f"<td>{_e(row['tipo_inferido'])}</td>"
            f"<td class=\"num\">{int(row['filas']):,}</td>"
            f"<td class=\"num\">{int(row['vacios']):,}</td>"
            f"<td class=\"num\">{float(row['porcentaje_vacios']):.2f}%</td>"
            f"<td class=\"num\">{int(row['unicos']):,}</td>"
            f"<td class=\"num\">{float(row['cardinalidad']):.3f}</td>"
            f"<td>{_e(_clean(row['minimo']))}</td>"
            f"<td>{_e(_clean(row['maximo']))}</td>"
            f"<td class=\"num\">{_e(media_text)}</td>"
            f"<td class=\"num\">{_e(mediana_text)}</td>"
            f"<td class=\"num\">{_e(_clean(row['longitud_minima']))}</td>"
            f"<td class=\"num\">{_e(_clean(row['longitud_maxima']))}</td>"
            "</tr>"
        )

    protection_notice = min_max_protection_notice(result)
    protection_html = (
        f"<p class=\"small\">{_e(protection_notice)}</p>"
        if protection_notice
        else ""
    )

    issue_cards = "".join(_issue_card(finding) for finding in result.findings)
    if not issue_cards:
        issue_cards = '<p class="empty">No se detectaron incidencias.</p>'

    severity_options = "".join(
        f'<option value="{_e(severity)}">{_e(SEVERITY_LABELS.get(severity, severity))}</option>'
        for severity in ("high", "medium", "low", "info")
    )
    category_options = "".join(
        f'<option value="{_e(category)}">{_e(CATEGORY_LABELS.get(category, category))}</option>'
        for category in sorted({finding.category for finding in result.findings})
    )

    component_rows = "".join(
        "<tr>"
        f"<td>{_e(label)}</td>"
        f"<td class=\"num\">{ratio:.6f}</td>"
        f"<td class=\"num\">{penalty:.6f}</td>"
        "</tr>"
        for label, ratio, penalty in (
            ("N · faltantes", components.missing_ratio, components.missing_penalty),
            ("D · duplicados", components.duplicate_ratio, components.duplicate_penalty),
            ("T · tipos inválidos", components.invalid_type_ratio, components.invalid_type_penalty),
            ("C · formato", components.consistency_ratio, components.consistency_penalty),
        )
    )

    counts = "".join(
        f"<li><strong>{_e(SEVERITY_LABELS.get(severity, severity))}</strong>: {count}</li>"
        for severity, count in report.severity_counts.items()
        if count
    )
    severity_summary = counts if counts else "sin incidencias."

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Informe de calidad — {_e(result.file_name)}</title>
<style>
  :root {{
    --bg: #f5f7fa; --card: #ffffff; --text: #1f2933; --muted: #5b6770;
    --border: #d9e0e7; --accent: #245b8f; --good: #1b7f5a;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--text);
         font-family: system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
         line-height: 1.45; }}
  main {{ max-width: 1280px; margin: 0 auto; padding: 24px; }}
  header.top {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px;
               padding: 24px; margin-bottom: 20px; }}
  h1 {{ margin: 0 0 4px; font-size: 1.65rem; }}
  .subtitle {{ color: var(--muted); margin: 0; }}
  .score-row {{ display: flex; flex-wrap: wrap; gap: 20px; align-items: center; margin-top: 18px; }}
  .score {{ min-width: 190px; padding: 16px 20px; border-radius: 10px; color: white;
           background: {_score_color(components.score)}; }}
  .score strong {{ font-size: 2rem; display: block; line-height: 1.1; }}
  .small {{ color: var(--muted); font-size: 0.9rem; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px; margin: 20px 0; }}
  .metric {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }}
  .metric .label {{ color: var(--muted); font-size: 0.85rem; text-transform: uppercase; letter-spacing: .03em; }}
  .metric .value {{ font-size: 1.45rem; font-weight: 700; margin-top: 4px; }}
  section {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px;
            padding: 20px; margin-bottom: 20px; overflow-x: auto; }}
  h2 {{ margin-top: 0; font-size: 1.25rem; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
  th, td {{ border: 1px solid var(--border); padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #eef2f7; position: sticky; top: 0; }}
  tbody tr:nth-child(even) {{ background: #fafbfc; }}
  .num {{ text-align: right; white-space: nowrap; }}
  .badge {{ display: inline-block; padding: 4px 9px; border-radius: 999px; font-size: 0.78rem;
           font-weight: 700; color: white; white-space: nowrap; }}
  .badge-high {{ background: #b44a3f; }} .badge-medium {{ background: #b7791f; }}
  .badge-low {{ background: #2f6fbe; }} .badge-info {{ background: #5b6770; }}
  .issue-card {{ border: 1px solid var(--border); border-left: 5px solid var(--accent);
               border-radius: 8px; padding: 14px 16px; margin: 12px 0; }}
  .issue-card[data-severity="high"] {{ border-left-color: #b44a3f; }}
  .issue-card[data-severity="medium"] {{ border-left-color: #b7791f; }}
  .issue-card[data-severity="low"] {{ border-left-color: #2f6fbe; }}
  .issue-card[data-severity="info"] {{ border-left-color: #5b6770; }}
  .issue-head {{ display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }}
  .code {{ color: var(--muted); font-size: 0.82rem; margin: 0 0 2px; }}
  h3 {{ margin: 0; font-size: 1.05rem; }}
  .affected {{ color: var(--muted); margin: 4px 0 8px; }}
  .recommendation {{ background: #eef4fb; padding: 8px 10px; border-radius: 6px; }}
  .rows {{ color: var(--muted); font-size: 0.85rem; word-break: break-word; }}
  .empty {{ color: var(--muted); }}
  .filters {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: end; margin: 12px 0; }}
  .filters label {{ display: flex; flex-direction: column; font-size: 0.85rem; color: var(--muted); }}
  select {{ padding: 7px 9px; border: 1px solid var(--border); border-radius: 6px; background: white; }}
  .hidden {{ display: none !important; }}
  footer {{ color: var(--muted); font-size: 0.85rem; text-align: center; padding: 12px 0 24px; }}
  @media (max-width: 640px) {{ main {{ padding: 12px; }} .issue-head {{ flex-direction: column; }} }}
</style>
</head>
<body>
<main>
  <header class="top">
    <h1>Informe de calidad de datos</h1>
    <p class="subtitle">{_e(result.file_name)}</p>
    <p class="small">
      Origen: {_e(result.source_type.upper())}
      {_e(' · Hoja: ' + result.sheet if result.sheet else '')}
      · Generado: {_e(generated)}
    </p>
    <div class="score-row">
      <div class="score"><strong>{components.score:.2f}</strong>puntos / 100<br>{_e(BAND_LABELS.get(band, band))}</div>
      <div class="small">
        Puntuación heurística de triage. No es una certificación universal de calidad.
      </div>
    </div>
  </header>

  <section aria-label="Resumen">
    <h2>Resumen</h2>
    <div class="grid">
      <div class="metric"><div class="label">Filas</div><div class="value">{result.rows:,}</div></div>
      <div class="metric"><div class="label">Columnas</div><div class="value">{result.columns:,}</div></div>
      <div class="metric"><div class="label">Datos faltantes</div><div class="value">{missing_pct:.2f}%</div></div>
      <div class="metric"><div class="label">Filas duplicadas (adicionales)</div><div class="value">{duplicate_pct:.2f}%</div></div>
      <div class="metric"><div class="label">Incidencias</div><div class="value">{len(result.findings):,}</div></div>
    </div>
    <p class="small">Distribución por severidad: {severity_summary}</p>
  </section>

  <section aria-label="Puntuación">
    <h2>Puntuación de calidad</h2>
    <p>
      Fórmula: <strong>Q = 100 × (1 − 0.4N − 0.3D − 0.2T − 0.1C)</strong>.
      N, T y C se calculan sobre celdas; D sobre filas. Cada categoría usa máscaras
      disjuntas para evitar doble conteo.
    </p>
    <table>
      <thead><tr><th>Componente</th><th>Proporción (0–1)</th><th>Penalización ponderada</th></tr></thead>
      <tbody>{component_rows}</tbody>
    </table>
    <p class="small">
      N: valores faltantes / celdas. D: filas duplicadas adicionales / filas.
      T: valores con tipo inválido / celdas. C: valores con inconsistencias de formato / celdas.
    </p>
  </section>

  <section aria-label="Perfilado">
    <h2>Perfilado por columna</h2>
    <table>
      <thead><tr>
        <th>Columna</th><th>Tipo</th><th>Filas</th><th>Vacíos</th><th>% vacíos</th><th>Únicos</th>
        <th>Cardinalidad</th><th>Mínimo</th><th>Máximo</th><th>Media</th><th>Mediana</th>
        <th>Long. mín.</th><th>Long. máx.</th>
      </tr></thead>
      <tbody>{''.join(profile_rows)}</tbody>
    </table>
    {protection_html}
    <p class="small">Las estadísticas se muestran solo cuando son apropiadas para el tipo inferido.</p>
  </section>

  <section aria-label="Incidencias">
    <h2>Problemas detectados</h2>
    <div class="filters">
      <label>Severidad
        <select id="severityFilter"><option value="all">Todas</option>{severity_options}</select>
      </label>
      <label>Categoría
        <select id="categoryFilter"><option value="all">Todas</option>{category_options}</select>
      </label>
      <button id="clearFilters" type="button">Limpiar filtros</button>
      <span id="filterCount" class="small"></span>
    </div>
    <div id="issuesContainer">{issue_cards}</div>
  </section>

  <footer>
    Data Quality Toolkit · procesamiento local · sin envío de datos a servidores externos.
  </footer>
</main>
<script>
  (function () {{
    const severity = document.getElementById('severityFilter');
    const category = document.getElementById('categoryFilter');
    const count = document.getElementById('filterCount');
    const cards = Array.from(document.querySelectorAll('.issue-card'));
    function apply() {{
      const s = severity.value;
      const c = category.value;
      let visible = 0;
      cards.forEach(function (card) {{
        const okS = s === 'all' || card.dataset.severity === s;
        const okC = c === 'all' || card.dataset.category === c;
        const show = okS && okC;
        card.classList.toggle('hidden', !show);
        if (show) visible++;
      }});
      count.textContent = visible + ' de ' + cards.length + ' incidencias';
    }}
    severity.addEventListener('change', apply);
    category.addEventListener('change', apply);
    document.getElementById('clearFilters').addEventListener('click', function () {{
      severity.value = 'all';
      category.value = 'all';
      apply();
    }});
    apply();
  }})();
</script>
</body>
</html>"""


def _unique_path(directory: Path, base_name: str, suffix: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = directory / f"{base_name}_{timestamp}{suffix}"
    counter = 1
    while path.exists():
        path = directory / f"{base_name}_{timestamp}_{counter}{suffix}"
        counter += 1
    return path


def export_html(
    result: QualityResult,
    output_dir: str | Path | None = None,
    file_name: str | None = None,
) -> Path:
    """Write an HTML report and return its path."""

    directory = Path(output_dir) if output_dir is not None else REPORTS_DIR
    stem = Path(file_name).stem if file_name else "report"
    output = _unique_path(directory, f"dqt_report_{stem}", ".html")
    try:
        output.write_text(build_html(result), encoding="utf-8")
    except OSError as exc:
        raise OSError(f"No se pudo escribir el reporte HTML: {exc}") from exc
    return output