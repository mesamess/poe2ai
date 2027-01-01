import { Fragment, useEffect, useMemo, useState, useRef } from 'react'
import { api, type Json, type TradeDraft, repeatOf, lastRepeatable } from '../api'
import { GOLD_HELP, compact, fmt, fmtSig, goldText, minutes, name, pct } from '../format'
import { useData, usePersisted } from '../useData'
import { STATIC } from '../staticApi'
import { exportJournal, importJournal } from '../localJournal'
import { loadRoutes } from '../myRoutes'
import { MyRoutesCard } from '../components/MyRoutes'
import { Amt, Card, CurName, ErrorBox, Gold, GoldIcon, Icon, Kpi, Ratio, RouteView } from '../components/ui'
import { Plot } from '../components/Plot'

export function Journal({ rev, logTrade, openOpp, epoch }: { rev: number; logTrade: (d: TradeDraft) => void; openOpp: (key: string) => void; epoch?: number }) {
  const trades = useData<Json>('/api/trades', 60000, [rev])
  const watch = useData<Json>(STATIC ? null : '/api/watchlist', 120000)
  const alerts = useData<Json>(STATIC ? null : '/api/alerts', 120000)
  const [open, setOpen] = useState<number | null>(null)
  const s = trades.data?.summary
  const cal = s?.calibration
  const lastRep = lastRepeatable(trades.data?.items)
  // per-trade and today's figures, from finished trades (drafts and trades in progress excluded)
  const finished = (trades.data?.items ?? []).filter((t: Json) => t.status === 'closed' && t.profit_div != null)
  const best = finished.length ? finished.reduce((m: Json, t: Json) => t.profit_div > m.profit_div ? t : m) : null
  const timed = finished.filter((t: Json) => t.duration_minutes > 0)
  const avgMinutes = timed.length ? timed.reduce((a: number, t: Json) => a + t.duration_minutes, 0) / timed.length : null
  const golds = (trades.data?.items ?? []).filter((t: Json) => t.status !== 'draft' && t.gold > 0).map((t: Json) => t.gold as number)
  const finishedGold = finished.filter((t: Json) => t.gold > 0)
  const goldAvg = finishedGold.length ? finishedGold.reduce((a: number, t: Json) => a + t.gold, 0) / finishedGold.length : null
  const goldMax = golds.length ? Math.max(...golds) : null
  const avgPerTrade = finished.length ? finished.reduce((a: number, t: Json) => a + t.profit_div, 0) / finished.length : null
  const startOfDay = new Date().setHours(0, 0, 0, 0)
  const today = finished.filter((t: Json) => Date.parse(t.finished_at ?? t.created_at) >= startOfDay).reduce((a: number, t: Json) => a + t.profit_div, 0)
  const cur = watch.data?.currencies ?? trades.data?.currencies ?? {}
  return (
    <div className="stack">
      <div className="kpis journal-kpis">
        <Kpi label="Finished trades" value={<span className="kpi-split-row"><span className="kpi-big">{s?.n ?? 0}</span>
          {avgMinutes != null && <span className="kpi-side" title="Average time from start to finish of your finished trades">
            <b>{minutes(avgMinutes)}</b><small>avg time / trade</small></span>}</span>}
          sub={<div className="kpi-sub-lg">{avgPerTrade != null && <span title="Average realized profit per finished trade">avg <b className={`amt ${avgPerTrade >= 0 ? 'good' : 'bad'}`}>{avgPerTrade >= 0 ? '+' : ''}{fmt(avgPerTrade, 1)}<Icon cur={cur} id="divine" size={18} /></b>/ trade</span>}
            {[s?.open ? `${s.open} in progress` : '', s?.drafts ? `${s.drafts} draft${s.drafts > 1 ? 's' : ''}` : ''].filter(Boolean).map(x => <div key={x}>{x}</div>)}</div>} />
        <Kpi label="Realized profit" value={<span className="kpi-split-row"><span className="qc kpi-big">{fmt(Math.round(s?.realized_profit_div ?? 0), 0)}<Icon cur={cur} id="divine" size={34} /><span className="kpi-name">{name(cur, 'divine')}</span></span>
          {best != null && <span className="kpi-side" title={`Highest realized profit from a single finished trade (${best.route?.map((c: string) => name(cur, c)).join(' → ') ?? ''})`}>
            <b className={`amt ${best.profit_div >= 0 ? 'good' : 'bad'}`}>{best.profit_div >= 0 ? '+' : ''}{fmt(best.profit_div, 1)}<Icon cur={cur} id="divine" size={20} /></b><small>best trade</small></span>}</span>} tone={(s?.realized_profit_div ?? 0) >= 0 ? 'good' : 'bad'}
          sub={<span className="kpi-split"><span>total profit, all time</span>
            <span title="Realized profit from trades finished today (local time)">today <b className={`amt ${today >= 0 ? 'good' : 'bad'}`}>{today >= 0 ? '+' : ''}{fmt(today, 1)}<Icon cur={cur} id="divine" size={16} /></b></span></span>} />
        <ProfitChart items={trades.data?.items ?? []} />
        <Kpi label="Gold spent" value={<span title={GOLD_HELP} className="amt">{s?.has_gold_fees === false ? '—' : <>{goldText(s?.gold_spent ?? 0, s?.gold_unknown_legs).replace(' gold', '')}<GoldIcon size={26} /></>}</span>}
          sub={s?.has_gold_fees === false ? 'fee list not loaded yet: run a scan' : <div className="kpi-sub-lg gold-sub">
            {goldAvg != null && <span title="Average gold per finished trade">avg <b className="amt">{compact(goldAvg)}<GoldIcon size={20} /></b>/ trade</span>}
            {goldMax != null && <span title="Most gold spent on a single trade so far (in-progress trades included)">max <b className="amt">{compact(goldMax)}<GoldIcon size={20} /></b>on one</span>}
            {goldAvg == null && <span>worked out from the Currency Exchange fee list</span>}</div>} />
        <Kpi label="Actual vs expected" value={pct(s?.avg_vs_expected, 2)} sub="final amount vs the model at your size" />
        <Kpi label="Cost per step" value={cal?.n_steps ? `${pct(cal.median_realized_cost, 2)} real` : '—'}
          sub={cal?.n_steps ? `model assumed ${pct(cal.median_model_cost, 2)} · ${cal.verdict}` : 'log trades to calibrate the model'}
          tone={cal?.verdict === 'model too optimistic' ? 'bad' : cal?.verdict === 'model about right' ? 'good' : undefined} />
      </div>
      {!STATIC && cal?.suggested_base_half_spread != null && (
        <div className="banner">Based on {cal.n_steps} logged steps, set <code>model.base_half_spread: {cal.suggested_base_half_spread}</code> in config.yaml
          so the scanner's cost estimates match what you actually pay.</div>)}

      <MyRoutesCard epoch={epoch} logTrade={logTrade} openOpp={openOpp} />
      <Card title="Trades" right={<span className="row gap">
        {lastRep && <button onClick={() => logTrade({ repeat: repeatOf(lastRep)!, cur })}
          title={STATIC ? 'Start a new trade on the route you used last (re-priced if it is in the latest list; otherwise your last amounts are shown as hints)' : 'Start a new trade on the route you used last, re-priced on the latest hour (even if it\'s no longer listed)'}>↻ Repeat last route</button>}
        {!STATIC && <button onClick={exportLocalJournal} title="Download every trade as a backup file (the same format the hosted page's Journal can import)">Export backup</button>}
        <button className="primary" onClick={() => logTrade({})}>+ Log a trade</button></span>}>
        <ErrorBox error={trades.error} />
        {STATIC && <BrowserStorageNote onImported={trades.reload} />}
        <p className="muted small">Tip: use the <b>+</b> button on a row in Opportunities to log a trade with its route filled in.</p>
        <div className="table-wrap"><table className="grid compact">
          <thead><tr><th>When</th><th>Route</th><th></th><th className="r">In</th><th className="r">Out</th><th className="r">Profit</th>
            <th className="r">ROI</th><th className="r">vs expected</th><th className="r" title={GOLD_HELP}>Gold</th><th className="r">Time</th><th></th></tr></thead>
          <tbody>{(trades.data?.items ?? []).map((t: Json) => {
            const route: string[] | null = t.route ?? (t.legs?.length ? [t.legs[0].give_currency, ...t.legs.map((l: Json) => l.get_currency)] : null)
            return (
              <Fragment key={t.id}>
                <tr className={`clickable${t.status === 'draft' ? ' draft-row' : ''}`} onClick={() => setOpen(open === t.id ? null : t.id)}>
                  <td className="muted">{new Date(t.finished_at ?? t.started_at ?? t.created_at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}</td>
                  <td>{route ? <RouteView cur={cur} route={route} compact /> : (t.description ?? '—')}</td>
                  <td>{t.status === 'open' && (t.paused ? <span className="badge paused">paused</span> : <span className="badge open">in progress</span>)}
                    {t.status === 'draft' && <span className="badge draft" title="Autosaved from the log-trade window; not counted in any statistic until you save it">draft</span>}</td>
                  <td className="r">{fmt(t.amount_in, 2)} <span className="muted">{name(cur, t.currency)}</span></td>
                  <td className="r">{t.amount_out != null ? fmt(t.amount_out, 2) : '—'}</td>
                  <td className={`r ${t.profit == null ? '' : t.profit >= 0 ? 'good' : 'bad'}`}>{t.profit != null ? fmt(t.profit, 2) : ''}
                    {t.profit_div != null && t.currency !== 'divine' && <span className="muted small"> ({fmt(t.profit_div, 2)}<Icon cur={cur} id="divine" size={14} />)</span>}</td>
                  <td className="r">{pct(t.roi, 2)}</td>
                  <td className="r">{pct(t.vs_expected, 2)}</td>
                  <td className="r muted" title={t.gold_per_div_profit ? `${compact(t.gold_per_div_profit)} gold per div of profit` : GOLD_HELP}>
                    {t.gold ? goldText(t.gold, t.gold_unknown_legs).replace(' gold', '') : t.legs?.length ? '—' : ''}</td>
                  <td className="r muted nowrap">{t.status === 'open' && t.started_at ? <LiveTimer t={t} />
                    : t.duration_minutes ? minutes(t.duration_minutes) : ''}</td>
                  <td onClick={e => e.stopPropagation()} className="nowrap">
                    <button className="link" onClick={() => logTrade({ trade: t, cur })}>{t.status === 'open' ? 'finish' : t.status === 'draft' ? 'continue' : 'edit'}</button>{' · '}
                    {t.status === 'open' && <><button className="link" title={t.paused ? 'Resume: the timer continues' : 'Pause: the timer stops and the paused time is left out of the trade\'s duration'}
                      onClick={async () => { await api.post(`/api/trades/${t.id}/pause?paused=${!t.paused}`); trades.reload() }}>{t.paused ? 'resume' : 'pause'}</button>{' · '}</>}
                    {t.status === 'open' && <><button className="link" title="Change quantities, steps, times or notes and keep it in progress"
                      onClick={() => logTrade({ trade: t, cur, edit: true })}>edit</button>{' · '}</>}
                    {t.status !== 'draft' && repeatOf(t) && <><button className="link" title="New trade on this route, re-priced on the latest hour"
                      onClick={() => logTrade({ repeat: repeatOf(t)!, cur })}>repeat</button>{' · '}</>}
                    <button className="link" onClick={async () => { if (confirm(t.status === 'draft' ? 'Discard this draft?' : 'Delete this trade from the journal?')) { await api.del(`/api/trades/${t.id}`); trades.reload() } }}>delete</button>
                  </td>
                </tr>
                {open === t.id && (
                  <tr className="legs-detail"><td colSpan={11}>
                    {t.legs?.length ? (
                      <table className="grid compact">
                        <thead><tr><th>#</th><th>Gave</th><th>Received</th><th className="r">Your rate</th><th className="r">Market (VWAP)</th>
                          <th className="r">You paid vs market</th><th className="r">Model assumed</th><th className="r" title={GOLD_HELP}>Gold fee</th></tr></thead>
                        <tbody>{t.legs.map((l: Json, i: number) => (
                          <tr key={i}><td>{i + 1}</td>
                            <td><span className="qc"><b>{l.give_qty != null ? fmt(l.give_qty, 0) : '…'}</b><CurName cur={cur} id={l.give_currency} /></span></td>
                            <td><span className="qc"><b>{l.get_qty != null ? fmt(l.get_qty, 0) : '…'}</b><CurName cur={cur} id={l.get_currency} /></span></td>
                            <td className="r"><Ratio cur={cur} frm={l.give_currency} to={l.get_currency} rate={l.actual_rate} /></td>
                            <td className="r muted"><Ratio cur={cur} frm={l.give_currency} to={l.get_currency} rate={l.market_rate} /></td>
                            <td className={`r ${l.realized_cost == null ? '' : l.realized_cost <= (l.model_cost ?? 0) ? 'good' : 'bad'}`}>{pct(l.realized_cost, 2)}</td>
                            <td className="r muted">{pct(l.model_cost, 2)}</td>
                            <td className="r muted num">{l.gold != null ? goldText(l.gold) : l.get_qty != null ? 'fee unknown' : '…'}</td></tr>))}
                        </tbody>
                      </table>) : <span className="muted">Logged without steps.</span>}
                    {t.leftover_ex ? <p className="small muted">Leftover intermediate currency worth {fmt(t.leftover_ex, 0)} ex is included in profit.</p> : null}
                    {t.notes && <p className="small">{t.notes}</p>}
                    {!t.legs?.some((l: Json) => l.market_rate != null) && t.legs?.length > 0 &&
                      <p className="small muted">No market rate was available for these pairs when logged (thin pair, or no snapshot loaded).</p>}
                  </td></tr>)}
              </Fragment>)
          })}
            {(trades.data?.items ?? []).length === 0 && <tr><td colSpan={11} className="muted">No trades logged yet.</td></tr>}
          </tbody>
        </table></div>
      </Card>

      {!STATIC && <div className="cols">
        <Card title="Watchlist" right={<span className="muted">star currencies in the Market tab</span>}>
          <table className="grid compact"><thead><tr><th>Currency</th><th className="r">Value (div)</th><th className="r">In live opps</th><th></th></tr></thead>
            <tbody>{(watch.data?.items ?? []).map((w: Json) => (
              <tr key={w.currency_id}><td><CurName cur={cur} id={w.currency_id} /></td><td className="r">{fmtSig(w.value_div, 4)}</td>
                <td className="r">{w.in_opportunities}</td>
                <td><button className="link" onClick={async () => { await api.del(`/api/watchlist/${w.currency_id}`); watch.reload() }}>remove</button></td></tr>))}
            </tbody></table>
        </Card>
        <Card title="Alerts" right={<span className="muted">{alerts.data?.discord_configured ? 'Discord webhook configured' : 'set alerts.discord_webhook_url in config.yaml'}</span>}>
          <table className="grid compact"><tbody>{(alerts.data?.items ?? []).slice(0, 30).map((a: Json) => (
            <tr key={a.id}><td className="muted">{new Date(a.created_at).toLocaleString()}</td><td>{a.kind}</td><td className="pre">{a.message}</td></tr>))}
            {(alerts.data?.items ?? []).length === 0 && <tr><td className="muted">No alerts yet.</td></tr>}
          </tbody></table>
        </Card>
      </div>}
    </div>
  )
}

const CHART_CONFIG = { displayModeBar: false }

/** Running clock for a trade in progress: time since it was started, ticking every second. */
/** Time worked on a trade in progress: ticks every second, stops while paused (paused time never counts). */
export function LiveTimer({ t }: { t: Json }) {
  const since: string = t.started_at
  const pausedAt = t.paused_at ? Date.parse(t.paused_at) : null
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    if (pausedAt) return
    const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id)
  }, [pausedAt])
  const sec = Math.max(0, Math.floor(((pausedAt ?? now) - Date.parse(since)) / 1000 - (t.paused_seconds ?? 0)))
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), x = sec % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  const txt = h > 0 ? `${h}h ${pad(m)}m ${pad(x)}s` : `${m}m ${pad(x)}s`
  return <span className={`live-timer${pausedAt ? ' paused' : ''}`} title={`started ${new Date(since).toLocaleString()}${pausedAt ? ' · paused' : ''}`}>{pausedAt ? '❚❚' : '●'} {txt}</span>
}

type Bucket = 'hour' | 'day' | 'week'
const BUCKET_MS: Record<Bucket, number> = { hour: 3600e3, day: 86400e3, week: 7 * 86400e3 }
const BUCKET_MAX: Record<Bucket, number> = { hour: 48, day: 60, week: 52 }       // how far back the chart reaches
const bucketStart = (ms: number, b: Bucket) => {
  const d = new Date(ms)
  d.setMinutes(0, 0, 0)
  if (b !== 'hour') d.setHours(0)
  if (b === 'week') d.setDate(d.getDate() - ((d.getDay() + 6) % 7))           // weeks start on Monday
  return d.getTime()
}
const bucketLabel = (ms: number, b: Bucket) => b === 'hour'
  ? new Date(ms).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
  : b === 'day' ? new Date(ms).toLocaleDateString([], { day: '2-digit', month: 'short' })
    : `week of ${new Date(ms).toLocaleDateString([], { day: '2-digit', month: 'short' })}`

/** Realized profit (div) per hour / day / week, as a running total up to now: replaces the win-rate box. */
export function ProfitChart({ items }: { items: Json[] }) {
  const [bucket, setBucket] = usePersisted<Bucket>('journal.profitBucket', 'day')
  const trades = items.filter(t => t.status === 'closed' && t.profit_div != null && (t.finished_at || t.created_at))
    .map(t => ({ at: Date.parse(t.finished_at ?? t.created_at), p: t.profit_div as number }))
  const series = useMemo(() => {
    if (!trades.length) return null
    const step = BUCKET_MS[bucket]
    const last = bucketStart(Date.now(), bucket)
    let first = bucketStart(Math.min(...trades.map(t => t.at)), bucket)
    first = Math.max(first, last - (BUCKET_MAX[bucket] - 1) * step)
    const before = trades.filter(t => t.at < first).reduce((a, t) => a + t.p, 0)    // older profit starts the total
    const xs: number[] = []; const per: number[] = []
    for (let b = first; b <= last; b = bucket === 'hour' ? b + step : bucketStart(b + step + 3600e3, bucket)) { xs.push(b); per.push(0) }  // days/weeks: +1h then floor, DST-safe
    for (const t of trades) {
      if (t.at < first) continue
      const k = xs.indexOf(bucketStart(t.at, bucket))
      if (k >= 0) per[k] += t.p
    }
    let run = before
    const total = per.map(p => (run += p))
    // one extra point a bucket earlier holding the total before the chart starts, so even one bucket draws a line
    const x0 = bucket === 'hour' ? first - step : bucketStart(first - step + 3600e3, bucket)
    return { x: [x0, ...xs].map(b => new Date(b)), total: [before, ...total], per: [0, ...per],
      labels: [x0, ...xs].map(b => bucketLabel(b, bucket)), end: run }
  }, [JSON.stringify(trades), bucket]) // eslint-disable-line react-hooks/exhaustive-deps
  const data = useMemo(() => series ? [{
    x: series.x, y: series.total, customdata: series.per, text: series.labels, type: 'scatter', mode: series.x.length > 30 ? 'lines' : 'lines+markers',
    line: { color: series.end >= 0 ? '#3fb950' : '#f85149', width: 2, shape: 'hv' }, marker: { size: 4 }, fill: 'tozeroy',
    fillcolor: series.end >= 0 ? 'rgba(63,185,80,.12)' : 'rgba(248,81,73,.12)',
    hovertemplate: '%{text}<br>%{customdata:+.1f} div · total %{y:.1f} div<extra></extra>',
  }] : [], [series])
  const layout = useMemo(() => {
    const ends = series ? [series.x[0], series.x[series.x.length - 1]] : []
    const short = (d: Date) => bucket === 'hour' ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString([], { day: '2-digit', month: 'short' })
    return { margin: { l: 28, r: 22, t: 4, b: 16 }, showlegend: false, hovermode: 'closest',
      xaxis: { showgrid: false, tickfont: { size: 9 }, tickmode: 'array', tickvals: ends, ticktext: ends.map(short) },   // first and last only
      yaxis: { tickfont: { size: 9 }, nticks: 3, zeroline: true } }
  }, [bucket, series])
  return (
    <div className="kpi kpi-chart">
      <div className="kpi-l row-between"><span className="ellipsis" title="Realized profit over time">Profit over time</span>
        <span className="mini-seg">{(['hour', 'day', 'week'] as Bucket[]).map(b =>
          <button key={b} className={b === bucket ? 'on' : ''} onClick={() => setBucket(b)} title={`${{ hour: 'Hourly', day: 'Daily', week: 'Weekly' }[b]} running total`}>
            {{ hour: 'H', day: 'D', week: 'W' }[b]}</button>)}</span></div>
      {!series ? <div className="kpi-s">finish a trade to start the chart</div>
        : <Plot height={62} data={data} layout={layout} config={CHART_CONFIG} />}
    </div>
  )
}

/** Hosted page only: the journal lives in this browser, so offer a backup file (and say so plainly). */
export function BrowserStorageNote({ onImported }: { onImported: () => void }) {
  const [msg, setMsg] = useState<string | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const download = () => {
    const { name, text, count } = exportJournal()
    saveFile(name, text)
    setMsg(`Saved ${count} trade${count === 1 ? '' : 's'} to ${name}.`)
  }
  const upload = async (f: File | undefined) => {
    if (!f) return
    try {
      const { added, skipped, routes } = importJournal(await f.text())
      setMsg(`Imported ${added} trade${added === 1 ? '' : 's'}${skipped ? ` (${skipped} already here or unreadable, skipped)` : ''}${routes ? ` and ${routes} saved route${routes === 1 ? '' : 's'}` : ''}.`)
      onImported()
    } catch (e) { setMsg((e as Error).message) }
    if (fileRef.current) fileRef.current.value = ''
  }
  return (
    <div className="banner local-note">
      <span>Your trades are saved <b>in this browser only</b>: nothing is uploaded. They don't sync to other devices, and
        clearing this site's data deletes them, so export a backup now and then.</span>
      <span className="row gap nowrap">
        <button onClick={download}>Export backup</button>
        <button onClick={() => fileRef.current?.click()}>Import backup</button>
        <input ref={fileRef} type="file" accept="application/json,.json" hidden onChange={e => upload(e.target.files?.[0])} />
      </span>
      {msg && <span className="small">{msg}</span>}
    </div>
  )
}

/** Download text as a file (no server round trip). */
export function saveFile(name: string, text: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }))
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

/** Local app: download the server's journal as a backup file (importable on the hosted page). */
export async function exportLocalJournal() {
  try {
    const d = await api.get('/api/trades/export')          // + this browser's saved routes
    saveFile(`poe2ai-journal-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify({ ...d, routes: loadRoutes() }, null, 1))
  } catch (e) { alert(`Export failed: ${(e as Error).message}`) }
}

/** Overview: trades in progress (shown only while there is at least one), with finish / pause / edit. */
export function OpenTrades({ rev, logTrade, openJournal }: { rev: number; logTrade: (d: TradeDraft) => void; openJournal: () => void }) {
  const trades = useData<Json>('/api/trades', 60000, [rev])
  const open: Json[] = (trades.data?.items ?? []).filter((t: Json) => t.status === 'open')
  const cur = trades.data?.currencies ?? {}
  if (!open.length) return null
  const routeOf = (t: Json): string[] => t.legs?.length ? [...t.legs.map((l: Json) => l.give_currency), t.legs[t.legs.length - 1].get_currency] : (t.route ?? [t.currency])
  const pause = async (t: Json) => { await api.post(`/api/trades/${t.id}/pause?paused=${!t.paused}`); trades.reload() }
  return (
    <Card title={open.length === 1 ? 'Trade in progress' : `Trades in progress (${open.length})`} className="open-trades"
      right={<button className="link" onClick={openJournal}>Journal →</button>}>
      {open.map(t => (
        <div key={t.id} className="open-trade">
          <div className="open-trade-route"><RouteView cur={cur} route={routeOf(t)} />{t.notes && <div className="muted small">{t.notes}</div>}</div>
          <div className="open-trade-nums">
            {t.paused ? <span className="badge paused">paused</span> : <span className="badge open">in progress</span>}
            {t.started_at && <LiveTimer t={t} />}
            <span className="muted">in</span> {t.amount_in != null ? <Amt cur={cur} id={t.currency} v={t.amount_in} d={0} size={18} /> : '—'}
            {t.amount_out != null ? <><span className="muted">out</span> <Amt cur={cur} id={t.currency} v={t.amount_out} d={0} size={18} />
              {t.profit != null && <b className={t.profit >= 0 ? 'good' : 'bad'}>{t.profit >= 0 ? '+' : ''}{fmt(t.profit, 1)}</b>}</>
              : t.expected_out != null && <><span className="muted" title="What the model expected at your size">expected</span> <Amt cur={cur} id={t.currency} v={t.expected_out} d={1} size={18} /></>}
            {t.gold ? <span title={GOLD_HELP}><Gold v={t.gold} unknown={t.gold_unknown_legs} size={18} /></span> : null}
          </div>
          <div className="row gap">
            <button className="primary" onClick={() => logTrade({ trade: t, cur })}>Finish</button>
            <button onClick={() => pause(t)}>{t.paused ? 'Resume' : 'Pause'}</button>
            <button onClick={() => logTrade({ trade: t, cur, edit: true })}>Edit</button>
          </div>
        </div>))}
    </Card>
  )
}
