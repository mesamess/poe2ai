import type { Json, Opportunity } from '../api'
import { ago, compact, fmt, hm, minutes, pct, signedPct, GOLD_HELP, goldText } from '../format'
import { useData } from '../useData'
import { Card, ErrorBox, Kpi, Loading, RouteView, StatusBadge, TierBadge, confTone } from '../components/ui'

export function Overview({ status, openOpp }: { status: Json; openOpp: (key: string) => void }) {
  const opps = useData<Json>('/api/opportunities?limit=10', 60000, [status?.snapshot?.epoch])
  const movers = useData<Json>('/api/analytics/movers', 120000, [status?.snapshot?.epoch])
  if (!status) return <Loading />
  const best: Opportunity | null = status.best_opportunity
  const cur = opps.data?.currencies ?? {}
  const snap = status.snapshot
  return (
    <div className="stack">
      <div className="kpis">
        <Kpi label="League" value={status.league} sub={status.ex_per_div ? `1 Divine = ${fmt(status.ex_per_div, 1)} Exalted` : ''} />
        <Kpi label="Market snapshot" value={snap ? ago(snap.snapshot_time) : '—'} tone={snap?.stale ? 'bad' : 'good'}
          sub={snap ? `window ${hm(snap.window_start)}–${hm(snap.snapshot_time)} · next ≈ ${hm(status.scanner?.next_snapshot_expected_at)}` : 'no data yet'} />
        <Kpi label="Currencies / pairs" value={`${status.currencies_tracked ?? '—'} / ${status.pairs_tracked ?? '—'}`} sub={`${compact(status.cycles_found)} cycles evaluated`} />
        <Kpi label="Opportunities" value={status.counts?.opportunity_families ?? '—'}
          sub={`${status.counts?.high_confidence ?? 0} high-confidence · ${status.counts?.executable_routes ?? 0} executable routes`} />
        <Kpi label="Aggregate potential" value={`${fmt(status.aggregate_potential_profit_div, 1)} div`}
          sub={`high-confidence only: ${fmt(status.aggregate_high_confidence_profit_div, 1)} div (upper bound)`} />
      </div>

      {best && (
        <Card title="Best current opportunity (risk-adjusted)" className="best" right={<button onClick={() => openOpp(best.key)}>Details →</button>}>
          <div className="best-grid">
            <div>
              <RouteView cur={cur} route={best.route} />
              <div className="row gap mt"><TierBadge tier={best.tier} /><StatusBadge status={best.status} />
                <span className={`badge style-${best.execution_style}`}>{best.execution_style === 'flip' ? 'flip: post orders' : 'take existing orders'}</span></div>
            </div>
            <Kpi label="Invest" value={`${fmt(best.invested_units, 0)} ${cur[best.start]?.name ?? best.start}`} sub={`≈ ${fmt(best.invested_div, 1)} div`} />
            <Kpi label="Est. net profit" value={`${fmt(best.net_profit_div, 2)} div`} sub={`${pct(best.net_roi)} ROI · gross ${fmt(best.gross_profit_div, 2)}`} tone="good" />
            <Kpi label="Confidence" value={fmt(best.confidence, 0)} tone={confTone(best.confidence)} sub={`liquidity ${fmt(best.liquidity_score, 0)}`} />
            <Kpi label="Trades / time" value={`${best.n_steps} / ${minutes(best.minutes)}`} sub={<span title={GOLD_HELP}>{goldText(best.gold, best.gold_unknown_legs)} · seen {best.epochs_seen}h</span>} />
          </div>
        </Card>
      )}

      <div className="cols">
        <Card title="Top opportunities" right={<span className="muted">one route per mispricing family</span>}>
          <ErrorBox error={opps.error} />
          <div className="table-wrap"><table className="grid compact">
            <thead><tr><th>Route</th><th>Tier</th><th className="r">Net div</th><th className="r">ROI</th><th className="r">Conf</th></tr></thead>
            <tbody>
              {(opps.data?.items ?? []).map((o: Opportunity) => (
                <tr key={o.key} className="clickable" onClick={() => openOpp(o.key)}>
                  <td><RouteView cur={cur} route={o.route} /></td><td><TierBadge tier={o.tier} /></td>
                  <td className="r">{fmt(o.net_profit_div, 2)}</td><td className="r">{pct(o.net_roi)}</td>
                  <td className={`r ${confTone(o.confidence)}`}>{fmt(o.confidence, 0)}</td>
                </tr>))}
            </tbody>
          </table></div>
        </Card>
        <div className="stack">
          <Card title="Data sources">
            <table className="grid compact"><tbody>
              {Object.entries(status.sources ?? {}).map(([k, v]: [string, Json]) => (
                <tr key={k}><td>{k}</td><td className={v.ok === false ? 'bad' : 'good'}>{v.ok === false ? 'unavailable' : 'ok'}</td>
                  <td className="muted">{v.error ?? (v.pairs ? `${v.pairs} pairs` : v.items ? `${v.items} items` : v.reference_rates != null ? `${v.reference_rates} ref. rates, ${v.ranges} ranges` : '')}</td></tr>))}
            </tbody></table>
          </Card>
          <Card title="Structural quote premiums" right={<span className="muted" title="Median deviation of item→currency pairs vs consensus">?</span>}>
            <p className="muted small">How much more (+) or less (−) of each currency items fetch compared with consensus value. Large values mean flips between quote currencies, not instant arbitrage.</p>
            <div className="row gap">{Object.entries(status.quote_bias_pct ?? {}).map(([k, v]) => (
              <Kpi key={k} label={k} value={signedPct(v as number)} tone={Math.abs(v as number) > 5 ? 'warn' : ''} />))}</div>
          </Card>
          <Card title="Unusual price moves">
            {(movers.data?.items ?? []).length === 0 ? <p className="muted small">Needs a few hourly snapshots of our own history.</p> :
              <table className="grid compact"><tbody>{movers.data.items.slice(0, 8).map((m: Json) => (
                <tr key={m.currency_id}><td>{movers.data.currencies[m.currency_id]?.name ?? m.currency_id}</td>
                  <td className="r">{signedPct(m.last_change_pct)}</td><td className="r muted">z {fmt(m.z, 1)}</td></tr>))}</tbody></table>}
          </Card>
        </div>
      </div>

      <Card title="Read before trading" className="limits">
        <ul>{(status.limitations ?? []).map((l: string, i: number) => <li key={i}>{l}</li>)}</ul>
      </Card>
    </div>
  )
}
