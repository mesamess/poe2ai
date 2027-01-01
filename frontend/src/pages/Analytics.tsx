import { useState } from 'react'
import type { CurrencyMap, Json } from '../api'
import { compact, fmt, fmtSig, name, pct, signedPct } from '../format'
import { useData } from '../useData'
import { Plot } from '../components/Plot'
import { Table, type Column } from '../components/Table'
import { Amt, Card, CurName, ErrorBox, Icon, Loading } from '../components/ui'
import { CurrencyDetail } from './Market'

export function Analytics({ epoch }: { epoch?: number }) {
  const rk = useData<Json>('/api/analytics/rankings?min_volume_ex=5000', 300000, [epoch])
  const corr = useData<Json>('/api/analytics/correlation?top=18', 300000, [epoch])
  const life = useData<Json>('/api/analytics/lifetimes', 300000, [epoch])
  const cross = useData<Json>('/api/market/cross-source?min_discrepancy=15&limit=60', 300000, [epoch])
  const anom = useData<Json>('/api/market/anomalies?limit=60', 300000, [epoch])
  const [sel, setSel] = useState<string | null>(null)
  const cur: CurrencyMap = rk.data?.currencies ?? {}

  const statCols: Column<Json>[] = [
    { key: 'c', label: 'Currency', value: r => name(cur, r.currency_id), render: r => <CurName cur={cur} id={r.currency_id} /> },
    { key: 'v', label: 'Daily vol.', align: 'right', value: r => r.volatility_daily, render: r => pct(r.volatility_daily) },
    { key: 'ch', label: 'Change', align: 'right', value: r => r.change_pct, render: r => signedPct(r.change_pct) },
    { key: 'ts', label: 'Trend 24h', align: 'right', value: r => r.trend_short, render: r => pct(r.trend_short) },
    { key: 'tl', label: 'Trend 7d', align: 'right', value: r => r.trend_long, render: r => pct(r.trend_long) },
    { key: 'z', label: 'Last move z', align: 'right', value: r => r.last_return_z, render: r => <span className={Math.abs(r.last_return_z ?? 0) > 3 ? 'warn' : ''}>{fmt(r.last_return_z, 1)}</span> },
    { key: 'vol', label: <span className="amt">Volume/h<Icon cur={cur} id="exalted" size={15} /></span>, align: 'right', value: r => r.volume_ex, render: r => <span className="amt">{compact(r.volume_ex)}<Icon cur={cur} id="exalted" size={15} /></span> },
  ]

  return (
    <div className="stack">
      <ErrorBox error={rk.error} />
      {!rk.data ? <Loading /> : (
        <div className="cols">
          <Card title="Ranking by volatility" right={<span className="muted">{rk.data.n_series} series with history</span>}>
            <Table<Json> rows={rk.data.volatility} columns={statCols} initialSort="v" onRowClick={r => setSel(r.currency_id)} maxRows={20} />
          </Card>
          <Card title="Ranking by liquidity (hourly traded value)">
            <Table<Json> rows={rk.data.liquidity} onRowClick={r => setSel(r.currency_id)} maxRows={20} initialSort="vol" columns={[
              { key: 'c', label: 'Currency', value: r => name(cur, r.currency_id), render: r => <CurName cur={cur} id={r.currency_id} /> },
              { key: 'vol', label: <span className="amt">Volume/h<Icon cur={cur} id="exalted" size={15} /></span>, align: 'right', value: r => r.volume_ex, render: r => <span className="amt">{compact(r.volume_ex)}<Icon cur={cur} id="exalted" size={15} /></span> },
              { key: 'p', label: 'Pairs', align: 'right', value: r => r.n_pairs, render: r => r.n_pairs },
              { key: 'val', label: <span className="amt">Value<Icon cur={cur} id="exalted" size={15} /></span>, align: 'right', value: r => r.value_ex, render: r => <Amt cur={cur} id="exalted" v={r.value_ex} d={4} size={15} fmtFn={fmtSig} /> },
            ]} />
          </Card>
          <Card title="Unusual movements (latest hourly move vs its own history)">
            <Table<Json> rows={rk.data.unusual} columns={statCols} initialSort="" onRowClick={r => setSel(r.currency_id)} maxRows={15} />
          </Card>
          <Card title="Strongest trends (7d ln-slope per day)">
            <Table<Json> rows={[...rk.data.trending_up.slice(0, 8), ...rk.data.trending_down.slice(0, 8)]} columns={statCols} initialSort="tl" onRowClick={r => setSel(r.currency_id)} />
          </Card>
        </div>
      )}

      {corr.data && corr.data.ids.length > 1 && (
        <Card title="Correlation of hourly log returns (most liquid currencies)" right={<span className="muted">priced in Exalted: moves of Exalted itself push all correlations up</span>}>
          <Plot height={520} data={[{ z: corr.data.matrix, x: corr.data.ids.map((i: string) => name(corr.data.currencies, i)),
            y: corr.data.ids.map((i: string) => name(corr.data.currencies, i)), type: 'heatmap', zmin: -1, zmax: 1,
            colorscale: [[0, '#f85149'], [0.5, '#161b22'], [1, '#3fb950']], hoverongaps: false }]}
            layout={{ margin: { l: 160, b: 130, t: 10, r: 10 }, xaxis: { tickangle: -40 }, hovermode: 'closest' }} />
        </Card>
      )}

      <div className="cols">
        <Card title="How long do opportunities last?" right={<span className="muted">{life.data?.total ?? 0} route lifetimes tracked</span>}>
          <p className="muted small">Counted in hourly Currency Exchange snapshots. Routes that persist for several snapshots are the ones you can actually execute. This fills in as the scanner runs.</p>
          {life.data && <Table<Json> rows={life.data.groups} initialSort="count" columns={[
            { key: 't', label: 'Best tier', value: r => r.tier, render: r => r.tier },
            { key: 's', label: 'Steps', align: 'right', value: r => r.n_steps, render: r => r.n_steps },
            { key: 'n', label: 'Routes', align: 'right', value: r => r.count, render: r => r.count },
            { key: 'a', label: 'Active', align: 'right', value: r => r.active, render: r => r.active },
            { key: 'm', label: 'Median life (closed)', align: 'right', value: r => r.median_epochs_closed, render: r => r.median_epochs_closed == null ? '—' : `${r.median_epochs_closed} h` },
            { key: 'p', label: '≥3h share', align: 'right', value: r => r.share_persisting_3h, render: r => pct(r.share_persisting_3h, 0) },
            { key: 'r', label: 'Median best ROI', align: 'right', value: r => r.median_best_roi, render: r => pct(r.median_best_roi) },
          ]} />}
        </Card>
        <Card title="Cross-source discrepancies (> 15%)">
          <p className="muted small">All sources read the same in-game exchange, so large gaps usually mean a thin item, stale data or a methodology difference. They are not a second market.</p>
          {cross.data && <Table<Json> rows={cross.data.items} maxRows={25} initialSort="d" columns={[
            { key: 'c', label: 'Currency', value: r => name(cross.data.currencies, r.currency_id), render: r => <CurName cur={cross.data.currencies} id={r.currency_id} /> },
            ...['consensus', 'poe.ninja', 'poe2db'].map(src => ({ key: src, label: <span className="amt">{src}<Icon cur={cross.data.currencies} id="divine" size={15} /></span>, align: 'right' as const, value: (r: Json) => r.values_div[src],
              render: (r: Json) => r.values_div[src] == null ? '—' : <Amt cur={cross.data.currencies} id="divine" v={r.values_div[src]} d={4} size={15} fmtFn={fmtSig} /> })),
            { key: 'd', label: 'Gap', align: 'right', value: r => r.max_discrepancy_pct, render: r => <span className={r.max_discrepancy_pct > 45 ? 'bad' : 'warn'}>{fmt(r.max_discrepancy_pct, 0)}%</span> },
          ]} />}
        </Card>
      </div>

      <Card title={`Anomalous pair markets (excluded from trading graph, > ${fmt(anom.data?.threshold_pct, 0)}% off consensus)`}>
        <p className="muted small">Possible manipulation, fat-finger trades or very thin books. Verify in game before acting.</p>
        {anom.data && <Table<Json> rows={anom.data.items} maxRows={40} initialSort="v" columns={[
          { key: 'a', label: 'Pair', value: r => r.a, render: r => <span><CurName cur={anom.data.currencies} id={r.a} /> ↔ <CurName cur={anom.data.currencies} id={r.b} /></span> },
          { key: 'r', label: 'Rate', align: 'right', value: r => r.rate, render: r => `1 : ${fmtSig(r.rate, 4)}` },
          { key: 'd', label: 'Deviation', align: 'right', value: r => r.deviation_pct, render: r => signedPct(r.deviation_pct, 0) },
          { key: 'u', label: 'Units traded', align: 'right', value: r => Math.min(r.vol_a, r.vol_b), render: r => `${compact(r.vol_a)} / ${compact(r.vol_b)}` },
          { key: 'v', label: <span className="amt">Value/h<Icon cur={cur} id="exalted" size={15} /></span>, align: 'right', value: r => r.value_ex, render: r => <span className="amt">{compact(r.value_ex)}<Icon cur={cur} id="exalted" size={15} /></span> },
        ]} />}
      </Card>
      {sel && <CurrencyDetail cid={sel} onClose={() => setSel(null)} />}
    </div>
  )
}
