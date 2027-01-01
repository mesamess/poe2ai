import type { Json, Opportunity, TradeDraft } from '../api'
import { OpenTrades } from './Journal'
import { ago, compact, fmt, hm, minutes, pct, signedPct, GOLD_HELP } from '../format'
import { useData } from '../useData'
import { Amt, Card, ErrorBox, Gold, Icon, Kpi, Loading, RouteView, StatusBadge, TierBadge, confTone } from '../components/ui'

export function Overview({ status, openOpp, rev, logTrade, openJournal }: { status: Json; openOpp: (key: string) => void; rev: number; logTrade: (d: TradeDraft) => void; openJournal: () => void }) {
  const opps = useData<Json>('/api/opportunities?limit=10', 60000, [status?.snapshot?.epoch])
  const movers = useData<Json>('/api/analytics/movers', 120000, [status?.snapshot?.epoch])
  if (!status) return <Loading />
  const best: Opportunity | null = status.best_opportunity
  const cur = opps.data?.currencies ?? {}
  const snap = status.snapshot
  return (
    <div className="stack">
      <OpenTrades rev={rev} logTrade={logTrade} openJournal={openJournal} />
      <div className="kpis">
        <Kpi label="League" value={status.league} sub={status.ex_per_div ? <span className="amt">1<Icon cur={cur} id="divine" size={15} />= <Amt cur={cur} id="exalted" v={status.ex_per_div} d={1} size={15} /></span> : ''} />
        <Kpi label="Market snapshot" value={snap ? ago(snap.snapshot_time) : '—'} tone={snap?.stale ? 'bad' : 'good'}
          sub={snap ? `window ${hm(snap.window_start)}–${hm(snap.snapshot_time)} · next ≈ ${hm(status.scanner?.next_snapshot_expected_at)}` : 'no data yet'} />
        <Kpi label="Currencies / pairs" value={`${status.currencies_tracked ?? '—'} / ${status.pairs_tracked ?? '—'}`} sub={`${compact(status.cycles_found)} cycles evaluated`} />
        <Kpi label="Opportunities" value={status.counts?.opportunity_families ?? '—'}
          sub={`${status.counts?.high_confidence ?? 0} high-confidence · ${status.counts?.executable_routes ?? 0} executable routes`} />
        <Kpi label="Aggregate potential" value={<Amt cur={cur} id="divine" v={status.aggregate_potential_profit_div} d={1} size={22} />}
          sub={<span>high-confidence only: <Amt cur={cur} id="divine" v={status.aggregate_high_confidence_profit_div} d={1} size={15} /> (upper bound)</span>} />
      </div>

      {best && (
        <Card title="Best current opportunity (risk-adjusted)" className="best" right={<button onClick={() => openOpp(best.key)}>Details →</button>}>
          <div className="best-grid">
            <div>
              <RouteView cur={cur} route={best.route} />
              <div className="row gap mt"><TierBadge tier={best.tier} /><StatusBadge status={best.status} />
                <span className={`badge style-${best.execution_style}`}>{best.execution_style === 'flip' ? 'flip: post orders' : 'take existing orders'}</span></div>
            </div>
            <Kpi label="Invest" value={<Amt cur={cur} id={best.start} v={best.invested_units} d={0} size={22} />} sub={<span className="amt">≈ <Amt cur={cur} id="divine" v={best.invested_div} d={1} size={15} /></span>} />
            <Kpi label="Est. net profit" value={<Amt cur={cur} id="divine" v={best.net_profit_div} size={22} />} sub={<span>{pct(best.net_roi)} ROI · gross <Amt cur={cur} id="divine" v={best.gross_profit_div} size={15} /></span>} tone="good" />
            <Kpi label="Confidence" value={fmt(best.confidence, 0)} tone={confTone(best.confidence)} sub={`liquidity ${fmt(best.liquidity_score, 0)}`} />
            <Kpi label="Trades / time" value={`${best.n_steps} / ${minutes(best.minutes)}`} sub={<span title={GOLD_HELP}><Gold v={best.gold} unknown={best.gold_unknown_legs} size={15} /> · seen {best.epochs_seen}h</span>} />
          </div>
        </Card>
      )}

      <div className="cols">
        <Card title="Top opportunities" right={<span className="muted">one route per mispricing family</span>}>
          <ErrorBox error={opps.error} />
          <div className="table-wrap"><table className="grid compact">
            <thead><tr><th>Route</th><th>Tier</th><th className="r"><span className="amt">Net<Icon cur={cur} id="divine" size={14} /></span></th><th className="r">ROI</th><th className="r">Conf</th></tr></thead>
            <tbody>
              {(opps.data?.items ?? []).map((o: Opportunity) => (
                <tr key={o.key} className="clickable" onClick={() => openOpp(o.key)}>
                  <td><RouteView cur={cur} route={o.route} /></td><td><TierBadge tier={o.tier} /></td>
                  <td className="r"><Amt cur={cur} id="divine" v={o.net_profit_div} size={15} /></td><td className="r">{pct(o.net_roi)}</td>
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
