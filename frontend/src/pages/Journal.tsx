import { Fragment, useMemo, useState } from 'react'
import { api, type Json, type TradeDraft } from '../api'
import { GOLD_HELP, compact, fmt, fmtSig, goldText, minutes, name, pct } from '../format'
import { useData } from '../useData'
import { Card, CurName, ErrorBox, Icon, Kpi, Ratio, RouteView } from '../components/ui'
import { Plot } from '../components/Plot'

export function Journal({ rev, logTrade }: { rev: number; logTrade: (d: TradeDraft) => void }) {
  const trades = useData<Json>('/api/trades', 60000, [rev])
  const watch = useData<Json>('/api/watchlist', 120000)
  const alerts = useData<Json>('/api/alerts', 120000)
  const [open, setOpen] = useState<number | null>(null)
  const s = trades.data?.summary
  const cal = s?.calibration
  const cur = watch.data?.currencies ?? {}
  return (
    <div className="stack">
      <div className="kpis">
        <Kpi label="Finished trades" value={s?.n ?? 0}
          sub={[s?.open ? `${s.open} in progress` : '', s?.drafts ? `${s.drafts} draft${s.drafts > 1 ? 's' : ''}` : ''].filter(Boolean).join(' · ') || undefined} />
        <Kpi label="Realized profit" value={<span className="qc"><Icon cur={cur} id="divine" />{fmt(Math.round(s?.realized_profit_div ?? 0), 0)}<span className="kpi-name">{name(cur, 'divine')}</span></span>} tone={(s?.realized_profit_div ?? 0) >= 0 ? 'good' : 'bad'} />
        <ProfitChart items={trades.data?.items ?? []} />
        <Kpi label="Gold spent" value={<span title={GOLD_HELP}>{s?.has_gold_fees === false ? '—' : goldText(s?.gold_spent ?? 0, s?.gold_unknown_legs)}</span>}
          sub={s?.has_gold_fees === false ? 'fee list not loaded yet: run a scan' : 'worked out from the Currency Exchange fee list'} />
        <Kpi label="Actual vs expected" value={pct(s?.avg_vs_expected, 2)} sub="final amount vs the model at your size" />
        <Kpi label="Cost per step" value={cal?.n_steps ? `${pct(cal.median_realized_cost, 2)} real` : '—'}
          sub={cal?.n_steps ? `model assumed ${pct(cal.median_model_cost, 2)} · ${cal.verdict}` : 'log trades to calibrate the model'}
          tone={cal?.verdict === 'model too optimistic' ? 'bad' : cal?.verdict === 'model about right' ? 'good' : undefined} />
      </div>
      {cal?.suggested_base_half_spread != null && (
        <div className="banner">Based on {cal.n_steps} logged steps, set <code>model.base_half_spread: {cal.suggested_base_half_spread}</code> in config.yaml
          so the scanner's cost estimates match what you actually pay.</div>)}

      <Card title="Trades" right={<button className="primary" onClick={() => logTrade({})}>+ Log a trade</button>}>
        <ErrorBox error={trades.error} />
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
                  <td>{t.status === 'open' && <span className="badge open">in progress</span>}
                    {t.status === 'draft' && <span className="badge draft" title="Autosaved from the log-trade window; not counted in any statistic until you save it">draft</span>}</td>
                  <td className="r">{fmt(t.amount_in, 2)} <span className="muted">{name(cur, t.currency)}</span></td>
                  <td className="r">{t.amount_out != null ? fmt(t.amount_out, 2) : '—'}</td>
                  <td className={`r ${t.profit == null ? '' : t.profit >= 0 ? 'good' : 'bad'}`}>{t.profit != null ? fmt(t.profit, 2) : ''}
                    {t.profit_div != null && t.currency !== 'divine' && <span className="muted small"> ({fmt(t.profit_div, 2)} div)</span>}</td>
                  <td className="r">{pct(t.roi, 2)}</td>
                  <td className="r">{pct(t.vs_expected, 2)}</td>
                  <td className="r muted" title={t.gold_per_div_profit ? `${compact(t.gold_per_div_profit)} gold per div of profit` : GOLD_HELP}>
                    {t.gold ? goldText(t.gold, t.gold_unknown_legs).replace(' gold', '') : t.legs?.length ? '—' : ''}</td>
                  <td className="r muted">{t.duration_minutes ? minutes(t.duration_minutes) : ''}</td>
                  <td onClick={e => e.stopPropagation()} className="nowrap">
                    <button className="link" onClick={() => logTrade({ trade: t, cur })}>{t.status === 'open' ? 'finish' : t.status === 'draft' ? 'continue' : 'edit'}</button>{' · '}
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

      <div className="cols">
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
      </div>
    </div>
  )
}

const CHART_CONFIG = { displayModeBar: false, staticPlot: false }

/** Cumulative realized profit (div) over finished trades, in time order: replaces the win-rate box. */
function ProfitChart({ items }: { items: Json[] }) {
  const pts = items.filter(t => t.status === 'closed' && t.profit_div != null && (t.finished_at || t.created_at))
    .map(t => ({ at: t.finished_at ?? t.created_at, p: t.profit_div as number }))
    .sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
  // x = trade number (0 = start), so a handful of trades on the same day still reads as a line; hover shows the date
  let run = 0
  const ys = pts.length ? [0, ...pts.map(p => (run += p.p))] : []
  const labels = pts.length ? ['start', ...pts.map(p => new Date(p.at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }))] : []
  const data = useMemo(() => [{ x: ys.map((_, i) => i), y: ys, text: labels, type: 'scatter', mode: 'lines+markers',
    line: { color: run >= 0 ? '#3fb950' : '#f85149', width: 2 }, marker: { size: 5 }, fill: 'tozeroy',
    fillcolor: run >= 0 ? 'rgba(63,185,80,.12)' : 'rgba(248,81,73,.12)',
    hovertemplate: '%{text}<br>%{y:.1f} div total<extra></extra>' }], [JSON.stringify(ys)]) // eslint-disable-line react-hooks/exhaustive-deps
  const layout = useMemo(() => ({ margin: { l: 28, r: 6, t: 4, b: 4 }, showlegend: false, hovermode: 'closest',
    xaxis: { visible: false }, yaxis: { tickfont: { size: 9 }, nticks: 3, zeroline: true } }), [])
  return (
    <div className="kpi kpi-chart">
      <div className="kpi-l">Profit over time</div>
      {pts.length === 0 ? <div className="kpi-s">finish a trade to start the chart</div>
        : <Plot height={62} data={data} layout={layout} config={CHART_CONFIG} />}
    </div>
  )
}
