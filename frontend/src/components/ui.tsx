import type { ReactNode } from 'react'
import type { CurrencyMap } from '../api'
import { FLAG_HELP, TIER_LABEL, fmt, fmtRatio, goldText } from '../format'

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

/**
 * An exchange rate written like the in-game Currency Exchange "Market Ratio": "1.60 : 1", with the cheaper item's
 * count on the left so the right side is always 1. `rate` = units of `to` received per 1 `from` given.
 */
export function Ratio({ cur, frm, to, rate, size = 16 }: { cur: CurrencyMap; frm: string; to: string; rate: number | null | undefined; size?: number }) {
  if (rate == null || !Number.isFinite(rate) || rate <= 0) return <span className="muted">—</span>
  const [n, a, b] = rate >= 1 ? [rate, to, frm] : [1 / rate, frm, to]
  const nm = (id: string) => cur[id]?.name ?? id
  return (
    <span className="ratio" title={`${fmtRatio(n)} ${nm(a)} = 1 ${nm(b)}  (1 ${nm(frm)} = ${rate.toPrecision(5)} ${nm(to)})`}>
      {fmtRatio(n)}<Icon cur={cur} id={a} size={size} /> : 1<Icon cur={cur} id={b} size={size} />
    </span>
  )
}

/** The in-game gold coins (PoE2 art, via poe2db), bundled with the site. */
export const GoldIcon = ({ size = 18 }: { size?: number }) =>
  <img src={`${import.meta.env.BASE_URL}gold.webp`} alt="gold" title="gold" width={size} height={size} className="icon" />

/** An amount with its currency icon after it, e.g. "12.5 [Divine]"; hover shows the name. */
export const Amt = ({ cur, id, v, d = 2, size = 18, fmtFn = fmt }: { cur: CurrencyMap; id: string; v: number | null | undefined; d?: number; size?: number; fmtFn?: (v: number, d: number) => string }) =>
  <span className="amt" title={v == null ? undefined : `${fmtFn(v, d)} ${cur[id]?.name ?? id}`}>{v == null ? '—' : fmtFn(v, d)}<Icon cur={cur} id={id} size={size} /></span>

/** A gold amount ("1.2M" + coins); a trailing "+" when some steps have no known fee. */
export const Gold = ({ v, unknown, size = 18 }: { v: number | null | undefined; unknown?: number; size?: number }) =>
  v == null ? <span>—</span> : <span className="amt" title={`${Math.round(v).toLocaleString()} gold${unknown ? ` plus ${unknown} step(s) with no known fee` : ''}`}>{goldText(v, unknown).replace(' gold', '')}<GoldIcon size={size} /></span>
