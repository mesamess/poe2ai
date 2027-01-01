/** Phone: "My routes" (saved custom chains, priced) and the chain builder, for the Trades and Journal tabs. */
import type { TradeDraft } from '../api'
import { ChainBuilder, usePricedRoutes } from '../components/MyRoutes'
import { ROUTE_PREFIX, removeRoute } from '../myRoutes'
import { OppCard, RouteChain, Section, useSheet } from './parts'

export function MMyRoutes({ epoch, logTrade, openOpp }: { epoch?: number; logTrade: (d: TradeDraft) => void; openOpp: (k: string) => void }) {
  const { items, cur, loading } = usePricedRoutes(epoch)
  const builder = useSheet<true>()
  return (
    <Section title={`My routes${items.length ? ` · ${items.length}` : ''}`}
      right={<button className="m-link" onClick={() => builder.open(true)}>+ Custom chain</button>}>
      {!items.length && <div className="m-card muted">{loading ? 'Loading…' : 'Build your own chain of currencies and see it priced like the scanner\'s routes. Saved routes are re-priced every hour and stay on this device.'}</div>}
      {items.map(p => (
        <div key={p.key} className="m-myroute">
          {p.opp ? <OppCard o={p.opp} cur={cur} onOpen={() => openOpp(ROUTE_PREFIX + p.key)} />
            : <div className="m-card"><RouteChain cur={cur} route={p.route} /><p className="muted">{loading ? 'Pricing…' : p.reason}</p></div>}
          <div className="m-myroute-actions">
            <button onClick={() => logTrade({ repeat: { route: p.route }, cur })}>+ Log a trade</button>
            <button className="bad" onClick={() => { if (confirm('Remove this route from My routes?')) removeRoute(p.route) }}>Remove</button>
          </div>
        </div>))}
      {builder.sheet && <ChainBuilder onClose={builder.close} logTrade={logTrade} openDetail={openOpp} />}
    </Section>
  )
}
