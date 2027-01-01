import { useState } from 'react'
import { api, type CurrencyMap, type Json } from '../api'
import { GOLD_HELP, compact, fmt, goldText, minutes, name, pct, signedPct } from '../format'
import { Card, CurName, ErrorBox, RouteView, Ratio } from '../components/ui'

export function RoutePlanner({ currencies }: { currencies: CurrencyMap }) {
  const [frm, setFrm] = useState('chaos')
  const [to, setTo] = useState('divine')
  const [amount, setAmount] = useState('500')
  const [res, setRes] = useState<Json | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const opts = Object.entries(currencies).sort((a, b) => a[1].name.localeCompare(b[1].name))
  const run = async () => {
    setBusy(true)
    try { setRes(await api.get(`/api/route?frm=${frm}&to=${to}&amount=${Number(amount)}`)); setErr(null) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const cur: CurrencyMap = res?.currencies ?? currencies
  return (
    <div className="stack">
      <Card title="Conversion route planner">
        <p className="muted small">I hold X and want Y: find the best conversion path (up to 3 trades) after spreads, impact and whole-item rounding, compared with the direct pair. Credible routes are listed first. Dimmed routes claim gains too large to trust or use legs far from consensus.</p>
        <div className="filters">
          <label>Give <input value={amount} onChange={e => setAmount(e.target.value)} size={8} /></label>
          <select value={frm} onChange={e => setFrm(e.target.value)}>{opts.map(([id, c]) => <option key={id} value={id}>{c.name}</option>)}</select>
          <span>→</span>
          <select value={to} onChange={e => setTo(e.target.value)}>{opts.map(([id, c]) => <option key={id} value={id}>{c.name}</option>)}</select>
          <button onClick={run} disabled={busy}>{busy ? 'Searching…' : 'Find routes'}</button>
        </div>
        <ErrorBox error={err} />
        {res && (res.routes.length === 0 ? <p className="muted">No route found with sufficient liquidity.</p> : (
          <table className="grid">
            <thead><tr><th>Path</th><th className="r">You receive</th><th className="r">vs direct</th><th className="r">Value kept</th>
              <th className="r">Weakest leg vol/h</th><th className="r">Time</th><th className="r" title={GOLD_HELP}>Gold fee</th><th>Flags</th></tr></thead>
            <tbody>{res.routes.map((r: Json, i: number) => (
              <tr key={i} className={r.credible ? '' : 'suspect'} title={r.credible ? '' : 'Treat with suspicion: implausible gain or far-off-consensus leg'}>
                <td><RouteView cur={cur} route={r.path} /></td>
                <td className="r"><b>{fmt(r.amount_out, 0)}</b> <CurName cur={cur} id={to} /></td>
                <td className={`r ${r.path.length === 2 ? 'muted' : r.vs_direct_pct > 0 ? 'good' : r.vs_direct_pct < 0 ? 'bad' : ''}`}>{r.path.length === 2 ? 'direct' : signedPct(r.vs_direct_pct)}</td>
                <td className="r" title="value out / value in at consensus">{pct(r.efficiency)}</td>
                <td className="r">{compact(r.min_leg_value_ex)} ex</td>
                <td className="r">{minutes(r.minutes)}</td>
                <td className="r muted">{r.gold != null ? goldText(r.gold, r.gold_unknown_legs) : '—'}</td>
                <td>{(r.flags ?? []).map((f: string) => <span key={f} className="flag">{f}</span>)}</td>
              </tr>))}
            </tbody>
          </table>))}
        {res?.routes?.[0] && (
          <div className="small muted mt">Best route legs: {res.routes[0].legs.map((l: Json, i: number) =>
            <span key={i}>{i > 0 && ' · '}{fmt(l.q_spent, 0)} {name(cur, l.frm)} → {fmt(l.q_out, 0)} {name(cur, l.to)} at <Ratio cur={cur} frm={l.frm} to={l.to} rate={l.r_eff} size={14} /></span>)}</div>
        )}
      </Card>
    </div>
  )
}
