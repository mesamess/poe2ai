/**
 * Custom chains: build a round trip yourself, see it priced on the latest hourly data, save it to "My routes"
 * (this browser), open its details or log a trade on it. Used by Opportunities and Journal, desktop and phone.
 */
import { useEffect, useId, useMemo, useState } from 'react'
import { api, type CurrencyMap, type Json, type Opportunity, type TradeDraft } from '../api'
import { GOLD_HELP, minutes, name, pct } from '../format'
import { useEscape } from '../useData'
import { ROUTE_PREFIX, isSaved, removeRoute, saveRoute, useMyRoutes } from '../myRoutes'
import { Amt, Card, ErrorBox, Gold, Icon, RouteView, StatusBadge, TierBadge, confTone } from './ui'

export type Priced = { route: string[]; key: string; ok: boolean; reason?: string; opp?: Opportunity }

const checkUrl = (route: string[]) => `/api/route/check?route=${encodeURIComponent(route.join('>'))}`

/** Price every saved route on the latest data (again whenever the snapshot changes). */
export function usePricedRoutes(epoch?: number): { items: Priced[]; cur: CurrencyMap; loading: boolean } {
  const routes = useMyRoutes()
  const [state, setState] = useState<{ items: Priced[]; cur: CurrencyMap; loading: boolean }>({ items: [], cur: {}, loading: true })
  const sig = routes.map(r => r.route.join('>')).join('|')
  useEffect(() => {
    let live = true
    setState(s => ({ ...s, loading: true }))
    Promise.all(routes.map(r => api.get(checkUrl(r.route)).catch((e: Error) => ({ ok: false, reason: e.message }))))
      .then(res => {
        if (!live) return
        const cur = res.find(r => r.currencies)?.currencies ?? {}
        setState({ loading: false, cur, items: routes.map((r, i) => ({ route: r.route, key: r.route.join('>'), ok: !!res[i].ok,
          reason: res[i].reason, opp: res[i].opportunity })) })
      })
    return () => { live = false }
  }, [sig, epoch])        // eslint-disable-line react-hooks/exhaustive-deps
  return state
}

/** Currency names + who trades with whom in the latest hour (for the builder's suggestions). */
function useRouteGraph() {
  const [g, setG] = useState<{ cur: CurrencyMap; next: Map<string, Set<string>>; error?: string } | null>(null)
  useEffect(() => {
    Promise.all([api.get('/api/route/graph'), api.get('/api/trades').catch(() => ({}))]).then(([raw, tr]) => {
      const next = new Map<string, Set<string>>()
      for (const e of raw.edges ?? []) { if (!next.has(e[0])) next.set(e[0], new Set()); next.get(e[0])!.add(e[1]) }
      setG({ cur: tr.currencies ?? raw.currencies ?? {}, next, error: raw.ok === false ? raw.reason : undefined })
    }).catch((e: Error) => setG({ cur: {}, next: new Map(), error: e.message }))
  }, [])
  return g
}

function CurrencyField({ cur, ids, value, onChange, placeholder }: {
  cur: CurrencyMap; ids: string[]; value: string; onChange: (id: string) => void; placeholder: string
}) {
  const listId = useId()
  const [text, setText] = useState(value ? name(cur, value) : '')
  useEffect(() => { setText(value ? name(cur, value) : '') }, [value, cur])
  const options = useMemo(() => ids.map(id => [id, name(cur, id)] as const).sort((a, b) => a[1].localeCompare(b[1])), [ids, cur])
  return (
    <span className="cb-field">
      {value && <Icon cur={cur} id={value} size={20} />}
      <input list={listId} value={text} placeholder={placeholder} onChange={e => {
        setText(e.target.value)
        const hit = options.find(([, n]) => n.toLowerCase() === e.target.value.toLowerCase())
        onChange(hit ? hit[0] : '')
      }} />
      <datalist id={listId}>{options.map(([id, n]) => <option key={id} value={n} />)}</datalist>
    </span>
  )
}

const ANCHORS = ['divine', 'exalted', 'chaos']

/** Build a chain: start currency, steps in between, back to the start; priced live as you go. */
export function ChainBuilder({ onClose, logTrade, openDetail, initial }: {
  onClose: () => void; logTrade: (d: TradeDraft) => void; openDetail: (key: string) => void; initial?: string[]
}) {
  useEscape(onClose)
  const g = useRouteGraph()
  const cur = g?.cur ?? {}
  const [start, setStart] = useState(initial?.[0] ?? 'divine')
  const [mid, setMid] = useState<string[]>(initial ? initial.slice(1, -1) : ['', ''])
  const route = [start, ...mid, start]
  const complete = !!start && mid.length > 0 && mid.every(Boolean)
  const [check, setCheck] = useState<Json | null>(null)
  const [saved, setSaved] = useState(false)
  const key = route.join('>')
  useEffect(() => { setSaved(isSaved(route)) }, [key])   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!complete) { setCheck(null); return }
    let live = true
    const t = setTimeout(() => api.get(checkUrl(route)).then(r => live && setCheck(r)).catch((e: Error) => live && setCheck({ ok: false, reason: e.message })), 250)
    return () => { live = false; clearTimeout(t) }
  }, [key, complete])       // eslint-disable-line react-hooks/exhaustive-deps

  const all = useMemo(() => [...(g?.next.keys() ?? [])], [g])
  const optionsAfter = (prev: string) => [...(g?.next.get(prev) ?? [])]
  const noWayBack = complete && g && !g.next.get(mid[mid.length - 1])?.has(start)
  const o: Opportunity | undefined = check?.ok ? check.opportunity : undefined
  const setStep = (i: number, v: string) => setMid(m => m.map((x, j) => (j === i ? v : x)))

  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal chain-builder" onClick={e => e.stopPropagation()}>
        <header className="drawer-h"><h2>Custom chain</h2><button onClick={onClose}>✕</button></header>
        <p className="muted small">Pick the currencies you trade through. The chain ends where it starts and is priced on the latest hourly data
          with the same cost model as the scanner (spread, market impact, whole items, gold). It is an estimate, not a quote.</p>
        <ErrorBox error={g?.error ?? null} />

        <div className="cb-steps">
          <div className="cb-step"><span className="cb-n">Start</span>
            <span className="cb-quick">{ANCHORS.map(a => <button key={a} className={a === start ? 'on' : ''} onClick={() => setStart(a)} title={name(cur, a)}>
              <Icon cur={cur} id={a} size={20} /></button>)}</span>
            <CurrencyField cur={cur} ids={all} value={start} onChange={v => v && setStart(v)} placeholder="any currency" />
          </div>
          {mid.map((m, i) => (
            <div key={i} className="cb-step"><span className="cb-n">{i + 1}</span>
              <CurrencyField cur={cur} ids={optionsAfter(i === 0 ? start : mid[i - 1])} value={m} onChange={v => setStep(i, v)}
                placeholder={`trade ${name(cur, i === 0 ? start : mid[i - 1]) || 'it'} for…`} />
              {mid.length > 1 && <button className="link" title="Remove this step" onClick={() => setMid(x => x.filter((_, j) => j !== i))}>remove</button>}
            </div>))}
          <div className="cb-step"><span className="cb-n">Back</span><span className="cb-field"><Icon cur={cur} id={start} size={20} />{name(cur, start)}</span>
            {mid.length < 5 && <button className="link" onClick={() => setMid(x => [...x, ''])}>+ add a step</button>}</div>
        </div>
        {noWayBack && <div className="banner">Nothing traded from {name(cur, mid[mid.length - 1])} back to {name(cur, start)} in the latest hour: pick another last step.</div>}

        {complete && (
          <div className="cb-result">
            {!check ? <span className="muted">Pricing…</span> : !check.ok ? <span className="muted">{check.reason}</span> : o && <>
              <div className="row gap wrap"><TierBadge tier={o.tier} /><StatusBadge status={o.status} />{check.listed && <span className="badge">in the scanner's list</span>}</div>
              <div className="cb-nums">
                <span><small>Invest</small><Amt cur={cur} id={o.start} v={o.invested_units} d={0} /></span>
                <span><small>Net profit</small><b className={o.net_profit_div > 0 ? 'good' : 'bad'}><Amt cur={cur} id="divine" v={o.net_profit_div} /></b></span>
                <span><small>ROI</small><b>{pct(o.net_roi, 1)}</b></span>
                <span><small>Confidence</small><b className={confTone(o.confidence)}>{Math.round(o.confidence)}</b></span>
                <span><small>Time</small><b>{minutes(o.minutes)}</b></span>
                <span title={GOLD_HELP}><small>Gold</small><Gold v={o.gold} unknown={o.gold_unknown_legs} /></span>
              </div>
              {o.tier === 'theoretical' && <p className="muted small">Not profitable after estimated costs at any size the market can take right now.</p>}
            </>}
          </div>)}

        <div className="row end gap">
          <button disabled={!complete || saved} onClick={() => { saveRoute(route); setSaved(true) }}>{saved ? '✓ In My routes' : '☆ Save to My routes'}</button>
          <button disabled={!o} onClick={() => { openDetail(ROUTE_PREFIX + key); onClose() }}>Details</button>
          <button className="primary" disabled={!complete} onClick={() => { logTrade({ repeat: { route }, cur }); onClose() }}>+ Log a trade</button>
        </div>
      </div>
    </div>
  )
}

/** Desktop: the saved routes, priced, with Details / Log a trade / Remove, and the chain builder. */
export function MyRoutesCard({ epoch, logTrade, openOpp }: { epoch?: number; logTrade: (d: TradeDraft) => void; openOpp: (key: string) => void }) {
  const { items, cur, loading } = usePricedRoutes(epoch)
  const [building, setBuilding] = useState(false)
  return (
    <Card title={`My routes${items.length ? ` (${items.length})` : ''}`} className="my-routes"
      right={<button className="primary" onClick={() => setBuilding(true)}>+ Custom chain</button>}>
      {!items.length ? <p className="muted small">{loading ? 'Loading…' : 'Build your own chain of currencies and see it priced like the scanner\'s routes. Saved routes are re-priced every hour and stay in this browser.'}</p> : (
        <div className="table-wrap"><table className="grid compact">
          <thead><tr><th>Route</th><th>Tier</th><th className="r"><span className="amt">Net<Icon cur={cur} id="divine" size={14} /></span></th><th className="r">ROI</th>
            <th className="r">Conf</th><th className="r">Invest</th><th className="r" title={GOLD_HELP}>Gold</th><th className="r">Time</th><th /></tr></thead>
          <tbody>{items.map(p => {
            const o = p.opp
            return (
              <tr key={p.key} className={o ? 'clickable' : ''} onClick={() => o && openOpp(ROUTE_PREFIX + p.key)}>
                <td><RouteView cur={cur} route={p.route} /></td>
                {o ? <>
                  <td><TierBadge tier={o.tier} /></td>
                  <td className={`r ${o.net_profit_div > 0 ? 'good' : 'bad'}`}><Amt cur={cur} id="divine" v={o.net_profit_div} size={15} /></td>
                  <td className="r">{pct(o.net_roi, 1)}</td>
                  <td className={`r ${confTone(o.confidence)}`}>{Math.round(o.confidence)}</td>
                  <td className="r"><Amt cur={cur} id={o.start} v={o.invested_units} d={0} size={15} /></td>
                  <td className="r muted"><Gold v={o.gold} unknown={o.gold_unknown_legs} size={15} /></td>
                  <td className="r muted">{minutes(o.minutes)}</td>
                </> : <td colSpan={7} className="muted small">{loading ? 'Pricing…' : p.reason}</td>}
                <td className="r nowrap" onClick={e => e.stopPropagation()}>
                  <button className="link" onClick={() => logTrade({ repeat: { route: p.route }, cur })}>log trade</button>{' · '}
                  <button className="link" onClick={() => { if (confirm('Remove this route from My routes?')) removeRoute(p.route) }}>remove</button>
                </td>
              </tr>)
          })}</tbody>
        </table></div>)}
      {building && <ChainBuilder onClose={() => setBuilding(false)} logTrade={logTrade} openDetail={openOpp} />}
    </Card>
  )
}

/** Detail views: save / un-save the route shown (listed or custom). */
export function SaveRouteButton({ route, className }: { route: string[]; className?: string }) {
  const routes = useMyRoutes()
  const saved = routes.some(r => r.route.join('>') === route.join('>'))
  return <button className={className} title={saved ? 'Remove from My routes' : 'Keep this route in My routes: re-priced every hour'}
    onClick={() => (saved ? removeRoute(route) : saveRoute(route))}>{saved ? '★ In My routes' : '☆ Save route'}</button>
}
