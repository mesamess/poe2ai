/** Phone Journal: the same trades and figures as the desktop Journal, as cards. Logging uses the shared trade
 *  dialog, shown full screen. On the hosted page trades live in this browser (localJournal.ts). */
import { api, lastRepeatable, repeatOf, type CurrencyMap, type Json, type TradeDraft } from '../api'
import { compact, fmt, goldText, minutes, pct } from '../format'
import { useData } from '../useData'
import { STATIC } from '../staticApi'
import { ErrorBox, GoldIcon, Icon, Loading } from '../components/ui'
import { BrowserStorageNote, LiveTimer, ProfitChart, exportLocalJournal } from '../pages/Journal'
import { RouteChain, Section, Sheet, Stat, useSheet } from './parts'
import { LevelBar, LevelLadder, band, divAmt } from '../components/Levels'
import { levelFor } from '../levels'
import { MMyRoutes } from './myroutes'

const when = (iso?: string | null) => iso ? new Date(iso).toLocaleString(undefined, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''
const signed = (x: number, d = 1) => `${x >= 0 ? '+' : ''}${fmt(x, d)}`

export function MJournal({ rev, logTrade, openOpp, epoch }: { rev: number; logTrade: (d: TradeDraft) => void; openOpp: (k: string) => void; epoch?: number }) {
  const trades = useData<Json>('/api/trades', 60000, [rev])
  const s = trades.data?.summary
  const items: Json[] = trades.data?.items ?? []
  const cur: CurrencyMap = trades.data?.currencies ?? {}
  const finished = items.filter(t => t.status === 'closed' && t.profit_div != null)
  const avg = finished.length ? finished.reduce((a, t) => a + t.profit_div, 0) / finished.length : null
  const startOfDay = new Date().setHours(0, 0, 0, 0)
  const today = finished.filter(t => Date.parse(t.finished_at ?? t.created_at) >= startOfDay).reduce((a, t) => a + t.profit_div, 0)
  const lastRep = lastRepeatable(items)
  const best = finished.length ? finished.reduce((m, t) => t.profit_div > m.profit_div ? t : m) : null
  const timed = finished.filter(t => t.duration_minutes > 0)
  const avgMinutes = timed.length ? timed.reduce((a, t) => a + t.duration_minutes, 0) / timed.length : null
  const finishedGold = finished.filter(t => t.gold > 0)
  const goldAvg = finishedGold.length ? finishedGold.reduce((a, t) => a + t.gold, 0) / finishedGold.length : null
  const allGold = items.filter(t => t.status !== 'draft' && t.gold > 0).map(t => t.gold as number)
  const goldMax = allGold.length ? Math.max(...allGold) : null
  const div = <Icon cur={cur} id="divine" size={18} />

  const remove = async (t: Json) => {
    if (!confirm(t.status === 'draft' ? 'Discard this draft?' : 'Delete this trade from the journal?')) return
    await api.del(`/api/trades/${t.id}`); trades.reload()
  }

  return (
    <>
      <div className="m-journal-actions">
        <button className="m-btn primary" onClick={() => logTrade({ cur })}>+ Log a trade</button>
        {lastRep && <button className="m-btn" onClick={() => logTrade({ repeat: repeatOf(lastRep)!, cur })}>↻ Repeat last</button>}
      </div>
      <ErrorBox error={trades.error} />
      {!trades.data ? <Loading /> : (
        <>
          <div className="m-grid2">
            <Stat label="Realized profit" tone={(s?.realized_profit_div ?? 0) >= 0 ? 'good' : 'bad'}
              value={<span className="m-split"><span className="amt">{fmt(Math.round(s?.realized_profit_div ?? 0), 0)}{div}</span>{best != null && <small className="amt" title="Best single trade">▲ {signed(best.profit_div)}</small>}</span>}
              sub={<>today <b className={today >= 0 ? 'good' : 'bad'}>{signed(today)}</b></>} />
            <Stat label="Finished trades" value={<span className="m-split">{s?.n ?? 0}{avgMinutes != null && <small>⌀ {minutes(avgMinutes)}</small>}</span>}
              sub={avg != null ? <>avg <b className={avg >= 0 ? 'good' : 'bad'}>{signed(avg)}</b> / trade</> : [s?.open ? `${s.open} in progress` : ''].join('')} />
            <Stat label="Gold spent" value={s?.has_gold_fees === false ? '—' : <span className="amt">{compact(s?.gold_spent ?? 0)}<GoldIcon size={24} /></span>}
              sub={goldAvg != null ? <>avg {compact(goldAvg)} · max {compact(goldMax ?? 0)}</> : 'from the CX fee list'} />
            <MLevelStat profit={s?.realized_profit_div ?? 0} cur={cur} />
          </div>
          {finished.length > 0 && <div className="m-card m-journal-chart"><ProfitChart items={items} /></div>}

          <MMyRoutes epoch={epoch} logTrade={logTrade} openOpp={openOpp} />
          <Section title={`Trades${s?.open ? ` · ${s.open} in progress` : ''}`}>
            {items.length === 0 && <div className="m-card m-note">No trades yet. Tap <b>+ Log a trade</b>, or the button on a trade's details.</div>}
            {items.map(t => <TradeCard key={t.id} t={t} cur={cur} onLog={logTrade} onDelete={() => remove(t)}
              onPause={async () => { await api.post(`/api/trades/${t.id}/pause?paused=${!t.paused}`); trades.reload() }} />)}
          </Section>

          {STATIC ? <BrowserStorageNote onImported={trades.reload} />
            : <button className="m-link" onClick={exportLocalJournal}>Export journal backup</button>}
        </>
      )}
    </>
  )
}

function TradeCard({ t, cur, onLog, onDelete, onPause }: { t: Json; cur: CurrencyMap; onLog: (d: TradeDraft) => void; onDelete?: () => void; onPause: () => void }) {
  const route: string[] = t.legs?.length ? [...t.legs.map((l: Json) => l.give_currency), t.legs[t.legs.length - 1].get_currency] : (t.route ?? [t.currency])
  const rep = t.status !== 'draft' ? repeatOf(t) : null
  return (
    <div className={`m-card m-trade ${t.status}`}>
      <div className="m-trade-top">
        <span className="muted">{when(t.finished_at ?? t.started_at ?? t.created_at)}</span>
        {t.status === 'open' && (t.paused ? <span className="badge paused">paused</span> : <span className="badge open">in progress</span>)}
        {t.status === 'draft' && <span className="badge draft">draft</span>}
        <span className="m-trade-time">{t.status === 'open' && t.started_at ? <LiveTimer t={t} /> : t.duration_minutes ? minutes(t.duration_minutes) : ''}</span>
      </div>
      <RouteChain cur={cur} route={route} />
      <div className="m-trade-nums">
        <div><span>In</span><b>{t.amount_in != null ? fmt(t.amount_in, 0) : '—'}</b></div>
        <div><span>Out</span><b>{t.amount_out != null ? fmt(t.amount_out, 0) : '—'}</b></div>
        <div><span>Profit</span><b className={t.profit != null ? (t.profit >= 0 ? 'good' : 'bad') : ''}>
          {t.profit != null ? <span className="amt">{signed(t.profit, 2)}<Icon cur={cur} id={t.currency} size={16} /></span> : '—'}</b>
          {t.roi != null && <small>{pct(t.roi, 1)}</small>}</div>
        <div><span>Gold</span><b>{t.gold ? <span className="amt">{goldText(t.gold, t.gold_unknown_legs).replace(' gold', '')}<GoldIcon size={18} /></span> : '—'}</b></div>
      </div>
      {t.notes && <div className="m-note">{t.notes}</div>}
      <div className="m-trade-actions">
        <button onClick={() => onLog({ trade: t, cur })}>{t.status === 'open' ? 'Finish' : t.status === 'draft' ? 'Continue' : 'Edit'}</button>
        {t.status === 'open' && <button onClick={onPause}>{t.paused ? 'Resume' : 'Pause'}</button>}
        {t.status === 'open' && <button onClick={() => onLog({ trade: t, cur, edit: true })}>Edit</button>}
        {rep && onDelete && <button onClick={() => onLog({ repeat: rep, cur })}>Repeat</button>}
        {onDelete && <button className="bad" onClick={onDelete}>{t.status === 'draft' ? 'Discard' : 'Delete'}</button>}
      </div>
    </div>
  )
}

/** Home: trades in progress (only while there is at least one): Finish / Pause / Edit. */
export function MOpenTrades({ rev, logTrade, openJournal }: { rev: number; logTrade: (d: TradeDraft) => void; openJournal: () => void }) {
  const trades = useData<Json>('/api/trades', 60000, [rev])
  const open: Json[] = (trades.data?.items ?? []).filter((t: Json) => t.status === 'open')
  const cur: CurrencyMap = trades.data?.currencies ?? {}
  if (!open.length) return null
  return (
    <Section title={open.length === 1 ? 'Trade in progress' : `Trades in progress (${open.length})`}
      right={<button className="m-link" onClick={openJournal}>Journal ›</button>}>
      {open.map(t => <TradeCard key={t.id} t={t} cur={cur} onLog={logTrade}
        onPause={async () => { await api.post(`/api/trades/${t.id}/pause?paused=${!t.paused}`); trades.reload() }} />)}
    </Section>
  )
}

/** Level from total realized profit; a tap opens the full 100-level ladder. */
function MLevelStat({ profit, cur }: { profit: number; cur: CurrencyMap }) {
  const sheet = useSheet<true>()
  const L = levelFor(profit)
  return (
    <>
      <button className="m-stat m-lvl" onClick={() => sheet.open(true)}>
        <div className="m-stat-l">Level</div>
        <div className="m-lvl-head"><span className={`lvl-badge b${band(L.level)}`}>{L.level}</span><span className="m-lvl-name">{L.name}</span></div>
        <LevelBar progress={L.progress} />
        <div className="m-stat-s">{L.next == null ? 'top level' : <span className="amt">{divAmt(L.toNext)}<Icon cur={cur} id="divine" size={13} /> to Lv {L.level + 1}</span>}</div>
      </button>
      {sheet.sheet && <Sheet title="Levels" onClose={sheet.close}>
        <p className="muted">Your level grows with total realized profit, up to Level 100 at 100,000 Divine Orbs.
          You are <b>Level {L.level} · {L.name}</b> with <span className="amt">{divAmt(profit)}<Icon cur={cur} id="divine" size={14} /></span>.</p>
        <LevelLadder profit={profit} cur={cur} />
      </Sheet>}
    </>
  )
}
