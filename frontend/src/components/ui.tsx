import type { ReactNode } from 'react'
import type { CurrencyMap } from '../api'
import { FLAG_HELP, TIER_LABEL } from '../format'

export const Icon = ({ cur, id, size = 18 }: { cur: CurrencyMap; id: string; size?: number }) =>
  cur[id]?.icon ? <img src={cur[id]!.icon!} alt="" width={size} height={size} className="icon" loading="lazy" /> : null

export const CurName = ({ cur, id, short = false }: { cur: CurrencyMap; id: string; short?: boolean }) => (
  <span className="curname" title={cur[id]?.name ?? id}>
    <Icon cur={cur} id={id} />{short ? null : <span>{cur[id]?.name ?? id}</span>}
  </span>
)

export const RouteView = ({ cur, route, compact = false }: { cur: CurrencyMap; route: string[]; compact?: boolean }) => (
  <span className="route">
    {route.map((c, i) => (
      <span key={i} className="route-step">
        {i > 0 && <span className="arrow">→</span>}
        <CurName cur={cur} id={c} short={compact && i !== 0 && i !== route.length - 1 ? false : false} />
      </span>
    ))}
  </span>
)

export const TierBadge = ({ tier }: { tier: string }) => <span className={`badge tier-${tier}`}>{TIER_LABEL[tier] ?? tier}</span>
export const StatusBadge = ({ status }: { status: string }) => <span className={`badge status-${status}`}>{status}</span>
export const Flag = ({ f }: { f: string }) => <span className="flag" title={FLAG_HELP[f] ?? f}>{f}</span>

export const Card = ({ title, children, right, className }: { title?: ReactNode; children: ReactNode; right?: ReactNode; className?: string }) => (
  <section className={`card ${className ?? ''}`}>
    {(title || right) && <header className="card-h"><h3>{title}</h3><div>{right}</div></header>}
    {children}
  </section>
)

export const Kpi = ({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: string }) => (
  <div className={`kpi ${tone ?? ''}`}><div className="kpi-l">{label}</div><div className="kpi-v">{value}</div>{sub && <div className="kpi-s">{sub}</div>}</div>
)

export const Bar = ({ value, max = 100, tone }: { value: number; max?: number; tone?: string }) => (
  <div className="bar"><div className={`bar-fill ${tone ?? ''}`} style={{ width: `${Math.max(0, Math.min(100, (value / max) * 100))}%` }} /></div>
)

export const confTone = (c: number) => (c >= 65 ? 'good' : c >= 45 ? 'warn' : 'bad')

export const ErrorBox = ({ error }: { error: string | null }) => (error ? <div className="error">{error}</div> : null)
export const Loading = () => <div className="muted pad">Loading…</div>
