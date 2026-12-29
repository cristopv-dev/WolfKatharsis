import { createContext, useContext, useState, type ReactNode } from 'react'

export type Language = 'es' | 'en'

const STORAGE_KEY = 'wolfkatharsis_lang'

function detectInitialLanguage(): Language {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'es' || saved === 'en') return saved
  } catch {
    // ignore storage errors
  }
  if (typeof navigator !== 'undefined' && navigator.language?.toLowerCase().startsWith('en')) {
    return 'en'
  }
  return 'es'
}

export const RULE_TRANSLATIONS_EN: Record<string, { title: string; explanation: string }> = {
  date_preference: {
    title: 'How should these dates be read?',
    explanation: 'Some dates can be read as day/month or month/day. Choose the right format.',
  },
  fix_encoding: {
    title: 'Fix damaged characters',
    explanation: 'Some letters with accents or symbols are mis-encoded and will be repaired.',
  },
  trim_whitespace: {
    title: 'Remove extra spaces',
    explanation: 'Some cells have leading or trailing spaces and are counted as different values.',
  },
  normalize_whitespace: {
    title: 'Normalize internal spaces',
    explanation: 'Repeated spaces or line breaks inside text will be collapsed to a single space.',
  },
  normalize_unicode: {
    title: 'Unify similar symbols',
    explanation: 'Some characters look alike but are stored differently; they will be unified.',
  },
  standardize_case: {
    title: 'Write each value consistently',
    explanation: 'Uppercase/lowercase variants will be unified so they are counted together.',
  },
  normalize_columns: {
    title: 'Clean column names',
    explanation: 'Headers will be tidied up without extra spaces or symbols.',
  },
  convert_types: {
    title: 'Recognize values by their real type',
    explanation: 'Lets you calculate and sort properly. Invalid values are kept separately without loss.',
  },
  missing: {
    title: 'Flag missing information',
    explanation: 'No data is invented: missing cells are marked or handled according to your choice.',
  },
  drop_duplicates: {
    title: 'Remove duplicate rows',
    explanation: 'Exact duplicate rows will be removed so they are not counted twice.',
  },
  flag_duplicate_keys: {
    title: 'Flag possible duplicate records',
    explanation: 'Rows share the same key values. They are not deleted; please review them.',
  },
  possible_homonymy: {
    title: 'Review repeated names',
    explanation: 'They may be different people. Nothing is removed.',
  },
  range_out: {
    title: 'Review unusual values',
    explanation: 'Some numbers fall outside the expected range and should be confirmed.',
  },
  format: {
    title: 'Review invalid emails or phone numbers',
    explanation: 'Some contact values do not match the expected format.',
  },
}

const MESSAGES = {
  es: {
    nav_load: '1. Cargar datos',
    nav_diag: '2. Diagnóstico',
    nav_clean: '3. Limpiar',
    nav_export: '4. Exportar',
    nav_settings: 'Ajustes',
    nav_flow_title: 'Flujo de análisis',
    demo_data: 'Datos de prueba',
    load_dirty: 'Cargar dataset sucio',
    load_clean: 'Cargar dataset limpio',
    recent_history: 'Historial reciente',
    history_saved: 'análisis guardados · SQLite',
    header_local_badge: '100% local · Sin telemetría · No destructivo',
    rows_label: 'filas',
    cols_label: 'columnas',
    no_telemetry: 'Sin telemetría',
    btn_go_export: 'Ir a 4. Exportar →',
    btn_config_clean: 'Configurar Limpieza →',
    dropzone_title: 'Arrastra un archivo CSV o XLSX aquí',
    dropzone_sub: 'o haz clic para seleccionar desde tu equipo (máx. 50 MB)',
    repro_title: 'Preprocesamiento reproducible',
    repro_desc: 'Audita, imputa y normaliza datasets localmente. Tu archivo nunca se modifica ni se envía a servidores externos.',
    btn_select_file: 'Seleccionar archivo',
    try_no_file: 'Probar sin subir archivo',
    dirty_card_title: 'Dataset sucio (ejemplo)',
    dirty_card_desc: 'Incluye faltantes, duplicados, fechas ambiguas, espacios y tipos inválidos.',
    clean_card_title: 'Dataset limpio (referencia)',
    clean_card_desc: 'Sin incidencias detectadas; sirve como referencia de 100/100.',
    plan_title: '1. Plan de limpieza',
    plan_suggest: 'Sugerir plan automático',
    plan_guided: 'Modo guiado',
    plan_found_prefix: 'Encontramos',
    plan_found_singular: 'cosa en tu archivo',
    plan_found_plural: 'cosas en tu archivo',
    plan_counter_decision_s: 'necesita tu decisión',
    plan_counter_decision_p: 'necesitan tu decisión',
    plan_counter_modify: 'se corregirán',
    plan_counter_flag: 'solo se marcarán',
    plan_original_safe: 'Tu archivo original no se modifica.',
    section_decision: 'Necesitan tu decisión',
    section_modify: 'Se corregirá o eliminará',
    section_flag: 'Solo se marcará',
    badge_decision: 'Necesita tu decisión',
    badge_resolved: 'Resuelto',
    badge_modify: 'Modifica datos',
    badge_remove: 'Elimina filas',
    badge_flag: 'Agrega una marca',
    badge_review: 'Solo se marcará',
    step_singular: 'paso',
    step_plural: 'pasos',
    details_toggle: 'Ver detalle técnico',
    evidence_label: 'Evidencia',
    skipped_label: 'Reglas que no hicieron falta',
    advanced_settings: 'Ajustes avanzados',
    advanced_sub: 'Opciones A–D',
    preview_btn: 'Ver cómo quedará (no guarda nada)',
    ambig_title: '¿Qué contiene esta columna?',
    ambig_desc: 'Estas columnas admiten más de una interpretación. Las muestras solo se muestran aquí y nunca se incluyen en el script ni en los reportes.',
    ambig_keep: 'Dejar esta columna como está',
    ambig_keep_note: 'Si eliges «Dejar esta columna como está», no se le cambiará el nombre, pero sí se aplicará la limpieza general de texto.',
    download_py: 'Descargar .py',
  },
  en: {
    nav_load: '1. Load data',
    nav_diag: '2. Diagnostics',
    nav_clean: '3. Clean',
    nav_export: '4. Export',
    nav_settings: 'Settings',
    nav_flow_title: 'Analysis workflow',
    demo_data: 'Sample data',
    load_dirty: 'Load dirty dataset',
    load_clean: 'Load clean dataset',
    recent_history: 'Recent history',
    history_saved: 'saved analyses · SQLite',
    header_local_badge: '100% local · No telemetry · Non-destructive',
    rows_label: 'rows',
    cols_label: 'columns',
    no_telemetry: 'No telemetry',
    btn_go_export: 'Go to 4. Export →',
    btn_config_clean: 'Configure Cleaning →',
    dropzone_title: 'Drag a CSV or XLSX file here',
    dropzone_sub: 'or click to select from your computer (max 50 MB)',
    repro_title: 'Reproducible preprocessing',
    repro_desc: 'Audit, impute, and normalize datasets locally. Your file is never modified or sent to external servers.',
    btn_select_file: 'Select file',
    try_no_file: 'Try without uploading a file',
    dirty_card_title: 'Dirty dataset (example)',
    dirty_card_desc: 'Includes missing values, duplicates, ambiguous dates, extra spaces, and invalid types.',
    clean_card_title: 'Clean dataset (reference)',
    clean_card_desc: 'No issues detected; serves as a 100/100 reference.',
    plan_title: '1. Cleaning plan',
    plan_suggest: 'Suggest automatic plan',
    plan_guided: 'Guided mode',
    plan_found_prefix: 'We found',
    plan_found_singular: 'item in your file',
    plan_found_plural: 'items in your file',
    plan_counter_decision_s: 'needs your decision',
    plan_counter_decision_p: 'need your decision',
    plan_counter_modify: 'will be fixed',
    plan_counter_flag: 'will be flagged only',
    plan_original_safe: 'Your original file is never modified.',
    section_decision: 'Needs your decision',
    section_modify: 'Will be fixed or removed',
    section_flag: 'Will be flagged only',
    badge_decision: 'Needs your decision',
    badge_resolved: 'Resolved',
    badge_modify: 'Modifies data',
    badge_remove: 'Removes rows',
    badge_flag: 'Adds a flag',
    badge_review: 'Flagged only',
    step_singular: 'step',
    step_plural: 'steps',
    details_toggle: 'View technical details',
    evidence_label: 'Evidence',
    skipped_label: 'Rules not needed',
    advanced_settings: 'Advanced settings',
    advanced_sub: 'Options A–D',
    preview_btn: 'Preview result (does not save)',
    ambig_title: 'What does this column contain?',
    ambig_desc: 'These columns can be interpreted in more than one way. Samples are only shown here and never included in scripts or reports.',
    ambig_keep: 'Keep this column as is',
    ambig_keep_note: 'If you choose "Keep this column as is", its name will not change, though general text cleaning still applies.',
    download_py: 'Download .py',
  },
} as const

export type MessageKey = keyof (typeof MESSAGES)['es']

interface LanguageContextValue {
  lang: Language
  setLang: (next: Language) => void
  t: (key: MessageKey) => string
  translateRule: (ruleId: string, fallbackTitle: string, fallbackExplanation: string) => { title: string; explanation: string }
}

const LanguageContext = createContext<LanguageContextValue | null>(null)

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Language>(detectInitialLanguage)

  const setLang = (next: Language) => {
    setLangState(next)
    try {
      localStorage.setItem(STORAGE_KEY, next)
    } catch {
      // ignore storage errors
    }
  }

  const t = (key: MessageKey) => MESSAGES[lang][key]

  const translateRule = (ruleId: string, fallbackTitle: string, fallbackExplanation: string) => {
    if (lang === 'es') return { title: fallbackTitle, explanation: fallbackExplanation }
    const exact = RULE_TRANSLATIONS_EN[ruleId]
    if (exact) return exact
    const prefix = ruleId.split(':')[0]
    const byPrefix = RULE_TRANSLATIONS_EN[prefix]
    if (byPrefix) return byPrefix
    return { title: fallbackTitle, explanation: fallbackExplanation }
  }

  return (
    <LanguageContext.Provider value={{ lang, setLang, t, translateRule }}>
      {children}
    </LanguageContext.Provider>
  )
}

export function useLanguage(): LanguageContextValue {
  const ctx = useContext(LanguageContext)
  if (!ctx) {
    throw new Error('useLanguage must be used within a LanguageProvider')
  }
  return ctx
}
