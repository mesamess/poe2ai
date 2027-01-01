import { useMemo, useState } from 'react'
import { api, type CurrencyMap, type Json } from '../api'
import { compact, fmt, fmtSig, name, pct, signedPct } from '../format'
import { useData, useEscape } from '../useData'
import { STATIC } from '../staticApi'
import { Plot } from '../components/Plot'
import { Table, type Column } from '../components/Table'
import { Amt, Card, CurName, ErrorBox, Icon, Kpi, Loading } from '../components/ui'

type Row = Json

const chg = (v: number | null) => <span className={v == null ? 'muted' : v > 0 ? 'good' : v < 0 ? 'bad' : ''}>{signedPct(v)}</span>

export function Market({ epoch }: { epoch?: number }) {
  const [minVol, setMinVol] = useState('1000')
  const [cat, setCat] = useState('')
  const [search, setSearch] = useState('')
  const [unit, setUnit] = useState<'div' | 'ex'>('div')
  const [selected, setSelected] = useState<string | null>(null)
  const { data, error, reload } = useData<Json>(`/api/market/currencies?min_volume_ex=${Number(minVol) || 0}${cat ? `&category=${cat}` : ''}`, 120000, [epoch])
  const rows: Row[] = useMemo(() => (data?.items ?? []).filter((r: Row) => !search || r.name.toLowerCase().includes(search.toLowerCase())), [data, search])
  const cur: CurrencyMap = useMemo(() => Object.fromEntries((data?.items ?? []).map((r: Row) => [r.id, { name: r.name, icon: r.icon }])), [data])

  const columns: Column<Row>[] = [
    ...(STATIC ? [] : [{ key: 'w', label: '★', value: r => (r.watched ? 1 : 0), render: r => (
      <span className={`star ${r.watched ? 'on' : ''}`} onClick={async e => { e.stopPropagation(); await (r.watched ? api.del(`/api/watchlist/${r.id}`) : api.post('/api/watchlist', { currency_id: r.id })); reload() }}>★</span>) } as Column<Row>]),
    { key: 'name', label: 'Currency', value: r => r.name, render: r => <CurName cur={cur} id={r.id} /> },
    { key: 'cat', label: 'Category', value: r => r.category, render: r => <span className="muted">{r.category}</span> },
    { key: 'val', label: <span className="amt">Value<Icon cur={cur} id={unit === 'div' ? 'divine' : 'exalted'} size={15} /></span>, align: 'right', value: r => r.value_ex,
      render: r => <Amt cur={cur} id={unit === 'div' ? 'divine' : 'exalted'} v={unit === 'div' ? r.value_div : r.value_ex} d={4} size={15} fmtFn={fmtSig} /> },
    { key: 'c1', label: '1h', align: 'right', value: r => r.change_1h, render: r => chg(r.change_1h) },
    { key: 'c24', label: '24h', align: 'right', value: r => r.change_24h, render: r => chg(r.change_24h) },
    { key: 'c7', label: '7d', align: 'right', value: r => r.change_7d ?? r.ninja_change_7d, render: r => chg(r.change_7d ?? r.ninja_change_7d) },
    { key: 'vol', label: <span className="amt">Volume/h<Icon cur={cur} id="exalted" size={15} /></span>, align: 'right', value: r => r.volume_ex,
      render: r => <span className="amt">{compact(r.volume_ex)}<Icon cur={cur} id="exalted" size={15} /></span> },
    { key: 'pairs', label: 'Pairs', align: 'right', value: r => r.n_pairs, render: r => r.n_pairs },
    { key: 'disp', label: 'Pair dispersion', align: 'right', value: r => r.dispersion, title: 'How differently this currency is priced across its pair markets (log std). High = cross-pair inefficiency.',
      render: r => pct(r.dispersion, 1) },
    { key: 'ninja', label: <span className="amt">poe.ninja<Icon cur={cur} id="divine" size={15} /></span>, align: 'right', value: r => r.ninja_div,
      render: r => <span className="muted">{r.ninja_div == null ? '—' : <Amt cur={cur} id="divine" v={r.ninja_div} d={4} size={15} fmtFn={fmtSig} />}</span> },
    { key: 'p2db', label: <span className="amt">poe2db<Icon cur={cur} id="divine" size={15} /></span>, align: 'right', value: r => r.poe2db_div,
      render: r => <span className="muted">{r.poe2db_div == null ? '—' : <Amt cur={cur} id="divine" v={r.poe2db_div} d={4} size={15} fmtFn={fmtSig} />}</span> },
    { key: 'disc', label: 'Src. discrepancy', align: 'right', value: r => r.discrepancy_pct, render: r => r.discrepancy_pct == null ? '—' :
      <span className={r.discrepancy_pct > 45 ? 'bad' : r.discrepancy_pct > 15 ? 'warn' : ''}>{fmt(r.discrepancy_pct, 1)}%</span> },
  ]

  return (
    <div className="stack">
      <Card title="Market overview" right={<span className="muted">values = robust consensus across all Currency Exchange pairs</span>}>
        <div className="filters">
          <input placeholder="search" value={search} onChange={e => setSearch(e.target.value)} />
          <select value={cat} onChange={e => setCat(e.target.value)}><option value="">All categories</option>
            {(data?.categories ?? []).map((c: string) => <option key={c}>{c}</option>)}</select>
          <label className="amt">min volume/h<Icon cur={cur} id="exalted" size={15} /><input value={minVol} onChange={e => setMinVol(e.target.value)} size={8} /></label>
          <select value={unit} onChange={e => setUnit(e.target.value as 'div' | 'ex')}><option value="div">in Divine</option><option value="ex">in Exalted</option></select>
          <span className="muted">{rows.length} currencies</span>
        </div>
        <ErrorBox error={error} />
        {!data ? <Loading /> : <Table<Json> rows={rows} columns={columns} initialSort="vol" onRowClick={r => setSelected(r.id)} maxRows={400} />}
      </Card>
      {selected && <CurrencyDetail cid={selected} onClose={() => setSelected(null)} />}
    </div>
  )
}

export function CurrencyDetail({ cid, onClose }: { cid: string; onClose: () => void }) {
  useEscape(onClose)
  const { data, error } = useData<Json>(`/api/market/currency/${encodeURIComponent(cid)}`)
  const cur: CurrencyMap = data?.currencies ?? {}
  const exPerDiv = data?.ex_per_div ?? 1
  const s = data?.stats
  return (
    <div className="drawer-back" onClick={onClose}>
      <aside className="drawer" onClick={e => e.stopPropagation()}>
        <header className="drawer-h"><h2>{data ? <CurName cur={cur} id={cid} /> : cid}</h2><button onClick={onClose}>✕</button></header>
        <ErrorBox error={error} />
        {!data ? <Loading /> : (
          <div className="stack">
            <div className="kpis">
              <Kpi label="Consensus value" value={<Amt cur={cur} id="divine" v={data.value_div} d={4} size={22} fmtFn={fmtSig} />} sub={<Amt cur={cur} id="exalted" v={data.value_ex} d={5} size={15} fmtFn={fmtSig} />} />
              <Kpi label="Volume / hour" value={<span className="amt">{compact(data.volume_ex)}<Icon cur={cur} id="exalted" size={22} /></span>} />
              <Kpi label="Change (window)" value={signedPct(s?.change_pct)} />
              <Kpi label="Daily volatility" value={pct(s?.volatility_daily)} />
              <Kpi label="Trend (24h / all)" value={`${pct(s?.trend_short)} / ${pct(s?.trend_long)}`} sub="ln-slope per day" />
            </div>
            <Card title={<span className="amt">Price history (<Icon cur={cur} id="exalted" size={16} />)</span>}>
              <Plot height={280} data={[
                { x: data.history.scout_hourly.map((p: Json) => p.t), y: data.history.scout_hourly.map((p: Json) => p.v), name: 'poe2scout hourly', type: 'scatter', mode: 'lines', line: { color: '#58a6ff' } },
                { x: data.history.consensus.map((p: Json) => p.t), y: data.history.consensus.map((p: Json) => p.v), name: 'our consensus (per scan)', type: 'scatter', mode: 'markers', marker: { color: '#d29922', size: 7 } },
                ...movingAverages(data.history.scout_hourly),
              ]} />
            </Card>
            {data.ninja_pairs.length > 0 && (
              <Card title={<span className="amt">poe.ninja daily pair rates (value in<Icon cur={cur} id="divine" size={16} />via each pair)</span>}>
                <Plot height={240} data={data.ninja_pairs.map((p: Json) => {
                  const toDiv = (data.core_values_ex?.[p.vs] ?? 0) / exPerDiv
                  return { x: p.history.map((h: [string, number]) => h[0]), y: p.history.map((h: [string, number]) => h[1] * toDiv),
                    name: `via ${name(cur, p.vs)}`, type: 'scatter', mode: 'lines' }
                })} />
                <p className="muted small">Diverging lines = the same item priced differently in different pair markets (the source of cross-pair arbitrage).</p>
              </Card>
            )}
            <Card title="Pair markets (cheapest → richest vs consensus)">
              <table className="grid compact"><thead><tr><th>Sell 1 {data.name} for</th><th className="r">Rate</th><th className="r">Implied value (ex)</th>
                <th className="r">vs consensus</th><th className="r">Est. spread</th><th className="r">Vol/h (ex)</th></tr></thead>
                <tbody>{[...data.pairs].sort((a: Json, b: Json) => a.residual_pct - b.residual_pct).map((p: Json) => (
                  <tr key={p.counterpart}><td><CurName cur={cur} id={p.counterpart} /></td><td className="r">{fmtSig(p.rate, 5)}</td>
                    <td className="r">{fmtSig(p.implied_value_ex, 5)}</td>
                    <td className={`r ${p.residual_pct > 5 ? 'good' : p.residual_pct < -5 ? 'bad' : ''}`}>{signedPct(p.residual_pct)}</td>
                    <td className="r muted">{pct(p.half_spread, 1)}</td><td className="r muted">{compact(p.value_ex)}</td></tr>))}
                </tbody></table>
              <p className="muted small">Green: this market pays more than consensus (good place to sell). Red: pays less (good place to buy).</p>
            </Card>
          </div>
        )}
      </aside>
    </div>
  )
}

function movingAverages(series: { t: string; v: number }[]) {
  const out = []
  for (const [w, color] of [[6, '#8b949e'], [24, '#a371f7']] as const) {
    if (series.length < w) continue
    const y: (number | null)[] = series.map((_, i) => (i < w - 1 ? null : series.slice(i - w + 1, i + 1).reduce((a, b) => a + b.v, 0) / w))
    out.push({ x: series.map(p => p.t), y, name: `MA ${w}h`, type: 'scatter', mode: 'lines', line: { color, width: 1, dash: 'dot' } })
  }
  return out
}
