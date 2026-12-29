import { useEffect, useState } from 'react'
import { Download, Loader2, Sparkles, Plus, Trash2 } from 'lucide-react'
import type { QualityResult } from './types'
import { useLanguage } from './i18n'

interface ConvertRule {
  column: string
  target_type: 'numeric' | 'datetime' | 'boolean' | 'text'
  dayfirst: boolean
  on_error: 'flag' | 'coerce' | 'report'
}

interface MissingRule {
  column: string
  strategy: 'indicator' | 'median' | 'mean' | 'mode' | 'constant' | 'drop_rows' | 'drop_column'
  constant_value: string
}

interface PreviewResponse {
  score_before: number
  score_after: number
  delta_score: number
  dimensions_before: { completeness: number; uniqueness: number; validity: number; consistency: number }
  dimensions_after: { completeness: number; uniqueness: number; validity: number; consistency: number }
  findings_before: number
  findings_after: number
  findings_resolved: number
  remaining_findings: { code: string; column: string; severity: string; description: string }[]
  cells_changed: number
  rows_affected: number
  rows_removed: number
  rows_after?: number
  removed_row_indices?: number[]
  steps?: { rule_id: string; rows_removed?: number }[]
  columns_added: string[]
  columns_removed: string[]
  conversion_errors: { row: number; column: string; value: string; target_type: string }[]
  diff_rows: { row_index: number; changes: { column: string; before: string; after: string }[] }[]
}

interface Props {
  result: QualityResult | null
  cleanedApplied: boolean
  onApplied: (newResult: QualityResult) => void
  onGoExport: () => void
}

const TEXT_OPS: { id: string; title: string; desc: string; guide: string }[] = [
  {
    id: 'trim_whitespace',
    title: 'Quitar espacios sobrantes',
    desc: 'Elimina espacios al inicio y final de cada celda.',
    guide: 'Evita que "Texto·" y "Texto" se cuenten como categorías distintas (· = espacio).',
  },
  {
    id: 'normalize_whitespace',
    title: 'Corregir dobles espacios',
    desc: 'Convierte múltiples espacios internos en uno solo.',
    guide: 'Ejemplo: "Ana···Pérez" → "Ana·Pérez" (· = espacio). Mejora la coincidencia exacta entre registros.',
  },
  {
    id: 'normalize_unicode',
    title: 'Unificar caracteres Unicode',
    desc: 'Estandariza símbolos y tildes invisibles.',
    guide: 'NFKC (recomendado tabular, convierte m²→m2), NFC (une tildes sin alterar símbolos), NFD (separa tildes como paso interno).',
  },
  {
    id: 'standardize_case',
    title: 'Estandarizar mayúsculas',
    desc: 'Solo en las columnas seleccionadas (protege correos y códigos).',
    guide: 'Conviene aplicarlo solo a texto libre o nombres propios. No lo actives en emails, códigos ni IDs.',
  },
  {
    id: 'normalize_columns',
    title: 'Limpiar nombres de columnas',
    desc: 'Convierte encabezados a formato snake_case.',
    guide: 'Ejemplo: "Fecha de Venta" → "fecha_de_venta". Evita errores al usar SQL, Python o scripts automáticos.',
  },
]

export default function CleaningPanel({ result, cleanedApplied, onApplied, onGoExport }: Props) {
  const { lang, t, translateRule } = useLanguage()
  const columns = result?.column_profiles.map((c) => c.name) ?? []

  const [operations, setOperations] = useState<string[]>([])
  const [unicodeForm, setUnicodeForm] = useState<'NFKC' | 'NFC' | 'NFD'>('NFKC')
  const [caseMode, setCaseMode] = useState<'title' | 'lower' | 'upper'>('title')
  const [caseColumns, setCaseColumns] = useState<string[]>([])
  const [stripAccents, setStripAccents] = useState(false)
  const [snakeCase, setSnakeCase] = useState(true)
  const [convertRules, setConvertRules] = useState<ConvertRule[]>([])
  const [missingRules, setMissingRules] = useState<MissingRule[]>([])
  const [dropDuplicates, setDropDuplicates] = useState(false)
  const [dupKeep, setDupKeep] = useState<'first' | 'last' | 'none'>('first')
  const [flagKeySubsets, setFlagKeySubsets] = useState<string[][]>([])
  const [availableKeySubsets, setAvailableKeySubsets] = useState<string[][]>([])
  const [dropConstantColumns, setDropConstantColumns] = useState(false)
  const [planSummary, setPlanSummary] = useState<string>('')
  const [recommendations, setRecommendations] = useState<
    {
      order: number
      rule_id: string
      columns: string[]
      evidence: string
      samples: string[]
      why: string
      caution: string | null
      friendly_title?: string
      plain_explanation?: string
      effect?: 'modify' | 'remove_rows' | 'flag' | 'review_only' | 'decision'
      examples?: { before: string; after: string }[]
    }[]
  >([])
  const [dateChoices, setDateChoices] = useState<Record<string, 'dayfirst' | 'monthfirst'>>({})
  const [schemaOverrides, setSchemaOverrides] = useState<
    { column_index: number; source: string; decision: string; candidates: string[]; reason: string }[]
  >(result?.schema_overrides ?? [])

  const resolveAmbiguousColumn = async (
    col: { column_index: number; source: string; reason: string; candidates: ({ field: string; score: number } | string)[] },
    decision: string,
  ) => {
    setLoading(true)
    setError(null)
    try {
      const candidateNames = col.candidates.map((c) => (typeof c === 'string' ? c : c.field))
      const r = await fetch('/api/analyze/resolve-schema', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          column_index: col.column_index,
          source: col.source,
          decision,
          candidates: candidateNames,
          reason: col.reason,
        }),
      })
      if (!r.ok) {
        const err = await r.json().catch(() => ({}))
        throw new Error(err.detail || 'No se pudo guardar la decisión sobre la columna.')
      }
      const updated: QualityResult = await r.json()
      setSchemaOverrides(updated.schema_overrides ?? [])
      setPreview(null)
      setDateChoices({})
      onApplied(updated)
      await fetchSuggest()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error resolviendo columna.')
    } finally {
      setLoading(false)
    }
  }
  const [skippedRules, setSkippedRules] = useState<{ rule_id: string; reason: string }[]>([])
  const [declarative, setDeclarative] = useState<Record<string, unknown> | null>(null)

  const [preview, setPreview] = useState<PreviewResponse | null>(null)
  const [script, setScript] = useState<string>('')
  const [codeTab, setCodeTab] = useState<'python' | 'json'>('python')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [guidedMode, setGuidedMode] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem('dqt_guided_mode')
      return saved === null ? true : saved === 'true'
    } catch {
      return true
    }
  })

  const toggleGuidedMode = () => {
    setGuidedMode((prev) => {
      const next = !prev
      try { localStorage.setItem('dqt_guided_mode', String(next)) } catch {}
      return next
    })
  }

  const showSpaces = (s: string) =>
    s.replace(/ /g, '·').replace(/\t/g, '→').replace(/\u00a0/g, '␣')

  const [, setSchemaRulesApplied] = useState<
    { rule: string; column: string; source: string; evidence: string }[]
  >([])

  const buildPayload = () => ({
    operations,
    unicode_form: unicodeForm,
    case_mode: caseMode,
    case_columns: caseColumns,
    strip_accents: stripAccents,
    snake_case: snakeCase,
    convert_rules: convertRules,
    missing_rules: missingRules,
    drop_duplicates: dropDuplicates,
    dup_keep: dupKeep,
    flag_key_subsets: flagKeySubsets,
    drop_constant_columns: dropConstantColumns,
    // Forward the declarative schema so range/dedup/email rules are applied
    // even if the user has not manually re-enabled them.
    ...(declarative ? { declarative } : {}),
  })

  const fetchSuggest = async () => {
    if (!result) return
    setLoading(true)
    setError(null)
    try {
      const r = await fetch('/api/clean/suggest', { method: 'POST' })
      if (!r.ok) throw new Error((await r.json()).detail || 'Error al sugerir plan')
      const plan = await r.json()
      setOperations(plan.operations ?? [])
      setUnicodeForm(plan.unicode_form ?? 'NFKC')
      setCaseMode(plan.case_mode ?? 'title')
      setCaseColumns(plan.case_columns ?? [])
      setStripAccents(Boolean(plan.strip_accents))
      setSnakeCase(Boolean(plan.snake_case ?? true))
      setConvertRules(plan.convert_rules ?? [])
      setMissingRules(plan.missing_rules ?? [])
      setDropDuplicates(Boolean(plan.drop_duplicates))
      setDupKeep(plan.dup_keep ?? 'first')
      setFlagKeySubsets(plan.flag_key_subsets ?? [])
      setAvailableKeySubsets(plan.available_key_subsets ?? [])
      setDropConstantColumns(Boolean(plan.drop_constant_columns))
      setPlanSummary(plan.plan_summary ?? '')
      setRecommendations(plan.recommendations ?? [])
      setSkippedRules(plan.skipped_rules ?? [])
      setDeclarative(plan.declarative ?? null)
      setSchemaRulesApplied(plan.schema_rules_applied ?? [])
      setPreview(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error inesperado')
    } finally {
      setLoading(false)
    }
  }

  // Reset all state cleanly when switching to a different file
  useEffect(() => {
    setOperations([])
    setCaseColumns([])
    setConvertRules([])
    setMissingRules([])
    setDropDuplicates(false)
    setFlagKeySubsets([])
    setAvailableKeySubsets([])
    setDropConstantColumns(false)
    setDeclarative(null)
    setSchemaRulesApplied([])
    setPreview(null)
    setPlanSummary('')
    setRecommendations([])
    setSkippedRules([])
    setScript('')
    if (result) {
      fetchSuggest()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result?.file_name])

  // Keep Python script in sync with current plan
  useEffect(() => {
    if (!result) return
    const payload = buildPayload()
    const timer = setTimeout(() => {
      fetch('/api/clean/script', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
        .then(async (r) => {
          if (!r.ok) {
            const err = await r.json().catch(() => ({}))
            throw new Error(err.detail || `Error al generar script (${r.status})`)
          }
          return r.json()
        })
        .then((d) => {
          if (d?.script) {
            setScript(d.script)
            setError(null)
          }
        })
        .catch((e: Error) => {
          setScript('')
          setError(e.message || 'No se pudo generar el script de limpieza.')
        })
    }, 150)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [operations, unicodeForm, caseMode, caseColumns, stripAccents, snakeCase, convertRules, missingRules, dropDuplicates, dupKeep, flagKeySubsets, dropConstantColumns, result?.file_name])

  const runPreview = async () => {
    if (!result) return
    setLoading(true)
    setError(null)
    try {
      const r = await fetch('/api/clean/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildPayload()),
      })
      if (!r.ok) throw new Error((await r.json()).detail || 'Error en simulación')
      setPreview(await r.json())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error inesperado')
    } finally {
      setLoading(false)
    }
  }

  const runApply = async () => {
    if (!result) return
    setLoading(true)
    setError(null)
    try {
      const r = await fetch('/api/clean/apply', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildPayload()),
      })
      if (!r.ok) throw new Error((await r.json()).detail || 'Error al aplicar cambios')
      const data: QualityResult = await r.json()
      setPreview(null)
      onApplied(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error inesperado')
    } finally {
      setLoading(false)
    }
  }

  const downloadScript = () => {
    const blob = new Blob([script], { type: 'text/x-python;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'dqt_pipeline.py'
    a.click()
    URL.revokeObjectURL(url)
  }

  const toggleOp = (id: string) => {
    setPreview(null)
    setOperations((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  if (!result) {
    return (
      <div className="bg-surface border border-dashed border-border rounded-lg p-10 text-center text-sm text-ink-muted">
        Carga primero un dataset en <strong>1. Cargar datos</strong> para configurar el plan de limpieza.
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-6">
      {error && (
        <div className="rounded-md border border-error bg-error-container text-on-error-container px-4 py-3 text-sm">
          {error}
        </div>
      )}

      {cleanedApplied && (
        <div className="rounded-lg border border-border bg-success-container text-on-success-container px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-sm">
          <span>
            <strong>✓ Copia limpia guardada en sesión.</strong> El archivo original permanece intacto. Score actual:{' '}
            <strong className="font-mono">{result.components.score.toFixed(1)}/100</strong>.
          </span>
          <div className="flex items-center gap-3">
            <a
              href="/api/export/cleaned"
              download
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded bg-surface border border-border text-[13px] font-semibold text-ink hover:bg-surface-low"
            >
              <Download size={13} /> Descargar CSV limpio
            </a>
            <button type="button" onClick={onGoExport} className="font-semibold underline cursor-pointer">
              Ir a 4. Exportar →
            </button>
          </div>
        </div>
      )}

      {/* Header bar with Auto-suggest */}
      <div className="bg-surface border border-border rounded-lg p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display font-semibold text-base text-ink">
            {t('plan_title')}
          </h2>
          <p className="text-[13px] text-ink-muted mt-0.5">
            Orden de ejecución: Texto → Tipos → Faltantes → Deduplicación → Columnas constantes.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-2 text-[13px] font-semibold text-ink cursor-pointer">
            <input type="checkbox" checked={guidedMode} onChange={toggleGuidedMode} className="accent-primary" />
            {t('plan_guided')}
          </label>
          <button
            type="button"
            onClick={fetchSuggest}
            disabled={loading}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md border border-border bg-surface-low hover:bg-surface-mid text-[13px] font-semibold text-ink cursor-pointer"
          >
            <Sparkles size={14} className="text-primary" />
            {t('plan_suggest')}
          </button>
        </div>
      </div>

      {/* Ambiguous columns 1-click resolution */}
      {result.ambiguous_columns && result.ambiguous_columns.length > 0 && (
        <div className="bg-surface border border-border rounded-xl p-5 flex flex-col gap-4 border-l-4 border-l-warning">
          <div>
            <h3 className="font-display font-semibold text-[17px] text-ink">
              {t('ambig_title')}
            </h3>
            <p className="text-sm text-ink-muted">
              {t('ambig_desc')}
            </p>
          </div>
          <div className="flex flex-col gap-3">
            {result.ambiguous_columns.map((col) => {
              const currentOverride = schemaOverrides.find((o) => o.column_index === col.column_index)
              const topTwo = (col.candidates || []).slice(0, 2)
              return (
                <div key={`${col.column_index}-${col.source}`} className="rounded-xl border border-border bg-surface-low p-4 flex flex-col gap-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-base text-ink">{col.source}</span>
                    {currentOverride && (
                      <span className="px-2.5 py-0.5 rounded-full border border-success/30 bg-success/10 text-success text-[13px] font-semibold">
                        Resuelto: {currentOverride.decision === 'keep_unmapped' ? 'Dejar como está' : currentOverride.decision}
                      </span>
                    )}
                  </div>
                  {col.samples && col.samples.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {col.samples.map((s, i) => (
                        <span key={i} className="px-2 py-0.5 rounded-md border border-border bg-surface font-mono text-[13px] text-ink">
                          {s}
                        </span>
                      ))}
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {topTwo.map((cand) => {
                      const field = typeof cand === 'string' ? cand : cand.field
                      const score = typeof cand === 'string' ? null : Math.round(cand.score * 100)
                      const selected = currentOverride?.decision === field
                      return (
                        <button
                          key={field}
                          type="button"
                          disabled={loading}
                          onClick={() => resolveAmbiguousColumn(col, field)}
                          className={`min-h-[40px] px-4 rounded-lg border text-[13px] font-semibold cursor-pointer ${selected ? 'bg-primary text-white border-primary' : 'bg-surface text-ink border-border'}`}
                        >
                          {field}{score !== null ? ` (${score}%)` : ''}
                        </button>
                      )
                    })}
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => resolveAmbiguousColumn(col, 'keep_unmapped')}
                      className={`min-h-[40px] px-4 rounded-lg border text-[13px] font-semibold cursor-pointer ${currentOverride?.decision === 'keep_unmapped' ? 'bg-secondary text-white border-secondary' : 'bg-surface text-ink border-border'}`}
                    >
                      {t('ambig_keep')}
                    </button>
                  </div>
                  <p className="text-[13px] text-ink-muted">
                    {t('ambig_keep_note')}
                  </p>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Personalized explanation panel */}
      {planSummary && (() => {
        const groupOf = (rec: (typeof recommendations)[number]) => {
          if (rec.effect === 'decision' || rec.rule_id.startsWith('date_preference')) return 'decision'
          if (rec.effect === 'remove_rows' || rec.effect === 'modify') return 'modify'
          return 'flag'
        }
        const nDecision = recommendations.filter((r) => groupOf(r) === 'decision').length
        const nModify = recommendations.filter((r) => groupOf(r) === 'modify').length
        const nFlag = recommendations.filter((r) => groupOf(r) === 'flag').length
        const MONTHS_ES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
        const formatAmbiguousButtons = (samples: string[]): { dayLabel: string; monthLabel: string } => {
          const hit = samples.find((s) => /\d{1,2}[/-]\d{1,2}/.test(s))
          if (hit) {
            const m = hit.match(/(\d{1,2})[/-](\d{1,2})/)
            if (m) {
              const a = Number(m[1])
              const b = Number(m[2])
              if (a >= 1 && a <= 12 && b >= 1 && b <= 12) {
                const pair = `${String(a).padStart(2, '0')}/${String(b).padStart(2, '0')}`
                return {
                  dayLabel: `${pair} = ${a} de ${MONTHS_ES[b - 1]} (día/mes)`,
                  monthLabel: `${pair} = ${b} de ${MONTHS_ES[a - 1]} (mes/día)`,
                }
              }
            }
          }
          return {
            dayLabel: '01/02 = 1 de febrero (día/mes)',
            monthLabel: '01/02 = 2 de enero (mes/día)',
          }
        }
        const EFFECT_META: Record<string, { label: string; border: string; badge: string }> = {
          decision: { label: t('badge_decision'), border: 'border-l-4 border-l-warning', badge: 'bg-warning/10 text-warning border-warning/30' },
          modify: { label: t('badge_modify'), border: 'border-l-4 border-l-primary', badge: 'bg-primary/10 text-primary border-primary/30' },
          remove_rows: { label: t('badge_remove'), border: 'border-l-4 border-l-error', badge: 'bg-error/10 text-error border-error/30' },
          flag: { label: t('badge_flag'), border: 'border-l-4 border-l-secondary', badge: 'bg-secondary/10 text-secondary border-secondary/30' },
          review_only: { label: t('badge_review'), border: 'border-l-4 border-l-secondary', badge: 'bg-secondary/10 text-secondary border-secondary/30' },
        }
        const sections = [
          { key: 'decision', title: t('section_decision'), items: recommendations.filter((r) => groupOf(r) === 'decision') },
          { key: 'modify', title: t('section_modify'), items: recommendations.filter((r) => groupOf(r) === 'modify') },
          { key: 'flag', title: t('section_flag'), items: recommendations.filter((r) => groupOf(r) === 'flag') },
        ].filter((s) => s.items.length > 0)

        return (
          <div className="bg-surface border border-border rounded-xl p-5 flex flex-col gap-5">
            <div className="flex flex-col gap-1">
              <h3 className="font-display font-semibold text-[20px] text-ink">
                {recommendations.length > 0
                  ? `${t('plan_found_prefix')} ${recommendations.length} ${recommendations.length === 1 ? t('plan_found_singular') : t('plan_found_plural')}`
                  : planSummary}
              </h3>
              {recommendations.length > 0 && (
                <p className="text-sm text-ink-muted">
                  {nDecision} {nDecision === 1 ? t('plan_counter_decision_s') : t('plan_counter_decision_p')} · {nModify} {t('plan_counter_modify')} · {nFlag} {t('plan_counter_flag')}
                </p>
              )}
              <p className="text-[13px] text-ink-muted">{t('plan_original_safe')}</p>
            </div>

            {sections.map((section) => (
              <div key={section.key} className="space-y-2.5">
                <h4 className="font-display font-semibold text-base text-ink flex items-center justify-between">
                  <span>{section.title}</span>
                  <span className="font-mono text-[13px] font-normal text-ink-muted">
                    {section.items.length} {section.items.length === 1 ? t('step_singular') : t('step_plural')}
                  </span>
                </h4>
                <ul className="space-y-3 list-none p-0 m-0">
                  {section.items.map((rec) => {
                    const effKey = rec.rule_id.startsWith('date_preference') ? 'decision' : (rec.effect || 'modify')
                    const meta = EFFECT_META[effKey] || EFFECT_META.modify
                    const isDateDecision = rec.rule_id.startsWith('date_preference')
                    const dateCol = isDateDecision ? rec.rule_id.split(':')[1] || '' : ''
                    const chosenDate = dateChoices[dateCol]
                    const dateLabels = isDateDecision ? formatAmbiguousButtons(rec.samples || []) : null
                    const visibleExamples = (rec.examples || []).filter((ex) => ex.before !== ex.after).slice(0, 3)
                    const localized = translateRule(rec.rule_id, rec.friendly_title || rec.rule_id, rec.plain_explanation || rec.why)

                    return (
                      <li
                        key={`${rec.order}-${rec.rule_id}`}
                        className={`rounded-xl border border-border bg-surface p-5 ${meta.border}`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2 mb-1.5">
                          <span className="font-display font-semibold text-[17px] text-ink">
                            {localized.title}
                          </span>
                          <span className={`px-2.5 py-0.5 rounded-full border text-[13px] font-semibold ${isDateDecision && chosenDate ? 'bg-success/10 text-success border-success/30' : meta.badge}`}>
                            {isDateDecision && chosenDate ? t('badge_resolved') : meta.label}
                          </span>
                        </div>
                        <p className="text-sm text-ink leading-relaxed max-w-[75ch]">
                          {lang === 'en' ? localized.explanation : (rec.plain_explanation || rec.why)}
                        </p>
                        {isDateDecision && dateLabels && (
                          <div className="mt-3 flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() => {
                                setDateChoices((prev) => ({ ...prev, [dateCol]: 'dayfirst' }))
                                setConvertRules((prev) => {
                                  const exists = prev.some((r) => r.column === dateCol)
                                  if (exists) return prev.map((r) => (r.column === dateCol ? { ...r, target_type: 'datetime', dayfirst: true, on_error: 'flag' } : r))
                                  return [...prev, { column: dateCol, target_type: 'datetime', dayfirst: true, on_error: 'flag' }]
                                })
                              }}
                              className={`min-h-[40px] px-4 rounded-lg border text-[13px] font-semibold cursor-pointer ${chosenDate === 'dayfirst' ? 'bg-primary text-white border-primary' : 'bg-surface-low text-ink border-border'}`}
                            >
                              {dateLabels.dayLabel}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setDateChoices((prev) => ({ ...prev, [dateCol]: 'monthfirst' }))
                                setConvertRules((prev) => {
                                  const exists = prev.some((r) => r.column === dateCol)
                                  if (exists) return prev.map((r) => (r.column === dateCol ? { ...r, target_type: 'datetime', dayfirst: false, on_error: 'flag' } : r))
                                  return [...prev, { column: dateCol, target_type: 'datetime', dayfirst: false, on_error: 'flag' }]
                                })
                              }}
                              className={`min-h-[40px] px-4 rounded-lg border text-[13px] font-semibold cursor-pointer ${chosenDate === 'monthfirst' ? 'bg-primary text-white border-primary' : 'bg-surface-low text-ink border-border'}`}
                            >
                              {dateLabels.monthLabel}
                            </button>
                          </div>
                        )}
                        {visibleExamples.length > 0 && (
                          <div className="mt-3 flex flex-wrap gap-2">
                            {visibleExamples.map((ex, i) => (
                              <span
                                key={i}
                                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-border bg-surface-low font-mono text-[13px] text-ink"
                              >
                                <span className="text-ink-muted whitespace-pre">{ex.before}</span>
                                <span className="text-primary font-semibold">→</span>
                                <span className="font-semibold whitespace-pre">{ex.after}</span>
                              </span>
                            ))}
                          </div>
                        )}
                        <details className="mt-3 text-[13px] text-ink-muted">
                          <summary className="cursor-pointer font-semibold text-ink">
                            {t('details_toggle')}
                          </summary>
                          <div className="mt-1.5 space-y-1 pl-2 border-l border-border">
                            <div><code className="font-mono text-ink">{rec.rule_id}</code></div>
                            <div>{t('evidence_label')}: {rec.evidence}</div>
                            {rec.caution && (
                              <div className="text-warning font-medium">⚠ {rec.caution}</div>
                            )}
                          </div>
                        </details>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}

            {skippedRules.length > 0 && (
              <details className="text-[13px] text-ink-muted border-t border-border pt-3">
                <summary className="cursor-pointer font-semibold text-ink">
                  Reglas que no hicieron falta ({skippedRules.length})
                </summary>
                <ul className="mt-1.5 space-y-1 list-disc pl-4">
                  {skippedRules.map((s) => (
                    <li key={s.rule_id}>
                      <code className="font-mono text-ink">{s.rule_id}</code>: {s.reason}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        )
      })()}

      {/* Advanced settings (sections A-D, collapsed by default) */}
      <details className="bg-surface border border-border rounded-xl overflow-hidden">
        <summary className="px-5 py-3.5 cursor-pointer font-display font-semibold text-base text-ink flex items-center justify-between">
          <span>{t('advanced_settings')}</span>
          <span className="text-[13px] font-normal text-ink-muted">{t('advanced_sub')}</span>
        </summary>
        <div className="p-4 pt-2 border-t border-border flex flex-col gap-4">

      {/* Text normalization */}
      <div className="bg-surface border border-border rounded-lg p-5 flex flex-col gap-3">
        <h3 className="font-display font-semibold text-sm text-ink">A. Limpieza de texto y encabezados</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {TEXT_OPS.map((op) => {
            const checked = operations.includes(op.id)
            return (
              <div key={op.id} className={`rounded-md border p-3 text-[13px] flex flex-col gap-2 ${checked ? 'border-primary bg-surface-low' : 'border-border bg-surface'}`}>
                <label className="flex items-start gap-2 cursor-pointer">
                  <input type="checkbox" checked={checked} onChange={() => toggleOp(op.id)} className="accent-primary mt-0.5" />
                  <span>
                    <span className="font-semibold text-ink inline-flex items-center gap-1.5">
                      {op.title}
                      <span className="inline-flex items-center justify-center w-3.5 h-3.5 rounded-full border border-border text-[13px] text-ink-muted cursor-help" title={op.guide}>?</span>
                    </span>
                    <span className="font-mono text-[13px] text-primary block">{op.id}</span>
                    <span className="text-ink-muted">{op.desc}</span>
                    {guidedMode && (
                      <span className="block mt-1 text-[13px] text-secondary leading-snug">{op.guide}</span>
                    )}
                  </span>
                </label>
                {checked && op.id === 'normalize_unicode' && (
                  <select value={unicodeForm} onChange={(e) => { setUnicodeForm(e.target.value as 'NFKC' | 'NFC' | 'NFD'); setPreview(null) }} className="rounded border border-border bg-surface px-2 py-1 text-[13px]">
                    <option value="NFKC">NFKC (Recomendado)</option>
                    <option value="NFC">NFC (Estándar web)</option>
                    <option value="NFD">NFD (Separar tildes)</option>
                  </select>
                )}
                {checked && op.id === 'standardize_case' && (
                  <div className="flex flex-col gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <select value={caseMode} onChange={(e) => { setCaseMode(e.target.value as 'title' | 'lower' | 'upper'); setPreview(null) }} className="rounded border border-border bg-surface px-2 py-1 text-[13px]">
                        <option value="title">Title Case</option>
                        <option value="lower">minúsculas</option>
                        <option value="upper">MAYÚSCULAS</option>
                      </select>
                      <label className="flex items-center gap-1 text-ink-muted cursor-pointer">
                        <input type="checkbox" checked={stripAccents} onChange={(e) => { setStripAccents(e.target.checked); setPreview(null) }} className="accent-primary" />
                        Sin tildes
                      </label>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {columns.map((c) => {
                        const sel = caseColumns.includes(c)
                        return (
                          <button
                            key={c}
                            type="button"
                            onClick={() => {
                              setPreview(null)
                              setCaseColumns((prev) => (sel ? prev.filter((x) => x !== c) : [...prev, c]))
                            }}
                            className={`px-2 py-0.5 rounded-full font-mono text-[13px] border cursor-pointer ${sel ? 'bg-primary text-white border-primary' : 'bg-surface text-ink-muted border-border'}`}
                          >
                            {c}
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}
                {checked && op.id === 'normalize_columns' && (
                  <label className="flex items-center gap-1.5 text-ink-muted cursor-pointer">
                    <input type="checkbox" checked={snakeCase} onChange={(e) => { setSnakeCase(e.target.checked); setPreview(null) }} className="accent-primary" />
                    Convertir a snake_case
                  </label>
                )}
              </div>
            )
          })}
        </div>
      </div>

      {/* Multi-column type conversion */}
      <div className="bg-surface border border-border rounded-lg p-5 flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h3 className="font-display font-semibold text-sm text-ink inline-flex items-center gap-1.5">
            B. Conversión de tipos (multi-columna)
            <span className="inline-flex items-center justify-center w-4 h-4 rounded-full border border-border text-[13px] text-ink-muted cursor-help" title="flag (_raw_invalid): deja vacío pero guarda copia del valor original. coerce: deja vacío sin copia. report: solo avisa sin modificar.">?</span>
          </h3>
          <button
            type="button"
            onClick={() => {
              setPreview(null)
              setConvertRules((prev) => [...prev, { column: columns[0] ?? '', target_type: 'numeric', dayfirst: false, on_error: 'flag' }])
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-border bg-surface-low text-[13px] font-semibold cursor-pointer"
          >
            <Plus size={13} /> Agregar columna
          </button>
        </div>
        {guidedMode && (
          <p className="text-[13px] text-ink-muted bg-surface-low border border-border rounded p-2.5 leading-relaxed">
            Los números deben ser numéricos (sumas/promedios) y las fechas deben ser fechas (orden cronológico).
            Ante fechas ambiguas como <code className="font-mono">01/02/2024</code>, elige explícitamente <code className="font-mono">DD/MM/YYYY</code>, <code className="font-mono">MM/DD/YYYY</code> o <code className="font-mono">ISO YYYY-MM-DD</code>.
            El plan automático prioriza <code className="font-mono">DD/MM/YYYY</code> en <code className="font-mono">created_at</code> y <code className="font-mono">order_date</code>; confirma el locale para otras columnas.
            Estrategias: <strong>flag</strong> (<code className="font-mono">_raw_invalid</code> guarda copia del valor original), <strong>coerce</strong> (deja vacío sin copia) y <strong>report</strong> (solo avisa).
          </p>
        )}
        {convertRules.length === 0 ? (
          <p className="text-[13px] text-ink-muted">Sin conversiones configuradas.</p>
        ) : (
          <div className="flex flex-col gap-2">
            {convertRules.map((rule, idx) => (
              <div key={idx} className="flex flex-wrap items-center gap-2 text-[13px]">
                <select value={rule.column} onChange={(e) => { const n = [...convertRules]; n[idx] = { ...rule, column: e.target.value }; setConvertRules(n); setPreview(null) }} className="rounded border border-border bg-surface-low px-2 py-1 font-mono">
                  {columns.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
                <select value={rule.target_type} onChange={(e) => { const n = [...convertRules]; n[idx] = { ...rule, target_type: e.target.value as ConvertRule['target_type'] }; setConvertRules(n); setPreview(null) }} className="rounded border border-border bg-surface-low px-2 py-1">
                  <option value="numeric">Numérico</option>
                  <option value="datetime">Fecha</option>
                  <option value="boolean">Booleano</option>
                  <option value="text">Texto</option>
                </select>
                {rule.target_type === 'datetime' && (
                  <select
                    value={rule.dayfirst ? 'dmy' : 'mdy'}
                    onChange={(e) => {
                      const n = [...convertRules]
                      n[idx] = { ...rule, dayfirst: e.target.value === 'dmy' }
                      setConvertRules(n)
                      setPreview(null)
                    }}
                    className="rounded border border-border bg-surface-low px-2 py-1 text-[13px]"
                  >
                    <option value="dmy">DD/MM/YYYY</option>
                    <option value="mdy">MM/DD/YYYY</option>
                    <option value="iso">ISO YYYY-MM-DD</option>
                  </select>
                )}
                <select value={rule.on_error} onChange={(e) => { const n = [...convertRules]; n[idx] = { ...rule, on_error: e.target.value as ConvertRule['on_error'] }; setConvertRules(n); setPreview(null) }} className="rounded border border-border bg-surface-low px-2 py-1">
                  <option value="flag">Nulo + bandera (_raw_invalid)</option>
                  <option value="coerce">Convertir a nulo</option>
                  <option value="report">Solo reportar</option>
                </select>
                <button type="button" onClick={() => { setConvertRules((prev) => prev.filter((_, i) => i !== idx)); setPreview(null) }} className="p-1 text-ink-muted hover:text-error cursor-pointer" title="Quitar regla">
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Missing values & Deduplication */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-surface border border-border rounded-lg p-5 flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h3 className="font-display font-semibold text-sm text-ink">C. Manejo de faltantes</h3>
            <button
              type="button"
              onClick={() => {
                setPreview(null)
                setMissingRules((prev) => [...prev, { column: columns[0] ?? '', strategy: 'indicator', constant_value: '' }])
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-border bg-surface-low text-[13px] font-semibold cursor-pointer"
            >
              <Plus size={13} /> Agregar
            </button>
          </div>
          <p className="text-[13px] text-ink-muted">
            El % de nulos por sí solo no decide la estrategia: considera el mecanismo de ausencia (<code className="font-mono">MCAR/MAR/MNAR</code>).
          </p>
          {guidedMode && (
            <details className="text-[13px] text-ink-muted bg-surface-low border border-border rounded p-2">
              <summary className="cursor-pointer font-semibold text-ink">Guía rápida: ¿Indicador, Mediana, Promedio o Moda?</summary>
              <ul className="mt-1.5 space-y-1 list-disc pl-4">
                <li><strong>Indicador (<code className="font-mono">_is_missing</code>):</strong> crea una bandera Sí/No sin inventar datos; útil si la ausencia tiene significado propio.</li>
                <li><strong>Mediana vs Promedio vs Moda:</strong> mediana para datos con valores extremos; promedio para distribuciones simétricas; moda para categorías.</li>
                <li><strong>MCAR:</strong> falta al azar total. <strong>MAR:</strong> depende de otra columna. <strong>MNAR:</strong> falta por su propio valor.</li>
              </ul>
            </details>
          )}
          {missingRules.map((rule, idx) => (
            <div key={idx} className="flex flex-wrap items-center gap-2 text-[13px]">
              <select value={rule.column} onChange={(e) => { const n = [...missingRules]; n[idx] = { ...rule, column: e.target.value }; setMissingRules(n); setPreview(null) }} className="rounded border border-border bg-surface-low px-2 py-1 font-mono">
                {columns.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
              <select value={rule.strategy} onChange={(e) => { const n = [...missingRules]; n[idx] = { ...rule, strategy: e.target.value as MissingRule['strategy'] }; setMissingRules(n); setPreview(null) }} className="rounded border border-border bg-surface-low px-2 py-1">
                <option value="indicator">Indicador (_is_missing)</option>
                <option value="median">Imputar mediana</option>
                <option value="mean">Imputar media</option>
                <option value="mode">Imputar moda</option>
                <option value="constant">Valor constante</option>
                <option value="drop_rows">Eliminar filas con nulo</option>
                <option value="drop_column">Excluir columna</option>
              </select>
              {rule.strategy === 'constant' && (
                <input type="text" placeholder="Valor" value={rule.constant_value} onChange={(e) => { const n = [...missingRules]; n[idx] = { ...rule, constant_value: e.target.value }; setMissingRules(n); setPreview(null) }} className="rounded border border-border bg-surface-low px-2 py-1 w-24 text-[13px]" />
              )}
              <button type="button" onClick={() => { setMissingRules((prev) => prev.filter((_, i) => i !== idx)); setPreview(null) }} className="p-1 text-ink-muted hover:text-error cursor-pointer">
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>

        <div className="bg-surface border border-border rounded-lg p-5 flex flex-col gap-3">
          <h3 className="font-display font-semibold text-sm text-ink">D. Deduplicación y columnas constantes</h3>
          {guidedMode && (
            <p className="text-[13px] text-ink-muted bg-surface-low border border-border rounded p-2 leading-relaxed">
              <strong>drop_duplicates</strong> quita filas 100% idénticas para no duplicar métricas.{' '}
              <strong>flag_duplicate_keys</strong> marca posibles duplicados sin borrarlos.{' '}
              <strong>drop_constant_columns</strong> excluye columnas de un solo valor (consérvalas si luego unirás archivos).
            </p>
          )}
          <label className="flex items-start gap-2 text-[13px] cursor-pointer">
            <input type="checkbox" checked={dropDuplicates} onChange={(e) => { setDropDuplicates(e.target.checked); setPreview(null) }} className="accent-primary mt-0.5" />
            <span>
              <span className="font-semibold text-ink block">Eliminar filas duplicadas exactas</span>
              <span className="font-mono text-[13px] text-primary">drop_duplicates</span>
            </span>
          </label>
          {dropDuplicates && (
            <select value={dupKeep} onChange={(e) => { setDupKeep(e.target.value as 'first' | 'last' | 'none'); setPreview(null) }} className="self-start rounded border border-border bg-surface-low px-2 py-1 text-[13px]">
              <option value="first">Conservar primera (first)</option>
              <option value="last">Conservar última (last)</option>
              <option value="none">Eliminar todas las copias</option>
            </select>
          )}
          <label className="flex items-start gap-2 text-[13px] cursor-pointer pt-2 border-t border-border">
            <input type="checkbox" checked={dropConstantColumns} onChange={(e) => { setDropConstantColumns(e.target.checked); setPreview(null) }} className="accent-primary mt-0.5" />
            <span>
              <span className="font-semibold text-ink block">Excluir columnas sin varianza (opcional)</span>
              <span className="font-mono text-[13px] text-primary">drop_constant_columns</span>
            </span>
          </label>
          {availableKeySubsets.length > 0 && (
            <div className="pt-2 border-t border-border flex flex-col gap-1.5 text-[13px]">
              <span className="font-semibold text-ink">Marcar posibles claves duplicadas <span className="font-mono text-[13px] text-primary">flag_duplicate_keys</span></span>
              <div className="flex flex-wrap gap-1.5">
                {availableKeySubsets.map((sub, idx) => {
                  const label = sub.join(' + ')
                  const active = flagKeySubsets.some((s) => s.join('+') === sub.join('+'))
                  return (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => {
                        setPreview(null)
                        setFlagKeySubsets((prev) =>
                          active ? prev.filter((s) => s.join('+') !== sub.join('+')) : [...prev, sub]
                        )
                      }}
                      className={`px-2 py-0.5 rounded-full font-mono text-[13px] border cursor-pointer ${active ? 'bg-primary text-white border-primary' : 'bg-surface-low text-ink-muted border-border'}`}
                    >
                      {label}
                    </button>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      </div>

        </div>
      </details>

      {/* Sticky preview action bar */}
      <div className="sticky bottom-0 z-10 -mx-2 px-4 py-3 bg-canvas/95 backdrop-blur border-t border-border flex items-center justify-end gap-3">
        <button
          type="button"
          disabled={loading}
          onClick={runPreview}
          className="inline-flex items-center gap-2 min-h-[40px] px-5 py-2.5 rounded-lg bg-primary text-white text-sm font-semibold hover:bg-primary-hover disabled:opacity-50 cursor-pointer"
        >
          {loading && <Loader2 size={15} className="animate-spin" />}
          {t('preview_btn')}
        </button>
      </div>

      {/* Enriched Preview */}
      {preview && (
        <div className="bg-surface border border-border rounded-lg overflow-hidden">
          <div className="px-5 py-4 border-b border-border flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-display font-semibold text-base text-ink">2. Vista previa (Antes / Después)</h2>
              <p className="text-[13px] text-ink-muted">
                Columnas auxiliares de auditoría excluidas del puntaje. Si Completitud baja al pasar un texto inválido a nulo, refleja mayor transparencia.
              </p>
            </div>
            <span className="px-3 py-1 rounded bg-secondary-container text-on-secondary-container font-mono text-[13px] font-semibold tabular-nums">
              Score: {preview.score_before.toFixed(1)} → {preview.score_after.toFixed(1)} ({preview.delta_score >= 0 ? '+' : ''}{preview.delta_score.toFixed(1)})
            </span>
          </div>

          {/* 4 Dimensions */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 p-4 border-b border-border bg-surface-low text-[13px] font-mono tabular-nums">
            {[
              ['Completitud', 'Celdas con datos presentes', preview.dimensions_before.completeness, preview.dimensions_after.completeness],
              ['Unicidad', 'Filas sin duplicados exactos', preview.dimensions_before.uniqueness, preview.dimensions_after.uniqueness],
              ['Validez', 'Valores con tipo correcto', preview.dimensions_before.validity, preview.dimensions_after.validity],
              ['Consistencia', 'Formato y texto uniforme', preview.dimensions_before.consistency, preview.dimensions_after.consistency],
            ].map(([label, note, b, a]) => (
              <div key={String(label)} className="bg-surface border border-border rounded p-2.5">
                <div className="text-ink-muted font-sans font-semibold">{label}</div>
                <div className="text-[13px] font-sans text-ink-muted mb-1">{note}</div>
                <div className="text-ink">{Number(b).toFixed(1)}% → <strong>{Number(a).toFixed(1)}%</strong></div>
              </div>
            ))}
          </div>

          {/* Counters */}
          <div className="px-5 py-3 border-b border-border flex flex-wrap items-center gap-4 text-[13px] font-mono tabular-nums">
            <span>Incidencias: <strong>{preview.findings_before} → {preview.findings_after}</strong></span>
            <span>
              Filas eliminadas: <strong>{preview.rows_removed}</strong>
              {preview.removed_row_indices && preview.removed_row_indices.length > 0 && (
                <span className="text-ink-muted ml-1">
                  (índices: {preview.removed_row_indices.join(', ')})
                </span>
              )}
              {preview.steps && preview.steps.length > 0 && (
                <span className="text-ink-muted ml-1">
                  [{preview.steps.map(s => `${s.rule_id}: -${s.rows_removed ?? 0}`).join(', ')}]
                </span>
              )}
            </span>
            <span>Celdas modificadas: <strong>{preview.cells_changed}</strong></span>
            {preview.columns_added.length > 0 && (
              <span className="text-secondary cursor-help underline decoration-dotted" title={preview.columns_added.join(', ')}>
                +{preview.columns_added.length} cols auditoría
              </span>
            )}
            {preview.columns_removed.length > 0 && <span className="text-warning">-{preview.columns_removed.length} cols</span>}
          </div>

          {preview.remaining_findings.length > 0 && (
            <details className="px-5 py-2.5 border-b border-border bg-surface-low text-[13px]">
              <summary className="cursor-pointer font-semibold text-ink">
                Ver {preview.remaining_findings.length} incidencias pendientes después de limpiar
              </summary>
              <ul className="mt-2 space-y-1 text-ink-muted font-mono">
                {preview.remaining_findings.map((f, i) => (
                  <li key={i}>[{f.severity}] {f.code} · {f.column} — <span className="font-sans">{f.description}</span></li>
                ))}
              </ul>
            </details>
          )}

          {preview.diff_rows.length > 0 && (
            <div className="overflow-x-auto max-h-72">
              <table className="w-full text-left border-collapse text-[13px]">
                <thead className="bg-surface-low border-b border-border text-ink-muted font-semibold sticky top-0">
                  <tr>
                    <th className="px-4 py-2 w-16">Fila</th>
                    <th className="px-4 py-2 w-36">Columna</th>
                    <th className="px-4 py-2">Antes</th>
                    <th className="px-4 py-2">Después</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border font-mono">
                  {preview.diff_rows.flatMap((row) =>
                    row.changes.map((ch, i) => (
                      <tr key={`${row.row_index}-${ch.column}-${i}`}>
                        <td className="px-4 py-1.5 text-ink-muted tabular-nums">{row.row_index}</td>
                        <td className="px-4 py-1.5 text-ink">{ch.column}</td>
                        <td className="px-4 py-1.5 bg-error-container/40 text-on-error-container line-through">{showSpaces(ch.before) || '∅'}</td>
                        <td className="px-4 py-1.5 bg-success-container/50 text-on-success-container">{showSpaces(ch.after) || '∅'}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          )}

          <div className="px-5 py-3 bg-surface-low border-t border-border flex justify-end gap-2">
            <button type="button" onClick={() => setPreview(null)} className="px-3.5 py-2 rounded-md border border-border bg-surface text-[13px] font-semibold cursor-pointer">
              Deshacer / Editar reglas
            </button>
            <button type="button" disabled={loading} onClick={runApply} className="px-4 py-2 rounded-md bg-primary text-white text-[13px] font-semibold hover:bg-primary-hover cursor-pointer">
              ✓ Guardar copia limpia
            </button>
          </div>
        </div>
      )}

      {/* Live reproducible code */}
      <details className="bg-surface border border-border rounded-lg overflow-hidden">
        <summary className="px-5 py-3.5 cursor-pointer font-display font-semibold text-sm text-ink flex items-center justify-between">
          <span>3. Código reproducible y auditoría técnica</span>
          <span className="text-[13px] font-normal text-ink-muted">Sincronizado con el backend</span>
        </summary>
        <div className="px-5 pb-5 pt-2 border-t border-border flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => setCodeTab('python')} className={`px-3 py-1 rounded-full text-[13px] font-semibold cursor-pointer ${codeTab === 'python' ? 'bg-primary text-white' : 'bg-surface-low border border-border text-ink-muted'}`}>
                Script Python (.py)
              </button>
              <button type="button" onClick={() => setCodeTab('json')} className={`px-3 py-1 rounded-full text-[13px] font-semibold cursor-pointer ${codeTab === 'json' ? 'bg-primary text-white' : 'bg-surface-low border border-border text-ink-muted'}`}>
                Plan JSON
              </button>
            </div>
            <button type="button" onClick={downloadScript} disabled={!script} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-border bg-surface text-[13px] font-semibold cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed">
              <Download size={13} /> {t('download_py')}
            </button>
          </div>
          <pre className="rounded-md border border-border bg-surface-low p-3 font-mono text-[13px] text-ink overflow-x-auto max-h-64">
{codeTab === 'python' ? script : JSON.stringify(buildPayload(), null, 2)}
          </pre>
        </div>
      </details>
    </div>
  )
}
