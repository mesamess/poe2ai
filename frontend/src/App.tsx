import { useEffect, useState } from 'react'
import { api, type CurrencyMap, type Json, type TradeDraft } from './api'
import { hm } from './format'
import { useData } from './useData'
import { TradeDialog } from './components/TradeDialog'
import { Analytics } from './pages/Analytics'
import { Journal } from './pages/Journal'
import { Market } from './pages/Market'
import { Opportunities, OpportunityDetail } from './pages/Opportunities'
import { Overview } from './pages/Overview'
import { RoutePlanner } from './pages/RoutePlanner'

const TABS = ['Overview', 'Opportunities', 'Market', 'Analytics', 'Route planner', 'Journal'] as const
type Tab = (typeof TABS)[number]

export default function App() {
  const [tab, setTab] = useState<Tab>(() => (TABS.find(t => t === decodeURIComponent(location.hash.slice(1))) ?? 'Overview'))
  const [opp, setOpp] = useState<string | null>(null)
  const [scanMsg, setScanMsg] = useState<string | null>(null)
  const status = useData<Json>('/api/status', 20000)
  const [currencies, setCurrencies] = useState<CurrencyMap>({})
  const epoch: number | undefined = status.data?.snapshot?.epoch
  const [draft, setDraft] = useState<TradeDraft | null>(null)
  const [journalRev, setJournalRev] = useState(0)
  const game = useData<Json>('/api/game/status', 30000, [journalRev])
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
        <div className="brand">PoE2 <span>Arbitrage</span> Intelligence</div>
        <nav>{TABS.map(t => <button key={t} className={t === tab ? 'active' : ''} onClick={() => setTab(t)}>{t}</button>)}</nav>
        <div className="top-status">
          {s && <span className={`dot ${stale ? 'bad' : s.scanner?.last_error ? 'warn' : 'good'}`} />}
          <span className="muted" title="The Currency Exchange publishes one summary per hour, roughly 10–15 minutes after the hour ends.">
            {s?.league ?? '…'} · data {hm(s?.snapshot?.window_start)}–{hm(s?.snapshot?.snapshot_time)}
            {s?.scanner?.next_snapshot_expected_at ? ` · next ≈ ${hm(s.scanner.next_snapshot_expected_at)}` : ''}
            {s?.scanner?.running ? ' · scanning…' : ''}</span>
          <button onClick={scanNow} disabled={s?.scanner?.running}>Scan now</button>
        </div>
      </header>
      {(scanMsg || s?.scanner?.last_error || status.error) && (
        <div className="banner">{status.error ? `Backend unreachable: ${status.error}` : s?.scanner?.last_error ? `Last scan error: ${s.scanner.last_error}` : scanMsg}</div>
      )}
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
        {tab === 'Overview' && <Overview status={s} openOpp={setOpp} />}
        {tab === 'Opportunities' && <Opportunities epoch={epoch} openOpp={setOpp} logTrade={setDraft} />}
        {tab === 'Market' && <Market epoch={epoch} />}
        {tab === 'Analytics' && <Analytics epoch={epoch} />}
        {tab === 'Route planner' && <RoutePlanner currencies={currencies} />}
        {tab === 'Journal' && <Journal rev={journalRev} logTrade={setDraft} />}
      </main>
      {opp && <OpportunityDetail oppKey={opp} onClose={() => setOpp(null)} logTrade={d => { setOpp(null); setDraft(d) }} />}
      {draft && <TradeDialog draft={draft} currencies={currencies} onClose={() => setDraft(null)} onSaved={() => setJournalRev(r => r + 1)} />}
      <footer className="muted small">Indicative estimates from public Currency Exchange digests (poe2scout · poe.ninja · poe2db). Not financial advice; fills are never guaranteed.</footer>
    </div>
  )
}
