/** Mobile pages: Home, Trades (opportunities), Market, Stats and the two detail sheets. */
import { useMemo, useState } from 'react'
import type { CurrencyMap, Json, Leg, Opportunity, TradeDraft } from '../api'
import { FLAG_HELP, GOLD_HELP, compact, fmt, fmtSig, minutes, name, pct, signedPct } from '../format'
import { useData, usePersisted } from '../useData'
import { Plot } from '../components/Plot'
import { Amt, Bar, ErrorBox, Gold, Icon, Loading, Ratio, confTone } from '../components/ui'
import { MOpenTrades } from './journal'
import { MMyRoutes } from './myroutes'
import { SaveRouteButton } from '../components/MyRoutes'
import { ROUTE_PREFIX } from '../myRoutes'
import { M_PLOT_CONFIG, OppCard, RouteChain, Section, Segmented, Sheet, Stat, Tier, mPlotLayout } from './parts'

// ------------------------------------------------------------------ home
export function MHome({ status, openOpp, openCur, goTo, rev, logTrade }: {
  status: Json; openOpp: (k: string) => void; openCur: (c: string) => void; goTo: (t: 'opps' | 'journal') => void
  rev: number; logTrade: (d: TradeDraft) => void
}) {
  const epoch = status?.snapshot?.epoch
  const top = useData<Json>('/api/opportunities?limit=6', 60000, [epoch])
  const movers = useData<Json>('/api/analytics/movers', 120000, [epoch])
  if (!status) return <Loading />
  const best: Opportunity | null = status.best_opportunity
  const cur: CurrencyMap = top.data?.currencies ?? {}
  const rest = (top.data?.items ?? []).filter((o: Opportunity) => o.key !== best?.key).slice(0, 5)
  return (
    <>
      <MOpenTrades rev={rev} logTrade={logTrade} openJournal={() => goTo('journal')} />
      {best ? (
        <button className="m-card m-hero" onClick={() => openOpp(best.key)}>
          <div className="m-kicker">Best trade right now</div>
          <RouteChain cur={cur} route={best.route} />
          <div className="m-grid2">
            <Stat label="Invest" value={<Amt cur={cur} id={best.start} v={best.invested_units} d={0} size={20} />} sub={<span className="amt">≈ <Amt cur={cur} id="divine" v={best.invested_div} d={1} size={14} /></span>} />
            <Stat label="Est. net profit" value={<Amt cur={cur} id="divine" v={best.net_profit_div} size={20} />} sub={`${pct(best.net_roi)} ROI`} tone="good" />
            <Stat label="Confidence" value={fmt(best.confidence, 0)} tone={confTone(best.confidence)} sub={`seen ${best.epochs_seen}h in a row`} />
            <Stat label="Time" value={minutes(best.minutes)} sub={`${best.n_steps} trades`} />
          </div>
          <div className="m-gold"><span>Gold fee</span><b><Gold v={best.gold} unknown={best.gold_unknown_legs} size={20} /></b></div>
          <div className="m-meta"><Tier tier={best.tier} /><span className={`badge status-${best.status}`}>{best.status}</span>
            <span className={`badge style-${best.execution_style}`}>{best.execution_style === 'flip' ? 'flip: post orders' : 'take orders'}</span>
            <span className="m-more">Steps ›</span></div>
        </button>
      ) : <div className="m-card muted">No tradable opportunity in the latest snapshot.</div>}

      <Section title="More opportunities" right={<button className="m-link" onClick={() => goTo('opps')}>All ›</button>}>
        <ErrorBox error={top.error} />
        {rest.map((o: Opportunity) => <OppCard key={o.key} o={o} cur={cur} onOpen={() => openOpp(o.key)} />)}
      </Section>

      <Section title="Market pulse">
        <div className="m-grid2">
          <Stat label={<span className="amt">1<Icon cur={cur} id="divine" size={14} /></span>} value={<Amt cur={cur} id="exalted" v={status.ex_per_div} d={1} size={20} />} />
          <Stat label="Opportunities" value={status.counts?.opportunity_families ?? '—'} sub={`${status.counts?.high_confidence ?? 0} high-confidence`} />
          {Object.entries(status.quote_bias_pct ?? {}).slice(0, 2).map(([k, v]) => (
            <Stat key={k} label={`Items in ${k}`} value={signedPct(v as number)} sub="vs fair value" tone={Math.abs(v as number) > 5 ? 'warn' : ''} />))}
        </div>
      </Section>

      {(movers.data?.items ?? []).length > 0 && (
        <Section title="Unusual price moves">
          <div className="m-list">{movers.data.items.slice(0, 6).map((m: Json) => (
            <button key={m.currency_id} className="m-row" onClick={() => openCur(m.currency_id)}>
              <span className="m-row-name"><Icon cur={movers.data.currencies} id={m.currency_id} size={22} />{name(movers.data.currencies, m.currency_id)}</span>
              <span className={`m-row-v ${m.last_change_pct >= 0 ? 'good' : 'bad'}`}>{signedPct(m.last_change_pct)}</span>
            </button>))}</div>
        </Section>
      )}

      <details className="m-card m-limits">
        <summary>Read before trading</summary>
        <ul>{(status.limitations ?? []).map((l: string, i: number) => <li key={i}>{l}</li>)}</ul>
      </details>
    </>
  )
}

// ------------------------------------------------------------- opportunities
type SortKey = 'best' | 'net' | 'roi' | 'conf'
const SORTS: Record<SortKey, ((o: Opportunity) => number) | null> = {
  best: null, net: o => o.net_profit_div, roi: o => o.net_roi, conf: o => o.confidence,
}

export function MOpps({ epoch, openOpp, logTrade }: { epoch?: number; openOpp: (k: string) => void; logTrade: (d: TradeDraft) => void }) {
  // persisted like the desktop filters (and sharing their keys where the meaning is the same)
  const [start, setStart] = usePersisted<'' | 'divine' | 'exalted' | 'chaos'>('opp.start', '')
  const [tier, setTier] = usePersisted<'' | 'high_confidence' | 'theo'>('opp.mobile.tier', '')
  const [sort, setSort] = usePersisted<SortKey>('opp.mobile.sort', 'best')
  // same filters, same units as the desktop list: ROI in %, confidence 0–100, steps, gold in thousands
  const [minRoi, setMinRoi] = usePersisted('opp.minRoi', '')
  const [minConf, setMinConf] = usePersisted('opp.minConf', '')
  const [maxSteps, setMaxSteps] = usePersisted('opp.maxSteps', '')
  const [maxGold, setMaxGold] = usePersisted('opp.maxGold', '')
  const [shown, setShown] = useState(25)
  const q = new URLSearchParams({ primary_only: 'true' })
  if (start) q.set('start', start)
  if (tier === 'high_confidence') q.set('tier', 'high_confidence')
  if (tier === 'theo') q.set('include_theoretical', 'true')
  if (minRoi) q.set('min_roi', String(Number(minRoi) / 100))
  if (minConf) q.set('min_confidence', minConf)
  if (maxSteps) q.set('max_steps', maxSteps)
  const { data, error, loading } = useData<Json>(`/api/opportunities?${q}`, 60000, [epoch])
  const anyFilter = !!(start || tier || minRoi || minConf || maxSteps || maxGold)
  const clear = () => { setStart(''); setTier(''); setMinRoi(''); setMinConf(''); setMaxSteps(''); setMaxGold('') }
  const cur: CurrencyMap = data?.currencies ?? {}
  const rows: Opportunity[] = useMemo(() => {
    const all: Opportunity[] = data?.items ?? []
    const items = maxGold && Number(maxGold) > 0 ? all.filter(o => (o.gold ?? 0) <= Number(maxGold) * 1000) : all
    const f = SORTS[sort]
    return f ? [...items].sort((a, b) => f(b) - f(a)) : items
  }, [data, sort, maxGold])
  return (
    <>
      <MMyRoutes epoch={epoch} logTrade={logTrade} openOpp={openOpp} />
      <div className="m-filters">
        <Segmented value={start} onChange={setStart} options={[['', 'Any start'], ['divine', 'Divine'], ['exalted', 'Exalted'], ['chaos', 'Chaos']]} />
        <div className="m-filter-row">
          <select value={tier} onChange={e => setTier(e.target.value as typeof tier)}>
            <option value="">Tradable</option><option value="high_confidence">High confidence</option><option value="theo">Incl. theoretical</option>
          </select>
          <select value={sort} onChange={e => setSort(e.target.value as SortKey)}>
            <option value="best">Best</option><option value="net">Profit</option><option value="roi">ROI</option><option value="conf">Conf.</option>
          </select>
        </div>
        <div className="m-filter-row m-filter-inputs">
          <label><span>Min ROI %</span><input inputMode="decimal" placeholder="any" value={minRoi} onChange={e => setMinRoi(e.target.value)} /></label>
          <label><span>Min confidence</span><input inputMode="numeric" placeholder="any" value={minConf} onChange={e => setMinConf(e.target.value)} /></label>
          <label><span>Max steps</span><input inputMode="numeric" placeholder="any" value={maxSteps} onChange={e => setMaxSteps(e.target.value)} /></label>
          <label title={GOLD_HELP}><span>Max gold (k)</span><input inputMode="numeric" placeholder="any" value={maxGold} onChange={e => setMaxGold(e.target.value)} /></label>
        </div>
      </div>
      <div className="m-count">{data ? `${maxGold ? rows.length : data.total} opportunities · one route per mispricing` : ''}{loading ? ' · updating…' : ''}
        {anyFilter && <button className="m-link m-clear" onClick={clear}>Clear filters</button>}</div>
      <ErrorBox error={error} />
      {!data ? <Loading /> : rows.slice(0, shown).map(o => <OppCard key={o.key} o={o} cur={cur} onOpen={() => openOpp(o.key)} />)}
      {data && rows.length === 0 && <div className="m-card muted">Nothing matches these filters.</div>}
      {rows.length > shown && <button className="m-showmore" onClick={() => setShown(s => s + 25)}>Show more ({rows.length - shown})</button>}
    </>
  )
}

const COMPONENT_LABEL: Record<string, string> = {
  freshness: 'Freshness', liquidity: 'Liquidity', trade_count: 'Trade count', stability: 'Stability',
  cross_source: 'Cross-source', persistence: 'Persistence', legs: 'Few steps', plausibility: 'Plausibility',
}

function StepCard({ l, i, cur }: { l: Leg; i: number; cur: CurrencyMap }) {
  return (
    <div className="m-step">
      <div className="m-step-n">{i + 1}</div>
      <div className="m-step-body">
        <div className="m-step-line"><span className="muted">Give</span><b>{fmt(l.q_spent, 0)}</b><span className="m-step-cur"><Icon cur={cur} id={l.frm} size={20} />{name(cur, l.frm)}</span></div>
        <div className="m-step-line"><span className="muted">Get</span><b>{fmt(l.q_out, 0)}</b><span className="m-step-cur"><Icon cur={cur} id={l.to} size={20} />{name(cur, l.to)}</span></div>
        <div className="m-step-meta">rate <Ratio cur={cur} frm={l.frm} to={l.to} rate={l.r_eff} size={13} /> (market <Ratio cur={cur} frm={l.frm} to={l.to} rate={l.vwap} size={13} />) · spread {pct(l.half_spread, 1)} · impact {pct(l.impact, 1)} · ~{minutes(l.minutes)}
          {l.change > 0 && <> · keep {fmt(l.change, 0)} {name(cur, l.frm)}</>}
          {' · '}{l.gold == null ? 'gold fee unknown' : <Gold v={l.gold} size={14} />}</div>
      </div>
    </div>
  )
}

export function MOppSheet({ oppKey, onClose, logTrade }: { oppKey: string; onClose: () => void; logTrade: (d: TradeDraft) => void }) {
  const custom = oppKey.startsWith(ROUTE_PREFIX)
  const { data, error } = useData<Json>(custom ? `/api/route/check?route=${encodeURIComponent(oppKey.slice(ROUTE_PREFIX.length))}`
    : `/api/opportunities/detail?key=${encodeURIComponent(oppKey)}`)
  const o: Opportunity | undefined = data?.opportunity
  const cur: CurrencyMap = data?.currencies ?? {}
  const exPerDiv: number = data?.ex_per_div ?? 1
  return (
    <Sheet title="Trade details" onClose={onClose}>
      <ErrorBox error={error} />
      {data?.ok === false ? <div className="m-card muted">{data.reason}</div> : !o ? <Loading /> : (
        <>
          {custom && !data?.listed && <p className="m-note">Your custom route, priced on the latest hourly data with the scanner's cost model.</p>}
          <div className="m-card">
            <RouteChain cur={cur} route={o.route} />
            <div className="m-meta"><Tier tier={o.tier} /><span className={`badge status-${o.status}`}>{o.status}</span>
              <span className={`badge style-${o.execution_style}`}>{o.execution_style === 'flip' ? 'flip: post orders & wait' : 'take existing orders'}</span></div>
            <div className="m-grid2">
              <Stat label="Invest" value={<Amt cur={cur} id={o.start} v={o.invested_units} d={0} size={20} />} sub={<span className="amt">≈ {fmt(o.invested_div, 2)}<Icon cur={cur} id="divine" size={14} /></span>} />
              <Stat label="Get back" value={<Amt cur={cur} id={o.start} v={o.expected_return_units} d={1} size={20} />} sub="incl. change kept" />
              <Stat label="Net profit" value={<Amt cur={cur} id="divine" v={o.net_profit_div} size={20} />} sub={`${pct(o.net_roi, 1)} ROI`} tone={o.net_profit_div > 0 ? 'good' : 'bad'} />
              <Stat label="Confidence" value={fmt(o.confidence, 0)} tone={confTone(o.confidence)} sub={`${minutes(o.minutes)} · ${o.n_steps} trades`} />
            </div>
            <div className="m-gold" title={GOLD_HELP}><span>Gold fee</span><b><Gold v={o.gold} unknown={o.gold_unknown_legs} size={20} /></b>
              {o.gold_per_div_profit ? <small className="amt"><Gold v={o.gold_per_div_profit} size={14} /> per<Icon cur={cur} id="divine" size={14} />profit</small> : null}</div>
            <button className="m-btn primary full" onClick={() => logTrade({ opp: o, oppKey: data?.listed === false ? undefined : o.key, cur })}>+ Log a trade on this route</button>
            <SaveRouteButton route={o.route} className="m-btn full" />
          </div>

          <Section title="Steps (at the best size)">
            {(o.legs ?? []).map((l, i) => <StepCard key={i} l={l} i={i} cur={cur} />)}
          </Section>

          {o.flags.length > 0 && (
            <Section title="Warnings">
              <div className="m-card"><ul className="m-flags">{o.flags.map(f => <li key={f}><b>{f}</b> {FLAG_HELP[f] ?? ''}</li>)}</ul></div>
            </Section>
          )}

          <Section title="Profit calculation">
            <div className="m-card m-kv">
              <div><span>Edge at market rates</span><b>{pct(o.theoretical_edge, 1)}</b></div>
              <div><span>After estimated spreads</span><b>{pct(o.cost_adjusted_edge, 1)}</b></div>
              <div><span>Gross profit</span><b><Amt cur={cur} id="divine" v={o.gross_profit_div} d={2} size={16} /></b></div>
              <div><span>Costs (spread, impact, rounding)</span><b className="amt">−<Amt cur={cur} id="divine" v={o.gross_profit_div - o.net_profit_div} d={2} size={16} /></b></div>
              <div className="total"><span>Net profit</span><b><Amt cur={cur} id="divine" v={o.net_profit_div} d={2} size={16} /></b></div>
              <div><span className="amt">At <Amt cur={cur} id={o.start} v={o.target_units} d={0} size={16} /></span><b className="amt"><Amt cur={cur} id="divine" v={o.target_net_profit_div} d={2} size={16} /> · {pct(o.target_net_roi, 1)}</b></div>
              <div><span>Profitable up to</span><b><Amt cur={cur} id={o.start} v={o.max_profitable_units} d={0} size={16} /></b></div>
              <div><span>Gold fees{o.gold_cost_ex ? ' (subtracted)' : ' (not subtracted)'}</span><b><Gold v={o.gold} unknown={o.gold_unknown_legs} size={16} /></b></div>
            </div>
            <p className="m-note">{GOLD_HELP}</p>
          </Section>

          {(o.curve?.length ?? 0) > 1 && (
            <Section title="Profit vs. investment">
              <div className="m-card m-plot">
                <Plot height={200} config={M_PLOT_CONFIG} layout={mPlotLayout({ xaxis: { type: 'log', fixedrange: true, title: { text: 'invest (div)' } }, hovermode: 'x' })}
                  data={[{ x: o.curve!.map(p => p[0] * (o.invested_ex / o.invested_units) / exPerDiv), y: o.curve!.map(p => p[1] / exPerDiv),
                    type: 'scatter', mode: 'lines+markers', line: { color: '#3fb950' }, name: 'net div' }]} />
              </div>
            </Section>
          )}

          <Section title="Why this confidence">
            <div className="m-card">{Object.entries(o.components).map(([k, v]) => (
              <div key={k} className="m-comp"><span>{COMPONENT_LABEL[k] ?? k}</span><Bar value={v * 100} tone={v >= 0.65 ? 'good' : v >= 0.4 ? 'warn' : 'bad'} /><b>{fmt(v * 100, 0)}</b></div>))}
            </div>
          </Section>
          {(data.variants?.length ?? 0) > 0 && <p className="m-note">{data.variants.length} other route(s) exploit the same mispricing.</p>}
          <p className="m-note">Estimates from hourly averages of completed trades, not live order books. Fills are never guaranteed.</p>
        </>
      )}
    </Sheet>
  )
}

// ------------------------------------------------------------------ market
type MSort = 'vol' | 'val' | 'chg'
export function MMarket({ epoch, openCur }: { epoch?: number; openCur: (c: string) => void }) {
  const { data, error } = useData<Json>('/api/market/currencies?min_volume_ex=500', 120000, [epoch])
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<MSort>('vol')
  const [shown, setShown] = useState(50)
  const rows: Json[] = useMemo(() => {
    const s = search.trim().toLowerCase()
    const items: Json[] = (data?.items ?? []).filter((r: Json) => !s || r.name.toLowerCase().includes(s))
    const key = { vol: (r: Json) => r.volume_ex, val: (r: Json) => r.value_ex, chg: (r: Json) => Math.abs(r.change_24h ?? 0) }[sort]
    return [...items].sort((a, b) => key(b) - key(a))
  }, [data, search, sort])
  const cur: CurrencyMap = useMemo(() => Object.fromEntries((data?.items ?? []).map((r: Json) => [r.id, { name: r.name, icon: r.icon }])), [data])
  return (
    <>
      <div className="m-filters">
        <input className="m-search" type="search" placeholder="Search currency…" value={search} onChange={e => { setSearch(e.target.value); setShown(50) }} />
        <Segmented value={sort} onChange={setSort} options={[['vol', 'Traded'], ['val', 'Value'], ['chg', '24h move']]} />
      </div>
      <ErrorBox error={error} />
      {!data ? <Loading /> : (
        <div className="m-list">{rows.slice(0, shown).map(r => (
          <button key={r.id} className="m-row" onClick={() => openCur(r.id)}>
            <span className="m-row-name"><Icon cur={cur} id={r.id} size={24} /><span>{r.name}<small className="amt">{compact(r.volume_ex)}<Icon cur={cur} id="exalted" size={13} />/h</small></span></span>
            <span className="m-row-right"><b><Amt cur={cur} id="divine" v={r.value_div} d={3} size={16} fmtFn={fmtSig} /></b>
              <small className={r.change_24h == null ? 'muted' : r.change_24h >= 0 ? 'good' : 'bad'}>{r.change_24h == null ? '—' : `${signedPct(r.change_24h)} 24h`}</small></span>
          </button>))}
        </div>
      )}
      {rows.length > shown && <button className="m-showmore" onClick={() => setShown(s => s + 50)}>Show more ({rows.length - shown})</button>}
    </>
  )
}

export function MCurrencySheet({ cid, onClose }: { cid: string; onClose: () => void }) {
  const { data, error } = useData<Json>(`/api/market/currency/${encodeURIComponent(cid)}`)
  const cur: CurrencyMap = data?.currencies ?? {}
  const s = data?.stats
  return (
    <Sheet title={data ? <span className="m-row-name"><Icon cur={cur} id={cid} size={22} />{data.name}</span> : 'Currency'} onClose={onClose}>
      <ErrorBox error={error} />
      {!data ? (!error && <Loading />) : (
        <>
          <div className="m-card m-grid2">
            <Stat label="Value" value={<Amt cur={cur} id="divine" v={data.value_div} d={4} size={20} fmtFn={fmtSig} />} sub={<Amt cur={cur} id="exalted" v={data.value_ex} d={5} size={14} fmtFn={fmtSig} />} />
            <Stat label="Traded / hour" value={<span className="amt">{compact(data.volume_ex)}<Icon cur={cur} id="exalted" size={20} /></span>} />
            <Stat label="Change (chart)" value={signedPct(s?.change_pct)} tone={(s?.change_pct ?? 0) >= 0 ? 'good' : 'bad'} />
            <Stat label="Daily volatility" value={pct(s?.volatility_daily)} />
          </div>
          {data.history.scout_hourly.length + data.history.consensus.length > 1 && (
            <Section title={<span className="amt">Price (<Icon cur={cur} id="exalted" size={15} />)</span>}>
              <div className="m-card m-plot">
                <Plot height={220} config={M_PLOT_CONFIG} layout={mPlotLayout({ hovermode: 'x' })} data={[
                  { x: data.history.scout_hourly.map((p: Json) => p.t), y: data.history.scout_hourly.map((p: Json) => p.v), type: 'scatter', mode: 'lines', line: { color: '#58a6ff' }, name: 'hourly' },
                  { x: data.history.consensus.map((p: Json) => p.t), y: data.history.consensus.map((p: Json) => p.v), type: 'scatter', mode: 'markers', marker: { color: '#d29922', size: 6 }, name: 'consensus' },
                ]} />
              </div>
            </Section>
          )}
          <Section title={`Sell 1 ${data.name} for…`}>
            <div className="m-list">{[...data.pairs].sort((a: Json, b: Json) => b.residual_pct - a.residual_pct).map((p: Json) => (
              <div key={p.counterpart} className="m-row">
                <span className="m-row-name"><Icon cur={cur} id={p.counterpart} size={22} /><span>{name(cur, p.counterpart)}<small className="amt">{compact(p.value_ex)}<Icon cur={cur} id="exalted" size={13} />/h</small></span></span>
                <span className="m-row-right"><b>{fmtSig(p.rate, 5)}</b>
                  <small className={p.residual_pct > 5 ? 'good' : p.residual_pct < -5 ? 'bad' : 'muted'}>{signedPct(p.residual_pct)} vs fair</small></span>
              </div>))}
            </div>
            <p className="m-note">Green pays more than fair value (sell here), red pays less (buy here).</p>
          </Section>
        </>
      )}
    </Sheet>
  )
}

// ------------------------------------------------------------------- stats
export function MStats({ epoch, openCur }: { epoch?: number; openCur: (c: string) => void }) {
  const rk = useData<Json>('/api/analytics/rankings?min_volume_ex=5000', 300000, [epoch])
  const life = useData<Json>('/api/analytics/lifetimes', 300000, [epoch])
  const [view, setView] = useState<'unusual' | 'volatility' | 'liquidity' | 'trend'>('unusual')
  const cur: CurrencyMap = rk.data?.currencies ?? {}
  const rows: Json[] = !rk.data ? [] : view === 'trend'
    ? [...rk.data.trending_up.slice(0, 8), ...rk.data.trending_down.slice(0, 8)] : rk.data[view].slice(0, 20)
  const value = (r: Json) => view === 'liquidity' ? <span className="amt">{compact(r.volume_ex)}<Icon cur={cur} id="exalted" size={15} />/h</span>
    : view === 'volatility' ? `${pct(r.volatility_daily)} /day`
      : view === 'trend' ? `${signedPct((r.trend_long ?? 0) * 100)} /day` : signedPct(r.change_pct)
  const tone = (r: Json) => view === 'liquidity' || view === 'volatility' ? '' : ((view === 'trend' ? r.trend_long : r.change_pct) ?? 0) >= 0 ? 'good' : 'bad'
  return (
    <>
      <div className="m-filters">
        <Segmented value={view} onChange={setView} options={[['unusual', 'Unusual'], ['volatility', 'Volatile'], ['liquidity', 'Liquid'], ['trend', 'Trending']]} />
      </div>
      <ErrorBox error={rk.error} />
      {!rk.data ? <Loading /> : (
        <div className="m-list">{rows.map((r, i) => (
          <button key={`${r.currency_id}-${i}`} className="m-row" onClick={() => openCur(r.currency_id)}>
            <span className="m-row-name"><Icon cur={cur} id={r.currency_id} size={22} />{name(cur, r.currency_id)}</span>
            <span className={`m-row-v ${tone(r)}`}>{value(r)}</span>
          </button>))}
        </div>
      )}
      {life.data && life.data.groups.length > 0 && (
        <Section title="How long opportunities last">
          <div className="m-card m-kv">{life.data.groups.slice(0, 8).map((g: Json, i: number) => (
            <div key={i}><span>{g.tier} · {g.n_steps} steps · {g.count} routes</span>
              <b>{g.median_epochs_closed == null ? `${g.active} active` : `${g.median_epochs_closed} h median`}</b></div>))}
          </div>
          <p className="m-note">Counted in hourly snapshots. Routes that last several hours are the ones you can actually trade.</p>
        </Section>
      )}
    </>
  )
}
