import { useEffect, useState } from 'react'
import { api, type CurrencyMap, type Json, type TradeDraft } from './api'
import { hm } from './format'
import { useData } from './useData'
import { TradeDialog } from './components/TradeDialog'
import { RateStrip } from './components/RateStrip'
import { STATIC } from './staticApi'
// import { ago } from './format'   // hidden read-only banner
import { Analytics } from './pages/Analytics'
import { Journal } from './pages/Journal'
import { Market } from './pages/Market'
import { Opportunities, OpportunityDetail } from './pages/Opportunities'
import { Overview } from './pages/Overview'
import { RoutePlanner } from './pages/RoutePlanner'

const ALL_TABS = ['Overview', 'Opportunities', 'Market', 'Analytics', 'Route planner', 'Journal'] as const
type Tab = (typeof ALL_TABS)[number]
// the hosted page is read-only: no route planner (server-side maths) and no journal (your own trades)
// the hosted page has no server: no route planner; its journal is kept in the browser (localJournal.ts)
const TABS: readonly Tab[] = STATIC ? ['Overview', 'Opportunities', 'Market', 'Analytics', 'Journal'] : ALL_TABS

export default function App({ onMobile }: { onMobile?: () => void } = {}) {
  const [tab, setTab] = useState<Tab>(() => (TABS.find(t => t === decodeURIComponent(location.hash.slice(1))) ?? 'Overview'))
  const [opp, setOpp] = useState<string | null>(null)
  const [scanMsg, setScanMsg] = useState<string | null>(null)
  const status = useData<Json>('/api/status', 20000)
  const [currencies, setCurrencies] = useState<CurrencyMap>({})
  const epoch: number | undefined = status.data?.snapshot?.epoch
  const [draft, setDraft] = useState<TradeDraft | null>(null)
  const [journalRev, setJournalRev] = useState(0)
  const game = useData<Json>(STATIC ? null : '/api/game/status', 30000, [journalRev])
  // const [meta, setMeta] = useState<Json>(null)   // only used by the hidden read-only banner
  // useEffect(() => { if (STATIC) staticFile('meta.json').then(setMeta).catch(() => {}) }, [epoch])
  const [dismissedFill, setDismissedFill] = useState(() => localStorage.getItem('dismissedFill') ?? '')
  const fillAt: string | null = game.data?.unlinked_fill_at ?? null
  const showFill = fillAt && fillAt !== dismissedFill && Date.now() - Date.parse(fillAt) < 90 * 60000
  const dismissFill = () => { if (fillAt) { localStorage.setItem('dismissedFill', fillAt); setDismissedFill(fillAt) } }

  useEffect(() => { location.hash = encodeURIComponent(tab) }, [tab])
  useEffect(() => {
    if (!epoch) return
    api.get('/api/market/currencies?min_volume_ex=500').then(d =>
      setCurrencies(Object.fromEntries(d.items.map((r: Json) => [r.id, { name: r.name, icon: r.icon }])))).catch(() => {})
  }, [epoch])

  const scanNow = async () => {
    setScanMsg('Scanning…')
    try {
      const r = await api.post('/api/scan')
      setScanMsg(r.status === 'skipped' ? (r.message ?? 'No new snapshot yet')
        : r.status === 'ok' ? `New snapshot loaded in ${r.seconds}s` : `Scan failed: ${r.error}`)
      status.reload()
    }
    catch (e) { setScanMsg((e as Error).message) }
  }
  const s = status.data
  const stale = s?.snapshot?.stale
  return (
    <div className="app">
      <header className="top">
        <Brand onClick={() => { setTab('Overview'); window.scrollTo(0, 0) }} />
        <nav>{TABS.map(t => <button key={t} className={t === tab ? 'active' : ''} onClick={() => setTab(t)}>{t}</button>)}</nav>
        <div className="top-status">
          {s && <span className={`dot ${stale ? 'bad' : s.scanner?.last_error ? 'warn' : 'good'}`} />}
          <span className="muted" title="The Currency Exchange publishes one summary per hour, roughly 10–15 minutes after the hour ends.">
            {s?.league ?? '…'} · data {hm(s?.snapshot?.window_start)}–{hm(s?.snapshot?.snapshot_time)}
            {s?.scanner?.next_snapshot_expected_at ? ` · next ≈ ${hm(s.scanner.next_snapshot_expected_at)}` : ''}
            {s?.scanner?.running ? ' · scanning…' : ''}</span>
          {!STATIC && <button onClick={scanNow} disabled={s?.scanner?.running}>Scan now</button>}
        </div>
        <RateStrip h={s?.headline} />
      </header>
      {(scanMsg || s?.scanner?.last_error || status.error) && (
        <div className="banner">{status.error ? `Backend unreachable: ${status.error}` : s?.scanner?.last_error ? `Last scan error: ${s.scanner.last_error}` : scanMsg}</div>
      )}
      {/* Read-only banner, hidden on request (kept for easy restore):
      {STATIC && (
        <div className="banner">Read-only copy, refreshed hourly by GitHub Actions{meta ? ` (last update ${ago(new Date(meta.generated_at * 1000).toISOString())})` : ''}.
          The trade journal, route planner and live scans need the local app: see the <a href="https://github.com/mesamess/poe2ai#quick-start">README</a>.</div>
      )}
      */}
      {showFill && (
        <div className="banner fill">
          <span>Game log: an exchange order filled at <b>{hm(fillAt)}</b>.{game.data?.open_trades ? ` You have ${game.data.open_trades} trade(s) in progress.` : ''}</span>
          <span className="row gap">
            {game.data?.open_trades > 0 && <button onClick={() => { setTab('Journal'); dismissFill() }}>Update trade in progress</button>}
            <button className="primary" onClick={() => { setDraft({}); dismissFill() }}>Log a trade</button>
            <button className="link" onClick={dismissFill}>dismiss</button>
          </span>
        </div>
      )}
      <main>
        {tab === 'Overview' && <Overview status={s} openOpp={setOpp} rev={journalRev} logTrade={setDraft} openJournal={() => setTab('Journal')} />}
        {tab === 'Opportunities' && <Opportunities epoch={epoch} openOpp={setOpp} logTrade={setDraft} />}
        {tab === 'Market' && <Market epoch={epoch} />}
        {tab === 'Analytics' && <Analytics epoch={epoch} />}
        {tab === 'Route planner' && <RoutePlanner currencies={currencies} />}
        {tab === 'Journal' && <Journal rev={journalRev} logTrade={setDraft} openOpp={setOpp} epoch={epoch} />}
      </main>
      {opp && <OpportunityDetail oppKey={opp} onClose={() => setOpp(null)} logTrade={d => { setOpp(null); setDraft(d) }} />}
      {draft && <TradeDialog draft={draft} currencies={currencies} onClose={() => setDraft(null)} onSaved={() => setJournalRev(r => r + 1)} />}
      {onMobile && <div className="mobile-switch"><button className="link" onClick={onMobile}>Switch to mobile view</button></div>}
      <footer className="muted small">Indicative estimates from public Currency Exchange digests (poe2scout · poe.ninja · poe2db). Not financial advice; fills are never guaranteed.{STATIC && ' Visits are counted anonymously (GoatCounter: no cookies, no personal data).'}</footer>
    </div>
  )
}

const BYLINE = '\u722A\u4E47\u4E02\u5342\u722A\u4E47\u4E02\u4E02'   // 爪乇丂卂爪乇丂丂 ("mesamess" in look-alike characters)

/** True when this device has a font for every character of `text`: each one must draw differently from a
 *  character no font has (which shows as the same empty box / nothing). */
function canDraw(text: string): boolean {
  try {
    const c = document.createElement('canvas'); c.width = c.height = 24
    const g = c.getContext('2d'); if (!g) return true
    g.font = '20px monospace'; g.textBaseline = 'top'
    const draw = (ch: string) => { g.clearRect(0, 0, 24, 24); g.fillText(ch, 2, 2); return c.toDataURL() }
    const missing = draw('\uFFFF')
    return [...new Set(text)].every(ch => draw(ch) !== missing)
  } catch { return true }
}

/** Site title: "AI by 爪乇丂卂爪乇丂丂" ("by mesamess" where those characters can't be drawn); hovering (or
 *  clicking/tapping) unwinds it to just "Arbitrage Intelligence" until the pointer leaves. */
function Brand({ onClick }: { onClick: () => void }) {
  const [full, setFull] = useState(false)
  const [by] = useState(() => (canDraw(BYLINE) ? BYLINE : 'mesamess'))
  return (
    <a className={`brand${full ? ' full' : ''}`} href="#Overview" aria-label={`Arbitrage Intelligence by mesamess: go to Overview`}
      onMouseEnter={() => setFull(true)} onMouseLeave={() => setFull(false)} onBlur={() => setFull(false)}
      onClick={e => { e.preventDefault(); setFull(true); onClick() }}>
      {/* both forms sit in one grid cell: the long one keeps the width, so the tabs never jump */}
      <span className="brand-short" aria-hidden><span>AI</span> <small className="brand-by">by {by}</small></span>
      <span className="brand-long" aria-hidden><span>Arbitrage Intelligence</span></span>
    </a>
  )
}

