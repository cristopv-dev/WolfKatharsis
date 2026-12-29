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
    clear_session: 'Limpiar sesión',
    header_step_load: '1. Cargar datos',
    header_step_diag: '2. Diagnóstico de calidad',
    header_step_clean: '3. Limpiar y planificar',
    header_step_export: '4. Exportar reporte',
    header_step_settings: 'Ajustes',
    semantic_mapping_label: 'Mapeo semántico local',
    btn_export_report: 'Exportar reporte',
    kpi_total_issues: 'Total incidencias',
    kpi_high: 'Alta / Crítica',
    kpi_medium: 'Media',
    kpi_low: 'Baja',
    kpi_affected_rows: 'Filas afectadas',
    kpi_in_full_analysis: 'en análisis completo',
    kpi_high_note: 'Severidad alta del motor',
    kpi_medium_note: 'Requiere revisión',
    kpi_low_note: 'Inconsistencias menores',
    kpi_of_total_rows: 'filas totales',
    sev_dist_title: 'Distribución por severidad',
    sev_dist_sub: 'Proporción de hallazgos detectados en el conjunto activo.',
    sev_high: 'Alta',
    sev_medium: 'Media',
    sev_low: 'Baja',
    sev_info: 'Info',
    cat_title: 'Incidencias por categoría',
    cat_sub: 'Agrupación de reglas disparadas',
    cat_empty: 'Sin incidencias detectadas.',
    miss_title: 'Valores faltantes por columna',
    miss_sub: 'Porcentaje de celdas nulas sobre',
    miss_empty: 'Todas las columnas tienen 0% de valores faltantes.',
    code_audit_title: '3. Código reproducible y auditoría técnica',
    code_audit_synced: 'Sincronizado con el backend',
    export_title: 'Exportar reporte y código reproducible',
    export_desc: 'Los reportes de metadatos (HTML/Excel) nunca incluyen valores de celdas originales; la descarga de CSV limpio sí exporta los registros transformados.',
    export_formula_label: 'Fórmula del Quality Score:',
    export_csv_label: 'CSV para Excel (UTF-8 con BOM)',
    export_semicolon: 'Punto y coma (;)',
    export_comma: 'Coma (,)',
    export_btn_csv: 'Descargar CSV limpio',
    export_btn_html: 'Descargar reporte HTML',
    export_btn_excel: 'Descargar reporte Excel (.xlsx)',
    export_btn_py: 'Exportar Script Python (.py)',
    settings_engine_title: 'Estado del motor local',
    settings_engine_limits: 'Límites activos: 50 MB / 1M filas · Retención: 90 días · Sin telemetría.',
    settings_history_title: 'Historial de análisis',
    settings_history_empty: 'Aún no hay análisis guardados.',
    th_date: 'Fecha',
    th_file: 'Archivo',
    th_rows_cols: 'Filas × Cols',
    th_score: 'Score',
    th_issues: 'Incidencias',
    empty_diag_title: 'Aún no hay un análisis activo',
    empty_diag_desc: 'Carga un CSV/XLSX o prueba un dataset sintético para ver el diagnóstico.',
    empty_diag_btn: 'Cargar dataset de ejemplo',
    quit_app: 'Salir',
    app_closed_title: 'WolfKatharsis se cerró',
    app_closed_desc: 'El servidor local se detuvo de forma segura. Ya puedes cerrar esta pestaña.',
    quit_error: 'No se pudo cerrar la aplicación.',
    go_to_diag: 'Ir a 2. Diagnóstico →',
    th_code: 'Código',
    th_unique: 'Únicos',
    th_min: 'Mínimo',
    th_max: 'Máximo',
    label_valid: 'Válido',
    finding_why: 'Por qué puede afectar la calidad',
    finding_rec: 'Recomendación',
    finding_tech: 'Información técnica y filas afectadas',
    btn_unmark_reviewed: 'Quitar revisión',
    btn_mark_reviewed: 'Marcar como revisada',
    tab_findings: 'Incidencias',
    tab_profiling: 'Perfilado de columnas',
    filter_all: 'Todas',
    th_severity: 'Severidad',
    th_rule: 'Regla',
    th_column: 'Columna',
    th_rows: 'Filas',
    th_status: 'Estado',
    th_type: 'Tipo',
    th_records: 'Registros',
    th_missing: 'Faltantes',
    th_missing_pct: '% Faltantes',
    reviewed_note_title: 'Revisada ≠ corregida.',
    reviewed_note_body: 'Marcar una incidencia registra validación analítica; no modifica el archivo original.',
    status_label: 'Estado',
    status_reviewed: 'Revisada',
    status_pending: 'Pendiente',
    cells_word: 'celdas',
    exec_order: 'Orden de ejecución: Texto → Tipos → Faltantes → Deduplicación → Columnas constantes.',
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
    clear_session: 'Clear session',
    header_step_load: '1. Load data',
    header_step_diag: '2. Quality Diagnostics',
    header_step_clean: '3. Clean & plan',
    header_step_export: '4. Export Report',
    header_step_settings: 'Settings',
    semantic_mapping_label: 'Local semantic mapping',
    btn_export_report: 'Export report',
    kpi_total_issues: 'Total issues',
    kpi_high: 'High / Critical',
    kpi_medium: 'Medium',
    kpi_low: 'Low',
    kpi_affected_rows: 'Affected rows',
    kpi_in_full_analysis: 'in full analysis',
    kpi_high_note: 'High engine severity',
    kpi_medium_note: 'Needs review',
    kpi_low_note: 'Minor inconsistencies',
    kpi_of_total_rows: 'total rows',
    sev_dist_title: 'Severity distribution',
    sev_dist_sub: 'Proportion of findings detected in the active dataset.',
    sev_high: 'High',
    sev_medium: 'Medium',
    sev_low: 'Low',
    sev_info: 'Info',
    cat_title: 'Issues by category',
    cat_sub: 'Triggered rules grouped by category',
    cat_empty: 'No issues detected.',
    miss_title: 'Missing values by column',
    miss_sub: 'Percentage of null cells across',
    miss_empty: 'All columns have 0% missing values.',
    code_audit_title: '3. Reproducible code & technical audit',
    code_audit_synced: 'Synced with backend',
    export_title: 'Export report & reproducible code',
    export_desc: 'Metadata reports (HTML/Excel) never include raw cell values; the clean CSV download exports transformed records.',
    export_formula_label: 'Quality Score formula:',
    export_csv_label: 'CSV for Excel (UTF-8 with BOM)',
    export_semicolon: 'Semicolon (;)',
    export_comma: 'Comma (,)',
    export_btn_csv: 'Download clean CSV',
    export_btn_html: 'Download HTML report',
    export_btn_excel: 'Download Excel report (.xlsx)',
    export_btn_py: 'Export Python Script (.py)',
    settings_engine_title: 'Local engine status',
    settings_engine_limits: 'Active limits: 50 MB / 1M rows · Retention: 90 days · No telemetry',
    settings_history_title: 'Analysis history',
    settings_history_empty: 'No saved analyses yet.',
    th_date: 'Date',
    th_file: 'File',
    th_rows_cols: 'Rows × Cols',
    th_score: 'Score',
    th_issues: 'Issues',
    empty_diag_title: 'No active analysis yet',
    empty_diag_desc: 'Upload a CSV/XLSX file or try a sample dataset to view diagnostics.',
    empty_diag_btn: 'Load sample dataset',
    quit_app: 'Quit',
    app_closed_title: 'WolfKatharsis has closed',
    app_closed_desc: 'The local server stopped safely. You can now close this tab.',
    quit_error: 'Could not close the application.',
    go_to_diag: 'Go to 2. Diagnostics →',
    th_code: 'Code',
    th_unique: 'Unique',
    th_min: 'Min',
    th_max: 'Max',
    label_valid: 'Valid',
    finding_why: 'Why this may affect quality',
    finding_rec: 'Recommendation',
    finding_tech: 'Technical info & affected rows',
    btn_unmark_reviewed: 'Remove review',
    btn_mark_reviewed: 'Mark as reviewed',
    tab_findings: 'Issues',
    tab_profiling: 'Column profiling',
    filter_all: 'All',
    th_severity: 'Severity',
    th_rule: 'Rule',
    th_column: 'Column',
    th_rows: 'Rows',
    th_status: 'Status',
    th_type: 'Type',
    th_records: 'Records',
    th_missing: 'Missing',
    th_missing_pct: '% Missing',
    reviewed_note_title: 'Reviewed ≠ fixed.',
    reviewed_note_body: 'Marking an issue records analytical validation; it does not modify the original file.',
    status_label: 'Status',
    status_reviewed: 'Reviewed',
    status_pending: 'Pending',
    cells_word: 'cells',
    exec_order: 'Execution order: Text → Types → Missing → Deduplication → Constant columns.',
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
  translateCategory: (category: string) => string
  translateSeverity: (severity: string) => string
  translateRuleName: (ruleName: string) => string
  translateFindingText: (text: string) => string
}

const CATEGORY_EN: Record<string, string> = {
  'Formato': 'Format',
  'Duplicados': 'Duplicates',
  'Tipos de datos': 'Data types',
  'Faltantes': 'Missing values',
  'Consistencia': 'Consistency',
  'Integridad': 'Integrity',
  'Completitud': 'Completeness',
  'Validez': 'Validity',
}

const SEVERITY_EN: Record<string, string> = {
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  info: 'Info',
  Alta: 'High',
  Media: 'Medium',
  Baja: 'Low',
}

const RULE_NAME_EN: Record<string, string> = {
  'Consistencia de formato': 'Format consistency',
  'Valores faltantes': 'Missing values',
  'Validación de tipos de datos': 'Data type validation',
  'Posibles entidades duplicadas': 'Possible duplicate entities',
  'Posibles claves duplicadas': 'Possible duplicate keys',
  'Duplicados exactos': 'Exact duplicates',
  'Columna constante': 'Constant column',
}

const FINDING_EXACT_EN: Record<string, string> = {
  'Se detectaron espacios sobrantes, variantes de mayúsculas/minúsculas o formatos numéricos mezclados.':
    'Leading/trailing spaces, uppercase/lowercase variants, or mixed numeric formats were detected.',
  'Estándarizar el formato en la fuente y documentar la regla. No aplicar transformaciones automáticas sin validación.':
    'Standardize the format at the source and document the rule. Do not apply automatic transformations without validation.',
  'Estandarizar el formato en la fuente y documentar la regla. No aplicar transformaciones automáticas sin validación.':
    'Standardize the format at the source and document the rule. Do not apply automatic transformations without validation.',
  'La mayoría de los valores se comportan como ese tipo, pero algunas entradas no son convertibles sin ambigüedad.':
    'Most values match this type, but some entries cannot be converted without ambiguity.',
  'Corregir o eliminar los valores inválidos en la fuente. No sobrescribir datos originales.':
    'Fix or remove invalid values at the source. Do not overwrite the original data.',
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

  const translateCategory = (category: string) =>
    lang === 'en' ? (CATEGORY_EN[category] || category) : category

  const translateSeverity = (severity: string) =>
    lang === 'en' ? (SEVERITY_EN[severity] || severity) : severity

  const translateRuleName = (ruleName: string) =>
    lang === 'en' ? (RULE_NAME_EN[ruleName] || ruleName) : ruleName

  const translateFindingText = (text: string) => {
    if (lang !== 'en') return text
    if (FINDING_EXACT_EN[text]) return FINDING_EXACT_EN[text]
    return text
      .replace(/^Consistencia de formato en /, 'Format consistency in ')
      .replace(/^Valores faltantes en /, 'Missing values in ')
      .replace(/^Validación de tipos de datos en /, 'Data type validation in ')
      .replace(/^Posibles entidades duplicadas en /, 'Possible duplicate entities in ')
      .replace(/^Posibles claves duplicadas en /, 'Possible duplicate keys in ')
  }

  return (
    <LanguageContext.Provider
      value={{ lang, setLang, t, translateRule, translateCategory, translateSeverity, translateRuleName, translateFindingText }}
    >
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
