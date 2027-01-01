import { Fragment, useState } from 'react'
import { api, type Json, type TradeDraft } from '../api'
import { fmt, fmtSig, hm, minutes, name, pct } from '../format'
import { useData } from '../useData'
import { Card, CurName, ErrorBox, Kpi, RouteView } from '../components/ui'

const EVENT_LABEL: Record<string, string> = {
  'exchange-posted': 'order posted', 'exchange-filled': 'order filled', 'exchange-other': 'exchange',
  'trade-accepted': 'player trade accepted', 'trade-cancelled': 'player trade cancelled',
}

export function Journal({ rev, logTrade }: { rev: number; logTrade: (d: TradeDraft) => void }) {
  const trades = useData<Json>('/api/trades', 60000, [rev])
  const game = useData<Json>('/api/game/status', 30000, [rev])
  const events = useData<Json>('/api/game/events?hours=48&limit=200', 30000, [rev])
  const watch = useData<Json>('/api/watchlist', 120000)
  const alerts = useData<Json>('/api/alerts', 120000)
  const [open, setOpen] = useState<number | null>(null)
  const s = trades.data?.summary
  const cal = s?.calibration
  const cur = watch.data?.currencies ?? {}
  const g = game.data
  return (
    <div className="stack">
      <div className="kpis">
        <Kpi label="Finished trades" value={s?.n ?? 0} sub={s?.open ? `${s.open} in progress` : undefined} />
        <Kpi label="Realized profit" value={`${fmt(s?.realized_profit_div, 2)} div`} tone={(s?.realized_profit_div ?? 0) >= 0 ? 'good' : 'bad'} />
        <Kpi label="Win rate" value={pct(s?.win_rate, 0)} />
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
            <th className="r">ROI</th><th className="r">vs expected</th><th className="r">Time</th><th></th></tr></thead>
          <tbody>{(trades.data?.items ?? []).map((t: Json) => {
            const route: string[] | null = t.route ?? (t.legs?.length ? [t.legs[0].give_currency, ...t.legs.map((l: Json) => l.get_currency)] : null)
            return (
              <Fragment key={t.id}>
                <tr className="clickable" onClick={() => setOpen(open === t.id ? null : t.id)}>
                  <td className="muted">{new Date(t.finished_at ?? t.started_at ?? t.created_at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}</td>
                  <td>{route ? <RouteView cur={cur} route={route} compact /> : (t.description ?? '—')}</td>
                  <td>{t.status === 'open' && <span className="badge open">in progress</span>}</td>
                  <td className="r">{fmt(t.amount_in, 2)} <span className="muted">{name(cur, t.currency)}</span></td>
                  <td className="r">{t.amount_out != null ? fmt(t.amount_out, 2) : '—'}</td>
                  <td className={`r ${t.profit == null ? '' : t.profit >= 0 ? 'good' : 'bad'}`}>{t.profit != null ? fmt(t.profit, 2) : ''}
                    {t.profit_div != null && t.currency !== 'divine' && <span className="muted small"> ({fmt(t.profit_div, 2)} div)</span>}</td>
                  <td className="r">{pct(t.roi, 2)}</td>
                  <td className="r">{pct(t.vs_expected, 2)}</td>
                  <td className="r muted">{t.duration_minutes ? minutes(t.duration_minutes) : ''}</td>
                  <td onClick={e => e.stopPropagation()} className="nowrap">
                    <button className="link" onClick={() => logTrade({ trade: t, cur })}>{t.status === 'open' ? 'finish' : 'edit'}</button>{' · '}
                    <button className="link" onClick={async () => { if (confirm('Delete this trade from the journal?')) { await api.del(`/api/trades/${t.id}`); trades.reload() } }}>delete</button>
                  </td>
                </tr>
                {open === t.id && (
                  <tr className="legs-detail"><td colSpan={10}>
                    {t.legs?.length ? (
                      <table className="grid compact">
                        <thead><tr><th>#</th><th>Gave</th><th>Received</th><th className="r">Your rate</th><th className="r">Market (VWAP)</th>
                          <th className="r">You paid vs market</th><th className="r">Model assumed</th></tr></thead>
                        <tbody>{t.legs.map((l: Json, i: number) => (
                          <tr key={i}><td>{i + 1}</td>
                            <td>{l.give_qty != null ? fmt(l.give_qty, 0) : '…'} <CurName cur={cur} id={l.give_currency} /></td>
                            <td>{l.get_qty != null ? fmt(l.get_qty, 0) : '…'} <CurName cur={cur} id={l.get_currency} /></td>
                            <td className="r">{fmtSig(l.actual_rate, 5)}</td>
                            <td className="r muted">{fmtSig(l.market_rate, 5)}</td>
                            <td className={`r ${l.realized_cost == null ? '' : l.realized_cost <= (l.model_cost ?? 0) ? 'good' : 'bad'}`}>{pct(l.realized_cost, 2)}</td>
                            <td className="r muted">{pct(l.model_cost, 2)}</td></tr>))}
                        </tbody>
                      </table>) : <span className="muted">Logged without steps.</span>}
                    {t.leftover_ex ? <p className="small muted">Leftover intermediate currency worth {fmt(t.leftover_ex, 0)} ex is included in profit.</p> : null}
                    {t.notes && <p className="small">{t.notes}</p>}
                    {!t.legs?.some((l: Json) => l.market_rate != null) && t.legs?.length > 0 &&
                      <p className="small muted">No market rate was available for these pairs when logged (thin pair, or no snapshot loaded).</p>}
                  </td></tr>)}
              </Fragment>)
          })}
            {(trades.data?.items ?? []).length === 0 && <tr><td colSpan={10} className="muted">No trades logged yet.</td></tr>}
          </tbody>
        </table></div>
      </Card>

      <Card title="Game activity (from Client.txt)" right={<span className="muted small">
        {g ? (g.found ? `watching ${g.path?.split('/').slice(-3).join('/')}` : g.enabled ? 'Client.txt not found: set game_log.path in config.yaml' : 'disabled') : ''}</span>}>
        <p className="muted small">The game log records <i>when</i> you used the Currency Exchange, not what or how much, so quantities still have to be typed.
          It is used to fill in trade times and to remind you to log a trade. Chat is never read into the app.</p>
        {g?.suggestion && <p className="small">Latest unlogged exchange activity: <b>{hm(g.suggestion.started_at)}–{hm(g.suggestion.finished_at)}</b> ({g.suggestion.n_posted} posted, {g.suggestion.n_filled} filled)
          {' '}<button className="link" onClick={() => logTrade({})}>log it</button></p>}
        <div className="table-wrap scroll-y"><table className="grid compact"><tbody>
          {(events.data?.items ?? []).map((e: Json) => (
            <tr key={e.id}><td className="muted nowrap">{new Date(e.at).toLocaleString([], { dateStyle: 'short', timeStyle: 'medium' })}</td>
              <td className={e.kind === 'exchange-filled' ? 'good' : ''}>{EVENT_LABEL[e.kind] ?? e.kind}</td>
              <td className="muted">{e.text}</td><td className="muted small">{e.trade_id ? `trade #${e.trade_id}` : ''}</td></tr>))}
          {(events.data?.items ?? []).length === 0 && <tr><td className="muted">No exchange activity in the last 48 hours.</td></tr>}
        </tbody></table></div>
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
