import { useEffect, useMemo, useRef, useState } from 'react'
import {
  CheckCircle2,
  ChevronDown,
  Download,
  History,
  Info,
  Loader2,
  Search,
  Share,
  SlidersHorizontal,
  Table2,
  Upload,
  Verified,
  AlertTriangle,
} from 'lucide-react'
import CleaningPanel from './CleaningPanel'
import { LanguageSwitcher } from './components/LanguageSwitcher'
import { useLanguage } from './i18n'
import type {
  Finding,
  HistoryRecord,
  QualityResult,
  Severity,
} from './types'

type Step = 'cargar' | 'diagnostico' | 'limpiar' | 'exportar' | 'ajustes'

const SEV_META: Record<Severity, { label: string; dot: string; pill: string; text: string }> = {
  high: {
    label: 'Alta',
    dot: 'bg-error',
    pill: 'bg-error-container text-on-error-container',
    text: 'text-error',
  },
  medium: {
    label: 'Media',
    dot: 'bg-warning',
    pill: 'bg-warning-container text-on-warning-container',
    text: 'text-warning',
  },
  low: {
    label: 'Baja',
    dot: 'bg-tertiary',
    pill: 'bg-tertiary-container text-on-tertiary-container',
    text: 'text-tertiary',
  },
  info: {
    label: 'Info',
    dot: 'bg-border-strong',
    pill: 'bg-surface-high text-ink',
    text: 'text-ink-muted',
  },
}

const CAT_LABELS: Record<string, string> = {
  missing: 'Faltantes',
  missing_values: 'Faltantes',
  duplicates: 'Duplicados',
  data_type: 'Tipos de datos',
  data_types: 'Tipos de datos',
  consistency: 'Formato',
  constant_column: 'Constantes',
  constant: 'Constantes',
}

function catLabel(cat: string): string {
  return CAT_LABELS[cat] ?? cat
}

export default function App() {
  const [step, setStep] = useState<Step>('cargar')
  const [result, setResult] = useState<QualityResult | null>(null)
  const [history, setHistory] = useState<HistoryRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Diagnóstico state
  const [diagTab, setDiagTab] = useState<'findings' | 'profiling'>('findings')
  const [sevFilter, setSevFilter] = useState<'all' | Severity>('all')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [reviewedIds, setReviewedIds] = useState<Record<string, boolean>>({})

  // Upload ref
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const [cleanedApplied, setCleanedApplied] = useState<boolean>(false)
  const [csvDelimiter, setCsvDelimiter] = useState<';' | ','>(';')

  const refreshAux = async () => {
    try {
      const hRes = await fetch('/api/history')
      if (hRes.ok) setHistory(await hRes.json())
    } catch {
      // Backend may still be warming up
    }
  }

  useEffect(() => {
    refreshAux()
    fetch('/api/result')
      .then((r) => r.json())
      .then((d: QualityResult) => {
        if (d.has_result) {
          setResult(d)
          setSelectedId(d.findings[0]?.id ?? null)
          setStep('diagnostico')
        }
      })
      .catch(() => {})
  }, [])

  const loadDemo = async (kind: 'dirty' | 'clean') => {
    setLoading(true)
    setError(null)
    try {
      const r = await fetch(`/api/demo/${kind}`, { method: 'POST' })
      if (!r.ok) throw new Error((await r.json()).detail || 'Error al cargar demo')
      const data: QualityResult = await r.json()
      setResult(data)
      setSelectedId(data.findings[0]?.id ?? null)
      setReviewedIds({})
      setStep('diagnostico')
      refreshAux()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error inesperado')
    } finally {
      setLoading(false)
    }
  }

  const uploadFile = async (file: File) => {
    setLoading(true)
    setError(null)
    const form = new FormData()
    form.append('file', file)
    try {
      const r = await fetch('/api/analyze', { method: 'POST', body: form })
      if (!r.ok) throw new Error((await r.json()).detail || 'Error al analizar archivo')
      const data: QualityResult = await r.json()
      setResult(data)
      setSelectedId(data.findings[0]?.id ?? null)
      setReviewedIds({})
      setStep('diagnostico')
      refreshAux()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error inesperado')
    } finally {
      setLoading(false)
    }
  }

  const counts = useMemo(() => {
    const f = result?.findings ?? []
    const high = f.filter((x) => x.severity === 'high').length
    const medium = f.filter((x) => x.severity === 'medium').length
    const low = f.filter((x) => x.severity === 'low').length
    const info = f.filter((x) => x.severity === 'info').length
    const uniqueRows = new Set<number>()
    f.forEach((x) => x.row_indices.forEach((idx) => uniqueRows.add(idx)))
    return { total: f.length, high, medium, low, info, affectedRows: uniqueRows.size }
  }, [result])

  const filteredFindings = useMemo(() => {
    const f = result?.findings ?? []
    if (sevFilter === 'all') return f
    return f.filter((x) => x.severity === sevFilter)
  }, [result, sevFilter])

  const activeFinding: Finding | null = useMemo(() => {
    if (!result) return null
    return (
      result.findings.find((f) => f.id === selectedId) ??
      filteredFindings[0] ??
      result.findings[0] ??
      null
    )
  }, [result, selectedId, filteredFindings])

  const categoryBars = useMemo(() => {
    const map: Record<string, number> = {}
    for (const f of result?.findings ?? []) {
      const k = catLabel(f.category)
      map[k] = (map[k] ?? 0) + 1
    }
    return Object.entries(map).sort((a, b) => b[1] - a[1])
  }, [result])

  const missingCols = useMemo(() => {
    return (result?.column_profiles ?? [])
      .filter((c) => c.missing_count > 0)
      .sort((a, b) => b.missing_percent - a.missing_percent)
  }, [result])

  const sortedProfiles = useMemo(() => {
    return [...(result?.column_profiles ?? [])].sort((a, b) => {
      if (b.missing_percent !== a.missing_percent) return b.missing_percent - a.missing_percent
      return a.name.localeCompare(b.name)
    })
  }, [result])

  const downloadPythonScript = async () => {
    try {
      const sRes = await fetch('/api/clean/suggest', { method: 'POST' })
      const plan = sRes.ok ? await sRes.json() : {}
      const r = await fetch('/api/clean/script', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(plan),
      })
      const data = r.ok ? await r.json() : { script: '' }
      const blob = new Blob([data.script], { type: 'text/x-python;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'dqt_pipeline.py'
      a.click()
      URL.revokeObjectURL(url)
    } catch {
      setError('No se pudo generar el script Python.')
    }
  }

  const { t, lang, translateCategory, translateSeverity, translateRuleName, translateFindingText } = useLanguage()
  const [shutdownToken] = useState<string>(() => {
    try {
      const m = window.location.hash.match(/token=([^&]+)/)
      if (m) {
        const tok = decodeURIComponent(m[1])
        sessionStorage.setItem('wk_shutdown_token', tok)
        window.history.replaceState(null, '', window.location.pathname + window.location.search)
        return tok
      }
      return sessionStorage.getItem('wk_shutdown_token') || ''
    } catch {
      return ''
    }
  })
  const [appClosed, setAppClosed] = useState(false)
  const quitApp = async () => {
    if (!shutdownToken) return
    try {
      const r = await fetch('/api/shutdown', {
        method: 'POST',
        headers: { 'X-Shutdown-Token': shutdownToken },
      })
      if (r.ok) {
        setAppClosed(true)
      }
    } catch {
      setError(t('quit_error'))
    }
  }
  const clearSession = () => {
    setResult(null)
    setCleanedApplied(false)
    setError(null)
    try {
      const keepLang = localStorage.getItem('wolfkatharsis_lang')
      localStorage.clear()
      if (keepLang) localStorage.setItem('wolfkatharsis_lang', keepLang)
    } catch {
      // ignore storage errors
    }
    setStep('cargar')
  }
  const navItems: { id: Step; label: string; icon: React.ReactNode }[] = [
    { id: 'cargar', label: t('nav_load'), icon: <CheckCircle2 size={17} /> },
    { id: 'diagnostico', label: t('nav_diag'), icon: <Search size={17} /> },
    { id: 'limpiar', label: t('nav_clean'), icon: <SlidersHorizontal size={17} /> },
    { id: 'exportar', label: t('nav_export'), icon: <Share size={17} /> },
    { id: 'ajustes', label: t('nav_settings'), icon: <Info size={17} /> },
  ]

  if (appClosed) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-canvas text-ink p-6">
        <div className="bg-surface border border-border rounded-xl p-8 max-w-md text-center flex flex-col gap-2">
          <h1 className="font-display font-bold text-xl text-ink">{t('app_closed_title')}</h1>
          <p className="text-sm text-ink-muted">{t('app_closed_desc')}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-canvas text-ink">
      {/* Left Navigation Rail */}
      <aside className="w-full lg:w-64 shrink-0 bg-rail border-b lg:border-b-0 lg:border-r border-border flex flex-col justify-between p-4 gap-6">
        <div className="flex flex-col gap-6">
          {/* Brand */}
          <div className="flex items-start gap-3 pb-4 border-b border-border">
            <img
              src="/favicon.png"
              alt="WolfKatharsis"
              className="w-9 h-9 rounded-full object-cover shrink-0 border border-border"
            />
            <div className="flex flex-col gap-1 min-w-0">
              <span className="font-display font-bold text-[15px] leading-tight text-ink">
                WolfKatharsis
              </span>
              <div className="flex items-center gap-2">
                <span className="font-mono text-[13px] text-ink-muted">v2.0.0</span>
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-success-container text-on-success-container text-[13px] font-semibold">
                  <span className="w-1.5 h-1.5 rounded-full bg-success" />
                  Local-first
                </span>
              </div>
            </div>
          </div>

          {/* Steps */}
          <nav className="flex flex-col gap-1" aria-label={t('nav_flow_title')}>
            <p className="text-[13px] font-semibold uppercase tracking-wider text-ink-muted px-3 pb-1">
              {t('nav_flow_title')}
            </p>
            {navItems.map((item) => {
              const active = step === item.id
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setStep(item.id)}
                  className={`flex items-center justify-between gap-2 px-3 py-2 rounded-md text-sm font-semibold transition-colors duration-100 cursor-pointer ${
                    active
                      ? 'bg-surface border border-border text-primary'
                      : 'border border-transparent text-ink-muted hover:bg-surface-mid hover:text-ink'
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <span className={active ? 'text-primary' : item.id === 'cargar' && result ? 'text-secondary' : ''}>
                      {item.icon}
                    </span>
                    <span>{item.label}</span>
                  </span>
                  {active && <span className="w-2 h-2 rounded-full bg-primary" />}
                </button>
              )
            })}
          </nav>
        </div>

        {/* Bottom utilities */}
        <div className="flex flex-col gap-2 pt-4 border-t border-border">
          <details className="rounded-md border border-border bg-surface">
            <summary className="flex items-center justify-between px-3 py-2 cursor-pointer text-[13px] font-semibold text-ink list-none">
              <span className="flex items-center gap-2">
                <AlertTriangle size={14} className="text-ink-muted" />
                {t('demo_data')}
              </span>
              <ChevronDown size={14} className="text-ink-muted" />
            </summary>
            <div className="px-3 pb-3 pt-2 border-t border-border flex flex-col gap-2">
              <button
                type="button"
                onClick={() => loadDemo('dirty')}
                className="w-full py-1.5 px-2.5 text-[13px] font-semibold rounded border border-border bg-surface-low hover:bg-surface-mid cursor-pointer"
              >
                {t('load_dirty')}
              </button>
              <button
                type="button"
                onClick={() => loadDemo('clean')}
                className="w-full py-1.5 px-2.5 text-[13px] font-semibold rounded border border-border bg-surface-low hover:bg-surface-mid cursor-pointer"
              >
                {t('load_clean')}
              </button>
            </div>
          </details>

          <details className="rounded-md border border-border bg-surface">
            <summary className="flex items-center justify-between px-3 py-2 cursor-pointer text-[13px] font-semibold text-ink list-none">
              <span className="flex items-center gap-2">
                <History size={14} className="text-ink-muted" />
                {t('recent_history')}
              </span>
              <ChevronDown size={14} className="text-ink-muted" />
            </summary>
            <div className="px-3 pb-3 pt-2 border-t border-border text-[13px] text-ink-muted font-mono tabular-nums">
              {history.length} {t('history_saved')}
            </div>
          </details>
        </div>
      </aside>

      {/* Main Workspace */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Context Header */}
        <header className="bg-surface border-b border-border px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-1">
            {result ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-[13px] text-ink-muted bg-surface-low border border-border px-2 py-0.5 rounded">
                  {result.file_name}
                </span>
                <span className="text-[13px] text-ink-muted tabular-nums">
                  {result.rows} {t('rows_label')} × {result.columns} {t('cols_label')} · {t('no_telemetry')}
                </span>
                {Object.keys(result.schema_mapping?.mapping ?? {}).length > 0 && (
                  <details className="basis-full text-[13px] text-ink-muted">
                    <summary className="cursor-pointer">
                      {t('semantic_mapping_label')} (
                      {Object.keys(result.schema_mapping?.mapping ?? {}).length} {t('cols_label')})
                    </summary>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {Object.entries(result.schema_mapping?.mapping ?? {}).map(
                        ([source, target]) => {
                          const confidence = result.schema_mapping?.confidence?.[source];
                          return (
                            <code
                              key={source}
                              className="rounded border border-border bg-surface-low px-1.5 py-0.5"
                            >
                              {source} → {target}
                              {confidence !== undefined &&
                                ` (${Math.round(confidence * 100)}%)`}
                            </code>
                          );
                        },
                      )}
                    </div>
                    <span className="mt-1 block">
                      Inferencia offline · {result.schema_mapping?.method} · cabecera fila{" "}
                      {result.schema_mapping?.header_row} · resúmenes retirados{" "}
                      {result.schema_mapping?.summary_rows_removed}
                    </span>
                  </details>
                )}
              </div>
            ) : (
              <span className="font-mono text-[13px] text-ink-muted">
                {t('header_local_badge')}
              </span>
            )}
            <h1 className="font-display font-bold text-2xl tracking-tight text-ink">
              {step === 'cargar' && t('header_step_load')}
              {step === 'diagnostico' && t('header_step_diag')}
              {step === 'limpiar' && t('header_step_clean')}
              {step === 'exportar' && t('header_step_export')}
              {step === 'ajustes' && t('header_step_settings')}
            </h1>
          </div>

          {result && (
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-md bg-secondary-container border border-border text-on-secondary-container">
                <Verified size={16} />
                <span className="text-[13px] font-semibold">Quality Score</span>
                <span className="font-display font-bold text-sm tabular-nums">
                  {result.components.score.toFixed(1)}/100
                </span>
              </div>
              <button
                type="button"
                onClick={() => setStep('exportar')}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md bg-surface border border-border text-sm font-semibold text-ink hover:bg-surface-low transition-colors cursor-pointer"
              >
                <Download size={15} className="text-primary" />
                {t('btn_export_report')}
              </button>
              {step === 'limpiar' ? (
                <button
                  type="button"
                  disabled={!cleanedApplied}
                  onClick={() => setStep('exportar')}
                  title={cleanedApplied ? 'Continuar al reporte' : 'Aplica una limpieza en copia primero'}
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md bg-primary text-white text-sm font-semibold hover:bg-primary-hover disabled:opacity-45 disabled:cursor-not-allowed transition-colors cursor-pointer"
                >
                  {t('btn_go_export')}
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setStep('limpiar')}
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md bg-primary text-white text-sm font-semibold hover:bg-primary-hover transition-colors cursor-pointer"
                >
                  {t('btn_config_clean')}
                </button>
              )}
            </div>
          )}
          <div className="ml-auto flex items-center gap-2">
            {result && (
              <button
                type="button"
                onClick={clearSession}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-border bg-surface text-[13px] font-semibold text-ink-muted hover:text-error hover:border-error/40 transition-colors cursor-pointer"
              >
                {t('clear_session')}
              </button>
            )}
            <LanguageSwitcher />
            {shutdownToken && (
              <button
                type="button"
                onClick={quitApp}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-border bg-surface text-[13px] font-semibold text-ink-muted hover:text-error hover:border-error/40 transition-colors cursor-pointer"
              >
                {t('quit_app')}
              </button>
            )}
          </div>
        </header>

        {/* Content Area */}
        <main className="flex-1 p-6 max-w-[1320px] w-full flex flex-col gap-6">
          {error && (
            <div className="rounded-md border border-error bg-error-container text-on-error-container px-4 py-3 text-sm font-medium">
              {error}
            </div>
          )}

          {loading && (
            <div className="rounded-md border border-border bg-surface px-4 py-3 flex items-center gap-2 text-sm text-ink-muted">
              <Loader2 size={16} className="animate-spin text-primary" />
              Analizando dataset localmente…
            </div>
          )}

          {/* STEP 1: CARGAR DATOS */}
          {step === 'cargar' && (
            <div className="flex flex-col gap-6">
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
                <div
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault()
                    const f = e.dataTransfer.files?.[0]
                    if (f) uploadFile(f)
                  }}
                  onClick={() => fileInputRef.current?.click()}
                  className="lg:col-span-8 bg-surface border-2 border-dashed border-border rounded-lg p-10 flex flex-col items-center justify-center text-center gap-3 cursor-pointer hover:bg-surface-low transition-colors"
                >
                  <div className="w-11 h-11 rounded-full bg-surface-low border border-border flex items-center justify-center text-primary">
                    <Upload size={20} />
                  </div>
                  <div>
                    <p className="font-display font-semibold text-base text-ink">
                      {t('dropzone_title')}
                    </p>
                    <p className="text-sm text-ink-muted mt-1">
                      {t('dropzone_sub')}
                    </p>
                  </div>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".csv,.xlsx"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) uploadFile(f)
                    }}
                  />
                </div>

                <div className="lg:col-span-4 bg-surface border border-border rounded-lg p-5 flex flex-col justify-between gap-4">
                  <div className="flex flex-col gap-2">
                    <h2 className="font-display font-semibold text-base text-ink">
                      {t('repro_title')}
                    </h2>
                    <p className="text-sm text-ink-muted leading-relaxed">
                      {t('repro_desc')}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="w-full py-2.5 px-4 rounded-md bg-primary text-white text-sm font-semibold hover:bg-primary-hover transition-colors cursor-pointer"
                  >
                    {t('btn_select_file')}
                  </button>
                </div>
              </div>

              {result && (
                <div className="rounded-lg border border-border bg-success-container text-on-success-container px-4 py-3 flex flex-wrap items-center justify-between gap-3">
                  <span className="text-sm">
                    Dataset listo: <strong className="font-mono">{result.file_name}</strong> ({result.rows} filas × {result.columns} columnas · Score {result.components.score.toFixed(1)}/100)
                  </span>
                  <button
                    type="button"
                    onClick={() => setStep('diagnostico')}
                    className="text-sm font-semibold underline cursor-pointer"
                  >
                    {t('go_to_diag')}
                  </button>
                </div>
              )}

              <div>
                <h2 className="font-display font-semibold text-lg text-ink mb-3">
                  {t('try_no_file')}
                </h2>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="bg-surface border border-border rounded-lg p-5 flex flex-col justify-between gap-4">
                    <div>
                      <h3 className="font-display font-semibold text-base text-ink">
                        {t('dirty_card_title')}
                      </h3>
                      <p className="text-sm text-ink-muted mt-1">
                        {t('dirty_card_desc')}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => loadDemo('dirty')}
                      className="self-start px-4 py-2 rounded-md border border-border bg-surface-low hover:bg-surface-mid text-sm font-semibold text-ink cursor-pointer"
                    >
                      Cargar dataset sucio
                    </button>
                  </div>
                  <div className="bg-surface border border-border rounded-lg p-5 flex flex-col justify-between gap-4">
                    <div>
                      <h3 className="font-display font-semibold text-base text-ink">
                        {t('clean_card_title')}
                      </h3>
                      <p className="text-sm text-ink-muted mt-1">
                        {t('clean_card_desc')}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => loadDemo('clean')}
                      className="self-start px-4 py-2 rounded-md border border-border bg-surface-low hover:bg-surface-mid text-sm font-semibold text-ink cursor-pointer"
                    >
                      Cargar dataset limpio
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* STEP 2: DIAGNÓSTICO */}
          {step === 'diagnostico' && !result && (
            <div className="bg-surface border border-dashed border-border rounded-lg p-10 text-center">
              <p className="font-display font-semibold text-base text-ink">
                {t('empty_diag_title')}
              </p>
              <p className="text-sm text-ink-muted mt-1 mb-4">
                {t('empty_diag_desc')}
              </p>
              <button
                type="button"
                onClick={() => loadDemo('dirty')}
                className="px-4 py-2 rounded-md bg-primary text-white text-sm font-semibold hover:bg-primary-hover cursor-pointer"
              >
                {t('empty_diag_btn')}
              </button>
            </div>
          )}

          {step === 'diagnostico' && result && (
            <>
              {/* 5-KPI Strip */}
              <section className="grid grid-cols-2 lg:grid-cols-5 gap-4">
                {[
                  { label: t('kpi_total_issues'), value: counts.total, note: `${counts.total} ${t('kpi_in_full_analysis')}`, color: 'text-ink', dot: 'bg-border-strong' },
                  { label: t('kpi_high'), value: counts.high, note: t('kpi_high_note'), color: 'text-error', dot: 'bg-error' },
                  { label: t('kpi_medium'), value: counts.medium, note: t('kpi_medium_note'), color: 'text-warning', dot: 'bg-warning' },
                  { label: t('kpi_low'), value: counts.low, note: t('kpi_low_note'), color: 'text-tertiary', dot: 'bg-tertiary' },
                  { label: t('kpi_affected_rows'), value: counts.affectedRows, note: `${result.rows} ${t('kpi_of_total_rows')}`, color: 'text-ink', dot: 'bg-secondary' },
                ].map((k) => (
                  <article
                    key={k.label}
                    className="bg-surface border border-border rounded-lg p-4 flex flex-col justify-between gap-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-semibold uppercase tracking-wide text-ink-muted">
                        {k.label}
                      </span>
                      <span className={`w-2.5 h-2.5 rounded-full ${k.dot}`} />
                    </div>
                    <div>
                      <p className={`font-display font-bold text-3xl tabular-nums ${k.color}`}>
                        {k.value}
                      </p>
                      <p className="text-[13px] text-ink-muted mt-0.5">{k.note}</p>
                    </div>
                  </article>
                ))}
              </section>

              {/* Proportional Severity Bar */}
              <section className="bg-surface border border-border rounded-lg p-5 flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="font-display font-semibold text-base text-ink">
                      {t('sev_dist_title')}
                    </h2>
                    <p className="text-[13px] text-ink-muted">
                      {t('sev_dist_sub')} ({counts.total})
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-4 text-[13px] font-semibold tabular-nums">
                    <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-error" />{t('sev_high')} ({counts.high})</span>
                    <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-warning" />{t('sev_medium')} ({counts.medium})</span>
                    <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-tertiary" />{t('sev_low')} ({counts.low})</span>
                    <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-border-strong" />{t('sev_info')} ({counts.info})</span>
                  </div>
                </div>
                <div className="w-full h-3 rounded-full overflow-hidden flex gap-0.5 bg-surface-low">
                  {counts.total > 0 && (
                    <>
                      <div className="bg-error h-full" style={{ width: `${(counts.high / counts.total) * 100}%` }} />
                      <div className="bg-warning h-full" style={{ width: `${(counts.medium / counts.total) * 100}%` }} />
                      <div className="bg-tertiary h-full" style={{ width: `${(counts.low / counts.total) * 100}%` }} />
                      <div className="bg-border-strong h-full" style={{ width: `${(counts.info / counts.total) * 100}%` }} />
                    </>
                  )}
                </div>
              </section>

              {/* 2-Column Charts */}
              <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <article className="bg-surface border border-border rounded-lg p-5 flex flex-col gap-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="font-display font-semibold text-base text-ink">
                        {t('cat_title')}
                      </h2>
                      <p className="text-[13px] text-ink-muted">{t('cat_sub')}</p>
                    </div>
                    <span className="font-mono text-[13px] text-ink-muted">n = {counts.total}</span>
                  </div>
                  <div className="flex flex-col gap-3">
                    {categoryBars.length === 0 ? (
                      <p className="text-sm text-ink-muted">{t('cat_empty')}</p>
                    ) : (
                      categoryBars.map(([label, val]) => {
                        const max = categoryBars[0][1] || 1
                        return (
                          <div key={label} className="grid grid-cols-12 items-center gap-3">
                            <span className="col-span-4 text-[13px] text-ink truncate">{translateCategory(label)}</span>
                            <div className="col-span-7 h-2.5 rounded-full bg-surface-low overflow-hidden">
                              <div className="h-full rounded-full bg-primary" style={{ width: `${(val / max) * 100}%` }} />
                            </div>
                            <span className="col-span-1 font-mono text-[13px] text-right tabular-nums">{val}</span>
                          </div>
                        )
                      })
                    )}
                  </div>
                </article>

                <article className="bg-surface border border-border rounded-lg p-5 flex flex-col gap-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="font-display font-semibold text-base text-ink">
                        {t('miss_title')}
                      </h2>
                      <p className="text-[13px] text-ink-muted">{t('miss_sub')} {result.rows}</p>
                    </div>
                    <span className="font-mono text-[13px] text-ink-muted">
                      {missingCols.length} / {result.columns} cols
                    </span>
                  </div>
                  <div className="flex flex-col gap-3">
                    {missingCols.length === 0 ? (
                      <p className="text-sm text-ink-muted">{t('miss_empty')}</p>
                    ) : (
                      missingCols.slice(0, 6).map((c) => (
                        <div key={c.name} className="flex flex-col gap-1">
                          <div className="flex justify-between text-[13px]">
                            <span className="font-mono text-ink">{c.name}</span>
                            <span className="font-mono text-ink-muted tabular-nums">
                              {c.missing_count} {t('cells_word')} · {c.missing_percent.toFixed(2)}%
                            </span>
                          </div>
                          <div className="w-full h-2.5 rounded-full bg-surface-low overflow-hidden">
                            <div className="h-full rounded-full bg-secondary" style={{ width: `${Math.min(c.missing_percent, 100)}%` }} />
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </article>
              </section>

              {/* Tabs + Master-Detail */}
              <section className="flex flex-col gap-4">
                <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border">
                  <div className="flex items-center gap-6">
                    <button
                      type="button"
                      onClick={() => setDiagTab('findings')}
                      className={`pb-3 text-sm font-semibold border-b-2 transition-colors cursor-pointer ${
                        diagTab === 'findings'
                          ? 'border-primary text-primary'
                          : 'border-transparent text-ink-muted hover:text-ink'
                      }`}
                    >
                      {t('tab_findings')} ({counts.total})
                    </button>
                    <button
                      type="button"
                      onClick={() => setDiagTab('profiling')}
                      className={`pb-3 text-sm font-semibold border-b-2 transition-colors cursor-pointer ${
                        diagTab === 'profiling'
                          ? 'border-primary text-primary'
                          : 'border-transparent text-ink-muted hover:text-ink'
                      }`}
                    >
                      {t('tab_profiling')} ({result.columns})
                    </button>
                  </div>

                  {diagTab === 'findings' && (
                    <div className="flex flex-wrap items-center gap-2 pb-2">
                      {(
                        [
                          ['all', `${t('filter_all')} (${counts.total})`],
                          ['high', `${t('sev_high')} (${counts.high})`],
                          ['medium', `${t('sev_medium')} (${counts.medium})`],
                          ['low', `${t('sev_low')} (${counts.low})`],
                        ] as const
                      ).map(([val, label]) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => setSevFilter(val)}
                          className={`px-3 py-1 rounded-full text-[13px] font-semibold transition-colors cursor-pointer ${
                            sevFilter === val
                              ? 'bg-primary text-white'
                              : 'bg-surface border border-border text-ink-muted hover:bg-surface-low'
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {diagTab === 'findings' ? (
                  <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
                    {/* Table (7 cols) */}
                    <div className="xl:col-span-7 bg-surface border border-border rounded-lg overflow-hidden overflow-x-auto">
                      <table className="w-full text-left border-collapse">
                        <thead className="bg-surface-low border-b border-border text-[13px] font-semibold text-ink-muted">
                          <tr>
                            <th className="px-4 py-3">{t('th_code')}</th>
                            <th className="px-4 py-3">{t('th_severity')}</th>
                            <th className="px-4 py-3">{t('th_rule')}</th>
                            <th className="px-4 py-3">{t('th_column')}</th>
                            <th className="px-4 py-3 text-right">{t('th_rows')}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border text-sm">
                          {filteredFindings.map((f) => {
                            const meta = SEV_META[f.severity] ?? SEV_META.info
                            const selected = activeFinding?.id === f.id
                            return (
                              <tr
                                key={f.id}
                                onClick={() => setSelectedId(f.id)}
                                className={`cursor-pointer transition-colors duration-100 ${
                                  selected ? 'bg-surface-mid' : 'hover:bg-surface-low'
                                }`}
                              >
                                <td className="px-4 py-3 font-mono text-[13px] text-primary">
                                  {f.id.slice(0, 12)}
                                </td>
                                <td className="px-4 py-3">
                                  <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[13px] font-semibold ${meta.pill}`}>
                                    <span className={`w-1.5 h-1.5 rounded-full ${meta.dot}`} />
                                    {translateSeverity(meta.label)}
                                  </span>
                                </td>
                                <td className="px-4 py-3 text-ink">{translateRuleName(f.rule)}</td>
                                <td className="px-4 py-3 font-mono text-[13px] text-ink">{f.column}</td>
                                <td className="px-4 py-3 font-mono text-[13px] text-right tabular-nums">
                                  {f.affected_count}
                                </td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>

                    {/* Inspector (5 cols) */}
                    {activeFinding && (
                      <aside className="xl:col-span-5 bg-surface border border-border rounded-lg p-5 flex flex-col gap-4">
                        <div className="flex flex-col gap-2 pb-3 border-b border-border">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-[13px] text-primary">{activeFinding.id}</span>
                            <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[13px] font-semibold ${SEV_META[activeFinding.severity].pill}`}>
                              <span className={`w-1.5 h-1.5 rounded-full ${SEV_META[activeFinding.severity].dot}`} />
                              {translateSeverity(SEV_META[activeFinding.severity].label)}
                            </span>
                          </div>
                          <h3 className="font-display font-semibold text-lg text-ink leading-snug">
                            {translateRuleName(activeFinding.rule)} {lang === 'en' ? 'in' : 'en'} {activeFinding.column}
                          </h3>
                        </div>

                        <div>
                          <h4 className="text-[13px] font-semibold uppercase tracking-wide text-ink-muted mb-1">
                            {t('finding_why')}
                          </h4>
                          <p className="text-sm text-ink leading-relaxed">
                            {translateFindingText(activeFinding.explanation || activeFinding.description)}
                          </p>
                        </div>

                        <div>
                          <h4 className="text-[13px] font-semibold uppercase tracking-wide text-ink-muted mb-1">
                            {t('finding_rec')}
                          </h4>
                          <p className="text-sm text-ink leading-relaxed">
                            {translateFindingText(activeFinding.recommendation)}
                          </p>
                        </div>

                        <details className="rounded-md border border-border bg-surface-low">
                          <summary className="px-3 py-2 text-[13px] font-semibold text-ink cursor-pointer">
                            {t('finding_tech')}
                          </summary>
                          <div className="px-3 pb-3 pt-2 border-t border-border font-mono text-[13px] text-ink-muted space-y-1">
                            <div>code={activeFinding.code}</div>
                            <div>
                              filas={activeFinding.row_indices.length ? `[${activeFinding.row_indices.slice(0, 20).join(', ')}]` : 'N/A'}
                            </div>
                          </div>
                        </details>

                        <div className="rounded-md bg-warning-container text-on-warning-container p-3 flex items-start gap-2 text-[13px]">
                          <Info size={15} className="shrink-0 mt-0.5" />
                          <span>
                            <strong>{t('reviewed_note_title')}</strong> {t('reviewed_note_body')}
                          </span>
                        </div>

                        <div className="flex items-center justify-between pt-3 border-t border-border">
                          <span className="text-[13px] text-ink-muted">
                            {t('status_label')}: {reviewedIds[activeFinding.id] ? t('status_reviewed') : t('status_pending')}
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setReviewedIds((prev) => ({
                                ...prev,
                                [activeFinding.id]: !prev[activeFinding.id],
                              }))
                            }
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-border bg-surface hover:bg-surface-low text-[13px] font-semibold text-ink cursor-pointer"
                          >
                            <CheckCircle2 size={14} className="text-secondary" />
                            {reviewedIds[activeFinding.id] ? t('btn_unmark_reviewed') : t('btn_mark_reviewed')}
                          </button>
                        </div>
                      </aside>
                    )}
                  </div>
                ) : (
                  <div className="bg-surface border border-border rounded-lg overflow-hidden overflow-x-auto">
                    <table className="w-full text-left border-collapse">
                      <thead className="bg-surface-low border-b border-border text-[13px] font-semibold text-ink-muted">
                        <tr>
                          <th className="px-4 py-3">{t('th_column')}</th>
                          <th className="px-4 py-3">{t('th_status')}</th>
                          <th className="px-4 py-3">{t('th_type')}</th>
                          <th className="px-4 py-3 text-right">{t('th_records')}</th>
                          <th className="px-4 py-3 text-right">{t('th_missing')}</th>
                          <th className="px-4 py-3 text-right">{t('th_missing_pct')}</th>
                          <th className="px-4 py-3 text-right">{t('th_unique')}</th>
                          <th className="px-4 py-3">{t('th_min')}</th>
                          <th className="px-4 py-3">{t('th_max')}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border text-sm">
                        {sortedProfiles.map((c) => {
                          const hasNulls = c.missing_count > 0
                          return (
                            <tr key={c.name} className="hover:bg-surface-low">
                              <td className="px-4 py-2.5 font-mono text-[13px]">{c.name}</td>
                              <td className="px-4 py-2.5">
                                {hasNulls ? (
                                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[13px] font-semibold bg-warning-container text-on-warning-container tabular-nums">
                                    <span className="w-1.5 h-1.5 rounded-full bg-warning" />
                                    Nulos ({c.missing_percent.toFixed(1)}%)
                                  </span>
                                ) : (
                                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[13px] font-semibold bg-success-container text-on-success-container">
                                    <span className="w-1.5 h-1.5 rounded-full bg-success" />
                                    {t('label_valid')}
                                  </span>
                                )}
                              </td>
                              <td className="px-4 py-2.5 text-[13px]">{c.inferred_type}</td>
                              <td className="px-4 py-2.5 font-mono text-[13px] text-right tabular-nums">{c.row_count}</td>
                              <td className="px-4 py-2.5 font-mono text-[13px] text-right tabular-nums">{c.missing_count}</td>
                              <td className="px-4 py-2.5 font-mono text-[13px] text-right tabular-nums">{c.missing_percent.toFixed(2)}%</td>
                              <td className="px-4 py-2.5 font-mono text-[13px] text-right tabular-nums">{c.unique_count}</td>
                              <td className="px-4 py-2.5 font-mono text-[13px] text-ink-muted">{c.min_value ?? '—'}</td>
                              <td className="px-4 py-2.5 font-mono text-[13px] text-ink-muted">{c.max_value ?? '—'}</td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          )}

          {/* STEP 3: LIMPIAR */}
          {step === 'limpiar' && (
            <CleaningPanel
              result={result}
              cleanedApplied={cleanedApplied}
              onApplied={(newRes) => {
                setResult(newRes)
                setSelectedId(newRes.findings[0]?.id ?? null)
                setCleanedApplied(true)
              }}
              onGoExport={() => setStep('exportar')}
            />
          )}

          {/* STEP 4: EXPORTAR */}
          {step === 'exportar' && (
            <div className="bg-surface border border-border rounded-lg p-6 flex flex-col gap-5">
              <div>
                <h2 className="font-display font-semibold text-lg text-ink">
                  {t('export_title')}
                </h2>
                <p className="text-sm text-ink-muted mt-1">
                  {t('export_desc')}
                </p>
              </div>
              <div className="rounded-md border border-border bg-surface-low p-4 text-[13px] text-ink-muted">
                <strong className="text-ink">{t('export_formula_label')}</strong>{' '}
                <code className="font-mono text-ink">Q = 100 × (1 − 0.25N − 0.30D − 0.35T − 0.10C)</code>
              </div>
              <div className="flex flex-wrap gap-3">
                <label className="inline-flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm text-ink">
                  {t('export_csv_label')}
                  <select
                    aria-label="CSV delimiter"
                    value={csvDelimiter}
                    onChange={(event) => setCsvDelimiter(event.target.value === ';' ? ';' : ',')}
                    className="rounded border border-border bg-surface px-2 py-1"
                  >
                    <option value=";">{t('export_semicolon')}</option>
                    <option value=",">{t('export_comma')}</option>
                  </select>
                </label>
                <a
                  href={result ? `/api/export/cleaned?delimiter=${encodeURIComponent(csvDelimiter)}` : undefined}
                  download
                  className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-md text-sm font-semibold ${
                    result
                      ? 'bg-secondary text-white hover:opacity-90'
                      : 'bg-surface-mid text-ink-muted pointer-events-none'
                  }`}
                >
                  <Download size={16} />
                  {t('export_btn_csv')}
                </a>
                <a
                  href={result ? '/api/export/html' : undefined}
                  className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-md text-sm font-semibold ${
                    result
                      ? 'bg-primary text-white hover:bg-primary-hover'
                      : 'bg-surface-mid text-ink-muted pointer-events-none'
                  }`}
                >
                  <Download size={16} />
                  {t('export_btn_html')}
                </a>
                <a
                  href={result ? '/api/export/excel' : undefined}
                  className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-md border border-border text-sm font-semibold ${
                    result
                      ? 'bg-surface text-ink hover:bg-surface-low'
                      : 'bg-surface-mid text-ink-muted pointer-events-none'
                  }`}
                >
                  <Table2 size={16} className="text-secondary" />
                  {t('export_btn_excel')}
                </a>
                <button
                  type="button"
                  onClick={downloadPythonScript}
                  className="inline-flex items-center gap-2 px-4 py-2.5 rounded-md border border-border bg-surface text-ink hover:bg-surface-low text-sm font-semibold cursor-pointer"
                >
                  <Download size={16} className="text-primary" />
                  {t('export_btn_py')}
                </button>
              </div>
            </div>
          )}

          {/* AJUSTES */}
          {step === 'ajustes' && (
            <div className="flex flex-col gap-6">
              <div className="bg-surface border border-border rounded-lg p-5 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h2 className="font-display font-semibold text-base text-ink">
                    {t('settings_engine_title')}
                  </h2>
                  <p className="text-sm text-ink-muted mt-0.5">
                    {t('settings_engine_limits')}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={clearSession}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-border bg-surface text-[13px] font-semibold text-ink-muted hover:text-error hover:border-error/40 transition-colors cursor-pointer"
                  >
                    {t('clear_session')}
                  </button>
                  <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-success-container text-on-success-container text-[13px] font-semibold">
                    <span className="w-1.5 h-1.5 rounded-full bg-success" />
                    Local · SQLite
                  </span>
                </div>
              </div>

              <div className="bg-surface border border-border rounded-lg overflow-hidden">
                <div className="px-5 py-4 border-b border-border">
                  <h2 className="font-display font-semibold text-base text-ink">
                    {t('settings_history_title')} ({history.length})
                  </h2>
                </div>
                {history.length === 0 ? (
                  <p className="p-5 text-sm text-ink-muted">{t('settings_history_empty')}</p>
                ) : (
                  <table className="w-full text-left border-collapse">
                    <thead className="bg-surface-low border-b border-border text-[13px] font-semibold text-ink-muted">
                      <tr>
                        <th className="px-4 py-3">{t('th_date')}</th>
                        <th className="px-4 py-3">{t('th_file')}</th>
                        <th className="px-4 py-3 text-right">{t('th_rows_cols')}</th>
                        <th className="px-4 py-3 text-right">{t('th_score')}</th>
                        <th className="px-4 py-3 text-right">{t('th_issues')}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border text-sm">
                      {history.map((h) => (
                        <tr key={h.id} className="hover:bg-surface-low">
                          <td className="px-4 py-2.5 font-mono text-[13px] text-ink-muted">
                            {h.analyzed_at.replace('T', ' ').slice(0, 19)}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[13px]">{h.file_name}</td>
                          <td className="px-4 py-2.5 font-mono text-[13px] text-right tabular-nums">
                            {h.rows} × {h.columns}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[13px] text-right tabular-nums">
                            {h.score.toFixed(1)}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[13px] text-right tabular-nums">
                            {h.issues_count}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  )
}
