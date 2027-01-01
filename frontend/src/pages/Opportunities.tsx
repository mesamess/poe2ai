import { useMemo } from 'react'
import { lastRepeatable, repeatOf, type CurrencyMap, type Json, type Leg, type Opportunity, type TradeDraft } from '../api'
import { FLAG_HELP, GOLD_HELP, ago, compact, fmt, goldText, minutes, name, pct } from '../format'
import { STATIC } from '../staticApi'
import { useData, useEscape, usePersisted } from '../useData'
import { Plot } from '../components/Plot'
import { Table, type Column } from '../components/Table'
import { MyRoutesCard, SaveRouteButton } from '../components/MyRoutes'
import { ROUTE_PREFIX } from '../myRoutes'
import { Amt, Bar, Card, CurName, ErrorBox, Flag, Gold, Icon, Kpi, Loading, Ratio, RouteView, StatusBadge, TierBadge, confTone } from '../components/ui'

export function Opportunities({ epoch, openOpp, logTrade }: { epoch?: number; openOpp: (key: string) => void; logTrade: (d: TradeDraft) => void }) {
  // filters persist across tab switches and reloads; ROI/confidence/steps/gold/start are shared with the mobile view
  const [tier, setTier] = usePersisted('opp.desktop.tier', '')
  const [status, setStatus] = usePersisted('opp.desktop.status', '')
  const [start, setStart] = usePersisted('opp.start', '')
  const [minRoi, setMinRoi] = usePersisted('opp.minRoi', '')
  const [minConf, setMinConf] = usePersisted('opp.minConf', '')
  const [maxSteps, setMaxSteps] = usePersisted('opp.maxSteps', '')
  const [primary, setPrimary] = usePersisted('opp.desktop.primary', true)
  const [theo, setTheo] = usePersisted('opp.desktop.theo', false)
  const [maxGold, setMaxGold] = usePersisted('opp.maxGold', '')
  const anyFilter = !!(tier || status || start || minRoi || minConf || maxSteps || maxGold || !primary || theo)
  const clearFilters = () => { setTier(''); setStatus(''); setStart(''); setMinRoi(''); setMinConf(''); setMaxSteps(''); setMaxGold(''); setPrimary(true); setTheo(false) }
  const q = new URLSearchParams()
  if (tier) q.set('tier', tier)
  if (status) q.set('status', status)
  if (start) q.set('start', start)
  if (minRoi) q.set('min_roi', String(Number(minRoi) / 100))
  if (minConf) q.set('min_confidence', minConf)
  if (maxSteps) q.set('max_steps', maxSteps)
  q.set('primary_only', String(primary))
  q.set('include_theoretical', String(theo))
  const { data, error, loading } = useData<Json>(`/api/opportunities?${q}`, 60000, [epoch])
  const cur: CurrencyMap = data?.currencies ?? {}
  const myTrades = useData<Json>('/api/trades', 0, [epoch])
  const lastRep = lastRepeatable(myTrades.data?.items)

  const columns: Column<Opportunity>[] = useMemo(() => [
    ...([{ key: 'log', label: '', title: 'Log a trade you made on this route',
      render: o => <button className="plus" title="Log a trade on this route" onClick={e => { e.stopPropagation(); logTrade({ oppKey: o.key, cur }) }}>+</button> } as Column<Opportunity>]),
    { key: 'route', label: 'Trading route', render: o => <RouteView cur={cur} route={o.route} />, value: o => o.key },
    { key: 'start', label: 'Start / end', render: o => <CurName cur={cur} id={o.start} />, value: o => o.start },
    { key: 'invest', label: 'Investment', align: 'right', value: o => o.invested_div,
      render: o => <span title={`${fmt(o.invested_units, 0)} ${name(cur, o.start)}`}>{fmt(o.invested_units, 0)} <span className="muted">({fmt(o.invested_div, 1)} div)</span></span> },
    { key: 'ret', label: 'Expected return', align: 'right', value: o => o.expected_return_units, render: o => fmt(o.expected_return_units, 1) },
    { key: 'gross', label: 'Gross div', align: 'right', value: o => o.gross_profit_div, render: o => fmt(o.gross_profit_div, 2) },
    { key: 'net', label: 'Net div', align: 'right', value: o => o.net_profit_div,
      render: o => <b className={o.net_profit_div > 0 ? 'good' : 'bad'}>{fmt(o.net_profit_div, 2)}</b> },
    { key: 'roi', label: 'ROI', align: 'right', value: o => o.net_roi, render: o => pct(o.net_roi) },
    { key: 'gold', label: 'Gold fee', align: 'right', value: o => o.gold ?? 0, title: GOLD_HELP,
      render: o => <span className="muted">{o.gold != null ? goldText(o.gold, o.gold_unknown_legs).replace(' gold', '') : '—'}</span> },
    { key: 'theo', label: 'Theo. edge', align: 'right', value: o => o.theoretical_edge, render: o => <span className="muted">{pct(o.theoretical_edge)}</span>,
      title: 'Edge at pure VWAP rates, no costs' },
    { key: 'liq', label: 'Liquidity', align: 'right', value: o => o.liquidity_score, render: o => fmt(o.liquidity_score, 0) },
    { key: 'conf', label: 'Confidence', align: 'right', value: o => o.confidence,
      render: o => <span className={confTone(o.confidence)}>{fmt(o.confidence, 0)}</span> },
    { key: 'seen', label: 'Seen', align: 'right', value: o => o.epochs_seen, title: 'Hourly snapshots in a row',
      render: o => `${o.epochs_seen}h` },
    { key: 'steps', label: 'Steps', align: 'right', value: o => o.n_steps, render: o => o.n_steps },
    { key: 'tier', label: 'Tier', value: o => ({ high_confidence: 2, executable: 1, theoretical: 0 }[o.tier]),
      render: o => <TierBadge tier={o.tier} /> },
    { key: 'status', label: 'Status', value: o => o.status, render: o => <><StatusBadge status={o.status} />{o.execution_style === 'flip' && <span className="badge style-flip">flip</span>}</> },
    { key: 'var', label: 'Var.', align: 'right', value: o => o.variants, title: 'Routes exploiting the same mispricing', render: o => o.variants > 1 ? `×${o.variants}` : '' },
  ], [cur, logTrade])

  return (
    <div className="stack">
      <MyRoutesCard epoch={epoch} logTrade={logTrade} openOpp={openOpp} />
      <Card title="Arbitrage opportunities" right={<span className="row gap"><span className="muted">{data ? `${data.total} shown · snapshot ${Math.round(data.age_minutes)} min old` : ''}</span>
        {lastRep && <button onClick={() => logTrade({ repeat: repeatOf(lastRep)!, cur })}
          title={`Start a new trade on the route you used last (${repeatOf(lastRep)!.route.map(c => name(cur, c)).join(' → ')}), ${STATIC ? 're-priced if it is in the latest list' : 're-priced on the latest hour even if it\'s no longer listed'}`}>↻ Repeat last route</button>}</span>}>
        <div className="filters">
          <select value={tier} onChange={e => setTier(e.target.value)}>
            <option value="">All tradable tiers</option><option value="high_confidence">High confidence</option>
            <option value="executable">Potentially executable</option><option value="theoretical">Theoretical only</option>
          </select>
          <select value={status} onChange={e => setStatus(e.target.value)}>
            <option value="">Any status</option>{['profitable', 'marginal', 'risky', 'stale', 'not-executable'].map(s => <option key={s}>{s}</option>)}
          </select>
          <select value={start} onChange={e => setStart(e.target.value)}>
            <option value="">Any start</option><option value="divine">Divine</option><option value="exalted">Exalted</option><option value="chaos">Chaos</option>
          </select>
          <input placeholder="min ROI %" value={minRoi} onChange={e => setMinRoi(e.target.value)} size={8} />
          <input placeholder="min confidence" value={minConf} onChange={e => setMinConf(e.target.value)} size={10} />
          <input placeholder="max steps" value={maxSteps} onChange={e => setMaxSteps(e.target.value)} size={7} />
          <input placeholder="max gold (k)" title="Hide routes whose Currency Exchange gold fee is above this many thousand gold" value={maxGold} onChange={e => setMaxGold(e.target.value)} size={10} />
          <label><input type="checkbox" checked={primary} onChange={e => setPrimary(e.target.checked)} /> best route per family</label>
          <label><input type="checkbox" checked={theo} onChange={e => setTheo(e.target.checked)} /> include theoretical</label>
          {anyFilter && <button className="link" onClick={clearFilters}>clear filters</button>}
          {loading && <span className="muted">updating…</span>}
        </div>
        <ErrorBox error={error} />
        {data && <Table<Opportunity> rows={maxGold && Number(maxGold) > 0 ? data.items.filter((o: Opportunity) => (o.gold ?? 0) <= Number(maxGold) * 1000) : data.items} columns={columns} initialSort="" onRowClick={o => openOpp(o.key)}
          rowClass={o => `row-${o.status}`} empty="No opportunities match these filters." />}
      </Card>
    </div>
  )
}

const COMPONENT_HELP: Record<string, string> = {
  freshness: 'Age of the market snapshot', liquidity: 'Hourly traded value of the weakest leg',
  trade_count: 'Units traded on the thinnest leg', stability: 'Leg rates vs their recent history',
  cross_source: 'Agreement with poe.ninja / poe2db (same upstream data, so this is an integrity check)',
  persistence: 'Consecutive hourly snapshots the route has appeared in', legs: 'Fewer legs means less execution risk',
  plausibility: 'Very high ROI is penalised: usually an artifact',
}

function LegTable({ legs, cur }: { legs: Leg[]; cur: CurrencyMap }) {
  return (
    <table className="grid compact">
      <thead><tr><th>#</th><th>Give</th><th>Receive</th><th className="r">Market rate (VWAP)</th><th className="r">Est. spread</th>
        <th className="r">Impact</th><th className="r">Effective rate</th><th className="r">Kept as change</th><th className="r">Pair vol/h</th><th className="r">Time</th><th className="r" title={GOLD_HELP}>Gold</th></tr></thead>
      <tbody>{legs.map((l, i) => (
        <tr key={i}>
          <td>{i + 1}</td>
          <td><span className="qc"><b>{fmt(l.q_spent, 0)}</b><CurName cur={cur} id={l.frm} /></span></td>
          <td><span className="qc"><b>{fmt(l.q_out, 0)}</b><CurName cur={cur} id={l.to} /></span></td>
          <td className="r num"><Ratio cur={cur} frm={l.frm} to={l.to} rate={l.vwap} /></td>
          <td className="r num" title={l.spread_basis.join(', ')}>{pct(l.half_spread, 2)}</td>
          <td className="r num">{pct(l.impact, 2)}</td>
          <td className="r num"><Ratio cur={cur} frm={l.frm} to={l.to} rate={l.r_eff} /></td>
          <td className="r muted">{l.change > 0 ? <span className="qc"><b>{fmt(l.change, 0)}</b><CurName cur={cur} id={l.frm} /></span> : ''}</td>
          <td className="r muted num"><span className="amt">{compact(l.pair_value_ex)}<Icon cur={cur} id="exalted" size={16} /></span></td>
          <td className="r muted num">{minutes(l.minutes)}</td>
          <td className="r muted num">{l.gold == null ? '?' : <Gold v={l.gold} size={16} />}</td>
        </tr>))}
      </tbody>
    </table>
  )
}

export function OpportunityDetail({ oppKey, onClose, logTrade }: { oppKey: string; onClose: () => void; logTrade: (d: TradeDraft) => void }) {
  useEscape(onClose)
  const custom = oppKey.startsWith(ROUTE_PREFIX)
  const { data, error } = useData<Json>(custom ? `/api/route/check?route=${encodeURIComponent(oppKey.slice(ROUTE_PREFIX.length))}`
    : `/api/opportunities/detail?key=${encodeURIComponent(oppKey)}`)
  const o: Opportunity | undefined = data?.opportunity
  const cur: CurrencyMap = data?.currencies ?? {}
  const exPerDiv: number = data?.ex_per_div ?? 1
  const startName = o ? name(cur, o.start) : ''
  return (
    <div className="drawer-back" onClick={onClose}>
      <aside className="drawer" onClick={e => e.stopPropagation()}>
        <header className="drawer-h"><h2>Opportunity details</h2>
          <div className="row gap">{o && <SaveRouteButton route={o.route} />}{o && <button className="primary" onClick={() => logTrade({ opp: o, oppKey: data?.listed === false ? undefined : o.key, cur })}>+ Log a trade on this route</button>}
            <button onClick={onClose}>✕</button></div></header>
        <ErrorBox error={error} />
        {data?.ok === false ? <div className="banner">{data.reason}</div> : !o ? <Loading /> : (
          <div className="stack">
            {custom && !data?.listed && <p className="muted small">Your custom route, priced on the latest hourly data with the scanner's cost model. The scanner doesn't list it right now.</p>}
            <div><RouteView cur={cur} route={o.route} /></div>
            <div className="row gap wrap">
              <TierBadge tier={o.tier} /><StatusBadge status={o.status} />
              <span className={`badge style-${o.execution_style}`}>{o.execution_style === 'flip' ? 'flip: post orders & wait' : 'take existing orders'}</span>
              {o.flags.map(f => <Flag key={f} f={f} />)}
            </div>
            <div className="kpis">
              <Kpi label="Investment" value={<Amt cur={cur} id={o.start} v={o.invested_units} d={0} size={22} />} sub={<span className="amt">≈ {fmt(o.invested_div, 2)}<Icon cur={cur} id="divine" size={15} /> (optimal size)</span>} />
              <Kpi label="Expected return" value={<Amt cur={cur} id={o.start} v={o.expected_return_units} size={22} />} sub="incl. change kept" />
              <Kpi label="Net profit" value={<Amt cur={cur} id="divine" v={o.net_profit_div} d={3} size={22} />} tone={o.net_profit_div > 0 ? 'good' : 'bad'} sub={`${pct(o.net_roi, 2)} ROI`} />
              <Kpi label="Confidence" value={fmt(o.confidence, 0)} tone={confTone(o.confidence)} sub={`liquidity ${fmt(o.liquidity_score, 0)}`} />
              <Kpi label="Time" value={minutes(o.minutes)} sub={`${o.n_steps} trades`} />
              <Kpi label="Gold fee" value={<span title={GOLD_HELP}><Gold v={o.gold} unknown={o.gold_unknown_legs} size={22} /></span>}
                sub={o.gold_per_div_profit ? <span className="amt"><Gold v={o.gold_per_div_profit} size={15} /> per<Icon cur={cur} id="divine" size={15} />profit</span> : 'paid when placing orders'} />
            </div>

            <Card title="Step-by-step execution (at optimal size)"><div className="table-wrap"><LegTable legs={o.legs ?? []} cur={cur} /></div></Card>

            <div className="cols">
              <Card title="Profit calculation">
                <table className="grid compact calc"><tbody>
                  <tr><td>Theoretical edge (pure VWAP, no costs)</td><td className="r">{pct(o.theoretical_edge, 2)}</td></tr>
                  <tr><td>Edge after estimated spreads</td><td className="r">{pct(o.cost_adjusted_edge, 2)}</td></tr>
                  <tr><td>Gross profit at this size</td><td className="r"><Amt cur={cur} id="divine" v={o.gross_profit_div} d={3} size={16} /></td></tr>
                  <tr><td>− spreads, market impact, whole-item rounding</td><td className="r"><Amt cur={cur} id="divine" v={o.gross_profit_div - o.net_profit_div} d={3} size={16} /></td></tr>
                  <tr className="total"><td>Net profit</td><td className="r"><span className="amt"><Amt cur={cur} id="divine" v={o.net_profit_div} d={3} size={16} /><span className="muted">·</span><Amt cur={cur} id="exalted" v={o.net_profit_ex} d={1} size={16} /></span></td></tr>
                  <tr><td>Structural share of edge</td><td className="r">{pct(o.structural_share, 0)}</td></tr>
                  <tr><td>Item-specific edge after spreads</td><td className="r">{pct(o.idiosyncratic_edge, 2)}</td></tr>
                  <tr><td><span className="amt">At target size (<Amt cur={cur} id={o.start} v={o.target_units} d={0} size={16} />)</span></td><td className="r"><span className="amt"><Amt cur={cur} id="divine" v={o.target_net_profit_div} d={3} size={16} /> · {pct(o.target_net_roi, 2)}</span></td></tr>
                  <tr><td>Min / max profitable / capacity</td><td className="r">{fmt(o.min_units, 0)} / {fmt(o.max_profitable_units, 0)} / {fmt(o.capacity_units, 0)} {startName}</td></tr>
                  <tr title={GOLD_HELP}><td>Currency Exchange gold fees{o.gold_cost_ex ? ' (priced, subtracted above)' : ' (not subtracted)'}</td>
                    <td className="r"><span className="amt"><Gold v={o.gold} unknown={o.gold_unknown_legs} size={16} />{o.target_gold != null && o.target_units !== o.invested_units ? <span className="muted amt"> · <Gold v={o.target_gold} size={16} /> at target</span> : null}</span></td></tr>
                </tbody></table>
              </Card>
              <Card title="Confidence breakdown">
                {Object.entries(o.components).map(([k, v]) => (
                  <div key={k} className="comp" title={COMPONENT_HELP[k]}>
                    <span>{k.replace('_', ' ')}</span><Bar value={v * 100} tone={v >= 0.65 ? 'good' : v >= 0.4 ? 'warn' : 'bad'} /><span className="r">{fmt(v * 100, 0)}</span>
                  </div>))}
                <ul className="small muted">{o.flags.map(f => <li key={f}><b>{f}</b>: {FLAG_HELP[f] ?? ''}</li>)}</ul>
              </Card>
            </div>

            {(o.curve?.length ?? 0) > 1 && (
              <Card title="Profit vs. investment size (liquidity-adjusted)">
                <Plot height={260} data={[
                  { x: o.curve!.map(p => p[0] * (o.invested_ex / o.invested_units) / exPerDiv), y: o.curve!.map(p => p[1] / exPerDiv),
                    name: 'Net profit (div)', type: 'scatter', mode: 'lines+markers', line: { color: '#3fb950' } },
                  { x: o.curve!.map(p => p[0] * (o.invested_ex / o.invested_units) / exPerDiv), y: o.curve!.map(p => p[2] * 100),
                    name: 'ROI %', type: 'scatter', mode: 'lines', yaxis: 'y2', line: { color: '#d29922', dash: 'dot' } },
                ]} layout={{ xaxis: { title: { text: 'Investment (div)' }, type: 'log' }, yaxis: { title: { text: 'Net profit (div)' } },
                  yaxis2: { overlaying: 'y', side: 'right', title: { text: 'ROI %' }, showgrid: false } }} />
              </Card>
            )}

            {(data.history?.length ?? 0) > 1 && (
              <Card title="History of this route">
                <Plot height={220} data={[{ x: data.history.map((h: Json) => h.finished_at), y: data.history.map((h: Json) => h.net_roi * 100),
                  type: 'scatter', mode: 'lines+markers', name: 'Net ROI %' }]} />
              </Card>
            )}
            {data.tracking && <p className="muted small">First seen {ago(new Date(data.tracking.first_seen_at * 1000).toISOString())}, present in {data.tracking.epochs_seen} consecutive snapshots.</p>}

            {(data.variants?.length ?? 0) > 0 && (
              <Card title={`Other routes exploiting the same mispricing (${data.variants.length})`}>
                <table className="grid compact"><tbody>{data.variants.map((v: Json) => (
                  <tr key={v.key}><td><RouteView cur={cur} route={v.route} /></td><td className="r">{pct(v.net_roi)}</td><td className="r"><Amt cur={cur} id="divine" v={v.net_profit_div} size={16} /></td></tr>))}
                </tbody></table>
              </Card>
            )}
          </div>
        )}
      </aside>
    </div>
  )
}
