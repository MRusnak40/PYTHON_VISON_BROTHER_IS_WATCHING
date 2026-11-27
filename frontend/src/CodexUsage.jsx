import { useEffect, useState } from 'react'
import './CodexUsage.css'

const reasons = {
  unknown: 'Zůstatek není známý. Automatické požadavky jsou vypnuté.',
  stale: 'Údaj o spotřebě je zastaralý. Čekám na nové ověření.',
  expired: 'Čekám na ověření limitů po jejich obnovení.',
  reserve: 'Zbývá nejvýše 20 % některého limitu. Automatické požadavky jsou vypnuté.',
  daily_budget_unavailable: 'Denní rozpočet projektu nelze ověřit. Automatické požadavky jsou vypnuté.',
  provider_blocked: 'Codex další použití nepovoluje.',
  ok: 'Nové požadavky jsou povolené. Kontrola proběhne také při převzetí úkolu.',
}

function windowName(window) {
  const minutes = window.duration_minutes
  if (minutes === 300) return '5 hodin'
  if (minutes === 1440) return 'Den'
  if (minutes === 10080) return 'Týden'
  if (minutes == null) return 'Limit útraty'
  return `${minutes} minut`
}

export default function CodexUsage() {
  const [draft, setDraft] = useState('')
  const [token, setToken] = useState('')
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!token) return
    let stopped = false
    let timer
    const controller = new AbortController()

    async function refresh() {
      const timeout = setTimeout(() => controller.abort(), 8000)
      try {
        const response = await fetch('/api/coding/usage', {
          headers: { Authorization: `Bearer ${token}` },
          cache: 'no-store', signal: controller.signal,
        })
        if (!response.ok) throw new Error(`Stav nelze načíst (HTTP ${response.status}).`)
        const next = await response.json()
        if (!stopped) {
          setStatus(next)
          setError('')
        }
      } catch (failure) {
        if (!stopped) {
          setStatus(null)
          setError(failure.name === 'AbortError' ? 'Backend neodpovídá. Zůstatek není známý.' : failure.message)
        }
      } finally {
        clearTimeout(timeout)
        if (!stopped && !controller.signal.aborted) timer = setTimeout(refresh, 15000)
      }
    }
    refresh()
    return () => {
      stopped = true
      controller.abort()
      clearTimeout(timer)
    }
  }, [token])

  useEffect(() => {
    if (!status?.observed_at || status.reason === 'stale' || status.reason === 'expired') return
    const expiresIn = Date.parse(status.observed_at) + status.max_age_seconds * 1000 - Date.now()
    const timer = setTimeout(() => {
      setStatus((value) => value && { ...value, allowed: false, reason: 'stale' })
    }, Math.max(0, expiresIn))
    return () => clearTimeout(timer)
  }, [status])

  function connect(event) {
    event.preventDefault()
    setStatus(null)
    setError('')
    setToken(draft)
    setDraft('')
  }

  function disconnect() {
    setToken('')
    setDraft('')
    setStatus(null)
    setError('')
  }

  const current = Boolean(status?.observed_at) && status.reason !== 'stale' && status.reason !== 'expired'
  const allowed = current && status.allowed
  const reason = status?.reason

  return (
    <section className="codex-usage" aria-labelledby="codex-usage-heading">
      <h2 id="codex-usage-heading">Codex – denní rozpočet projektu</h2>
      <p>Projekt smí za den spotřebovat nejvýše 20 % celkového denního přídělu účtu.</p>
      {!token ? (
        <form onSubmit={connect}>
          <label htmlFor="codex-owner-token">Token vlastníka projektového API</label>
          <input id="codex-owner-token" type="password" value={draft}
            onChange={(event) => setDraft(event.target.value)} minLength={32}
            required autoComplete="off" spellCheck={false} />
          <button type="submit">Zobrazit limity</button>
          <small>Token zůstává jen v paměti této stránky. Nevkládej sem přihlášení OpenAI.</small>
        </form>
      ) : (
        <>
          <p className={allowed ? 'quota-ready' : 'quota-blocked'} role="status">
            {error || (status ? reasons[reason] || reasons.unknown : 'Načítám stav API…')}
          </p>
          <p>
            Z rozpočtu projektu ({status?.daily_budget_percent ?? 20} % denního přídělu) zbývá: neověřeno.
            {' '}Denní kapacita a spotřeba tohoto projektu zatím nejsou dostupné; automatická volání jsou blokovaná.
          </p>
          <h3>Zbývající limity celého účtu</h3>
          {status?.windows?.length > 0 && (
            <ul>
              {status.windows.map((window) => (
                <li key={window.id}>
                  <span>{windowName(window)}: <strong>{current ? `${window.remaining_percent.toLocaleString('cs-CZ', { maximumFractionDigits: 1 })} %` : 'neověřeno'}</strong></span>
                  <meter min="0" max="100" low="20" high="50" optimum="100"
                    value={current ? window.remaining_percent : 0}
                    aria-label={`${windowName(window)} – zbývající procenta`} />
                </li>
              ))}
            </ul>
          )}
          {current && status.daily_remaining_percent == null && (
            <p>Denní limit není v dostupných údajích Codexu uvedený.</p>
          )}
          <p>Dodatečná pojistka: při zůstatku účtu ≤ 20 % se další úkol nepřevezme. Tato pojistka není denní rozpočet projektu.</p>
          <button type="button" onClick={disconnect}>Odpojit</button>
        </>
      )}
    </section>
  )
}
