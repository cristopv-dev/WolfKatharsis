import { useLanguage } from '../i18n'

function FlagUS() {
  return (
    <svg width="18" height="12" viewBox="0 0 18 12" aria-hidden="true" className="rounded-[2px] shrink-0">
      <rect width="18" height="12" fill="#B22234" />
      <rect y="1.7" width="18" height="1.2" fill="#fff" />
      <rect y="4.1" width="18" height="1.2" fill="#fff" />
      <rect y="6.5" width="18" height="1.2" fill="#fff" />
      <rect y="8.9" width="18" height="1.2" fill="#fff" />
      <rect width="7.5" height="6.5" fill="#3C3B6E" />
    </svg>
  )
}

function FlagES() {
  return (
    <svg width="18" height="12" viewBox="0 0 18 12" aria-hidden="true" className="rounded-[2px] shrink-0">
      <rect width="18" height="12" fill="#AA151B" />
      <rect y="3" width="18" height="6" fill="#F1BF00" />
    </svg>
  )
}

export function LanguageSwitcher() {
  const { lang, setLang } = useLanguage()

  return (
    <div
      role="group"
      aria-label="Language selector"
      className="inline-flex items-center gap-1 p-1 rounded-full bg-surface border border-border"
    >
      <button
        type="button"
        onClick={() => setLang('en')}
        aria-pressed={lang === 'en'}
        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[13px] font-semibold border transition cursor-pointer ${
          lang === 'en'
            ? 'border-emerald-600 bg-emerald-50 text-emerald-800'
            : 'border-transparent text-ink-muted hover:text-ink'
        }`}
      >
        <FlagUS />
        <span>EN</span>
      </button>
      <button
        type="button"
        onClick={() => setLang('es')}
        aria-pressed={lang === 'es'}
        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[13px] font-semibold border transition cursor-pointer ${
          lang === 'es'
            ? 'border-emerald-600 bg-emerald-50 text-emerald-800'
            : 'border-transparent text-ink-muted hover:text-ink'
        }`}
      >
        <FlagES />
        <span>ES</span>
      </button>
    </div>
  )
}
