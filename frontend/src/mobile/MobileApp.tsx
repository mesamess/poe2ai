/** Separate phone layout: compact header, one column of cards, bottom tab bar, full-screen detail sheets. */
import { useEffect, useState } from 'react'
import { api, type CurrencyMap, type Json, type TradeDraft } from '../api'
import { hm } from '../format'
import { useData } from '../useData'
import { STATIC } from '../staticApi'
import { byline } from '../byline'
import { RateStrip } from '../components/RateStrip'
import { MCurrencySheet, MHome, MMarket, MOppSheet, MOpps, MStats } from './pages'
import { useSheet } from './parts'
import { MJournal } from './journal'
import { TradeDialog } from '../components/TradeDialog'
import './mobile.css'

type MTab = 'home' | 'opps' | 'market' | 'stats' | 'journal'
const TABS: { id: MTab; label: string; icon: string }[] = [
  { id: 'home', label: 'Home', icon: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z' },
  { id: 'opps', label: 'Trades', icon: 'M4 7h13l-3-3M20 17H7l3 3' },
  { id: 'market', label: 'Market', icon: 'M4 19V9M10 19V5M16 19v-7M22 19H2' },
  { id: 'stats', label: 'Stats', icon: 'M3 17l6-6 4 4 8-8M15 7h6v6' },
  { id: 'journal', label: 'Journal', icon: 'M5 4a1 1 0 0 1 1-1h13v16H6a1 1 0 0 0-1 1V4zM5 20a1 1 0 0 0 1 1h13M9 7h6M9 11h6' },
]
const TAB_KEY = 'mobileTab'

export function MobileApp({ onDesktop }: { onDesktop: () => void }) {
  const [tab, setTabState] = useState<MTab>(() => (sessionStorage.getItem(TAB_KEY) as MTab) || 'home')
  const setTab = (t: MTab) => { setTabState(t); sessionStorage.setItem(TAB_KEY, t); window.scrollTo(0, 0) }
  const status = useData<Json>('/api/status', 60000)
  const s = status.data
  const epoch: number | undefined = s?.snapshot?.epoch
  const opp = useSheet<string>()
  const cur = useSheet<string>()
  // trade dialog: a sheet too, so the phone's Back button closes it (closing keeps what was typed as a draft)
  const draft = useSheet<TradeDraft>()
  const [journalRev, setJournalRev] = useState(0)
  const [currencies, setCurrencies] = useState<CurrencyMap>({})
  useEffect(() => {
    if (!epoch) return
    api.get('/api/market/currencies?min_volume_ex=500').then(d =>
      setCurrencies(Object.fromEntries(d.items.map((r: Json) => [r.id, { name: r.name, icon: r.icon }])))).catch(() => {})
  }, [epoch])
  // const [meta, setMeta] = useState<Json>(null)   // only used by the hidden read-only banner
  // useEffect(() => {
  //   if (STATIC) staticFile('meta.json').then(setMeta).catch(() => {})
  // }, [epoch])

  return (
    <div className="m-app">
      <header className="m-top">
        <MBrand onClick={() => setTab('home')} />
        <div className="m-top-status">
          <span className={`dot ${s?.snapshot?.stale ? 'bad' : 'good'}`} />
          {s ? <>data {hm(s.snapshot?.window_start)}–{hm(s.snapshot?.snapshot_time)}</> : 'loading…'}
        </div>
        <RateStrip h={s?.headline} size={16} className="m-rates" />
      </header>
      {status.error && <div className="m-banner bad">Can't load data: {status.error}</div>}
      {/* Read-only banner, hidden on request (kept for easy restore):
      {STATIC && meta && <div className="m-banner">Read-only copy · updated {ago(new Date(meta.generated_at * 1000).toISOString())} · refreshes hourly</div>} */}

      <main className="m-main">
        {tab === 'home' && <MHome status={s} openOpp={opp.open} openCur={cur.open} goTo={setTab} rev={journalRev} logTrade={draft.open} />}
        {tab === 'opps' && <MOpps epoch={epoch} openOpp={opp.open} logTrade={draft.open} />}
        {tab === 'market' && <MMarket epoch={epoch} openCur={cur.open} />}
        {tab === 'stats' && <MStats epoch={epoch} openCur={cur.open} />}
        {tab === 'journal' && <MJournal rev={journalRev} logTrade={draft.open} openOpp={opp.open} epoch={epoch} />}
        <footer className="m-foot">
          <button className="m-link" onClick={onDesktop}>Switch to desktop view</button>
          <p>Indicative estimates from public Currency Exchange data. Not financial advice.
            {STATIC && <> Journal trades are saved in this browser. Route planner: run the app locally (<a href="https://github.com/mesamess/poe2ai#quick-start">README</a>). Visits are counted anonymously (GoatCounter: no cookies, no personal data).</>}</p>
        </footer>
      </main>

      <nav className="m-tabs">
        {TABS.map(t => (
          <button key={t.id} className={t.id === tab ? 'on' : ''} onClick={() => setTab(t.id)}>
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={t.icon} /></svg>
            <span>{t.label}</span>
          </button>))}
      </nav>

      {opp.sheet && <MOppSheet oppKey={opp.sheet} onClose={opp.close} logTrade={draft.open} />}
      {draft.sheet && <TradeDialog draft={draft.sheet} currencies={currencies} onClose={draft.close}
        onSaved={() => setJournalRev(r => r + 1)} />}
      {cur.sheet && <MCurrencySheet cid={cur.sheet} onClose={cur.close} />}
    </div>
  )
}

/** Phone title: "AI by 爪乇丂卂爪乇丂丂" (gold "AI", white byline); a tap goes Home and shows "Arbitrage Intelligence" for a moment. */
function MBrand({ onClick }: { onClick: () => void }) {
  const [full, setFull] = useState(false)
  const [by] = useState(byline)
  useEffect(() => { if (!full) return; const t = setTimeout(() => setFull(false), 2500); return () => clearTimeout(t) }, [full])
  return (
    <a className={`m-brand${full ? ' full' : ''}`} href="#" aria-label="Arbitrage Intelligence by mesamess: go to Home"
      onClick={e => { e.preventDefault(); setFull(true); onClick() }}>
      <span className="m-brand-short" aria-hidden><span>AI</span> <small className="brand-by">by {by}</small></span>
      <span className="m-brand-long" aria-hidden><span>Arbitrage Intelligence</span></span>
    </a>
  )
}
