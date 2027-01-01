/** Small building blocks shared by the mobile pages. */
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import type { CurrencyMap, Opportunity } from '../api'
import { fmt, minutes, name, pct } from '../format'
import { TIER_LABEL } from '../format'
import { Amt, Gold, Icon, confTone } from '../components/ui'

export const Stat = ({ label, value, sub, tone }: { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: string }) => (
  <div className={`m-stat ${tone ?? ''}`}>
    <div className="m-stat-l">{label}</div>
    <div className="m-stat-v">{value}</div>
    {sub != null && <div className="m-stat-s">{sub}</div>}
  </div>
)

export const Section = ({ title, right, children }: { title: ReactNode; right?: ReactNode; children: ReactNode }) => (
  <section className="m-section">
    <header><h2>{title}</h2>{right}</header>
    {children}
  </section>
)

/** Route as a wrapping chain of icons + names (middle names may wrap onto new lines). */
export const RouteChain = ({ cur, route }: { cur: CurrencyMap; route: string[] }) => (
  <div className="m-route">
    {route.map((c, i) => (
      <span key={i} className="m-route-step">
        {i > 0 && <span className="m-arrow">›</span>}
        <Icon cur={cur} id={c} size={20} /><span>{name(cur, c)}</span>
      </span>
    ))}
  </div>
)

export const Tier = ({ tier }: { tier: string }) => <span className={`badge tier-${tier}`}>{TIER_LABEL[tier] ?? tier}</span>

export function OppCard({ o, cur, onOpen }: { o: Opportunity; cur: CurrencyMap; onOpen: () => void }) {
  return (
    <button className={`m-card m-opp m-status-${o.status}`} onClick={onOpen}>
      <RouteChain cur={cur} route={o.route} />
      <div className="m-stats3">
        <Stat label="Net profit" value={<Amt cur={cur} id="divine" v={o.net_profit_div} size={18} />} tone={o.net_profit_div > 0 ? 'good' : 'bad'} />
        <Stat label="ROI" value={pct(o.net_roi)} />
        <Stat label="Confidence" value={fmt(o.confidence, 0)} tone={confTone(o.confidence)} />
      </div>
      <div className="m-meta">
        <span className="amt"><Amt cur={cur} id={o.start} v={o.invested_units} d={0} size={14} /> in</span><span>·</span>
        <span>{minutes(o.minutes)}</span><span>·</span><Gold v={o.gold} unknown={o.gold_unknown_legs} size={14} />
        <Tier tier={o.tier} />
        {o.status !== 'profitable' && <span className={`badge status-${o.status}`}>{o.status}</span>}
        {o.execution_style === 'flip' && <span className="badge style-flip">flip</span>}
      </div>
    </button>
  )
}

/**
 * Full-screen sheet state that plays well with the phone's back button/gesture:
 * opening pushes a history entry, "back" closes the sheet instead of leaving the page.
 */
let sheetSeq = 0
const openSheets = (): number[] => history.state?.sheets ?? []
export function useSheet<T>() {
  const [sheet, setSheet] = useState<T | null>(null)
  const [key] = useState(() => ++sheetSeq)          // each sheet has its own history entry, so Back closes only the top one
  useEffect(() => {
    const onPop = () => { if (!openSheets().includes(key)) setSheet(null) }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [key])
  const open = useCallback((v: T) => {
    if (!openSheets().includes(key)) history.pushState({ sheets: [...openSheets(), key] }, '')
    setSheet(v)
  }, [key])
  const close = useCallback(() => {
    const st = openSheets()
    if (st[st.length - 1] === key) history.back(); else setSheet(null)
  }, [key])
  return { sheet, open, close }
}

export function Sheet({ title, onClose, children }: { title: ReactNode; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const y = window.scrollY
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = ''; window.scrollTo(0, y) }
  }, [])
  return (
    <div className="m-sheet" role="dialog">
      <header className="m-sheet-h">
        <button className="m-back" onClick={onClose} aria-label="Back">‹ Back</button>
        <div className="m-sheet-title">{title}</div>
      </header>
      <div className="m-sheet-body">{children}</div>
    </div>
  )
}

export const Segmented = <T extends string>({ value, options, onChange }: {
  value: T; options: [T, string][]; onChange: (v: T) => void
}) => (
  <div className="m-seg">
    {options.map(([v, label]) => (
      <button key={v} className={v === value ? 'on' : ''} onClick={() => onChange(v)}>{label}</button>
    ))}
  </div>
)

/** Mobile charts: no toolbar, no zoom/drag (so the page scrolls), tap shows values. */
export const M_PLOT_CONFIG = { displayModeBar: false }
export const mPlotLayout = (extra: Record<string, unknown> = {}) => ({
  dragmode: false, margin: { l: 44, r: 8, t: 8, b: 30 }, showlegend: false,
  xaxis: { fixedrange: true }, yaxis: { fixedrange: true }, ...extra,
})
