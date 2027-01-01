/** Headline rates shown in the desktop header and the mobile header. */
const RATE_PAIRS: [string, string][] = [['mirror', 'divine'], ['divine', 'chaos'], ['divine', 'exalted'], ['chaos', 'exalted']]
const rateNum = (x: number) => x.toLocaleString('en-US', { maximumFractionDigits: x >= 100 ? 0 : x >= 10 ? 1 : 2 })

/** Header strip of headline rates, "1 [Mirror] = n [Divine]" etc., from the latest snapshot's consensus values. */
export function RateStrip({ h, size = 18, className = 'rate-strip' }: { h?: Record<string, { value_ex: number; name: string; icon?: string | null }>; size?: number; className?: string }) {
  if (!h) return null
  const ico = (id: string) => h[id]?.icon ? <img src={h[id].icon!} alt={h[id].name} width={size} height={size} className="icon" /> : <b>{h[id]?.name}</b>
  return (
    <div className={className}>
      {RATE_PAIRS.filter(([a, b]) => h[a] && h[b]).map(([a, b]) => {
        const r = h[a].value_ex / h[b].value_ex
        return (
          <span key={a + b} className="rate" title={`1 ${h[a].name} ≈ ${rateNum(r)} ${h[b].name} (hourly consensus value, not a guaranteed exchange rate)`}>
            1{ico(a)}<span className="muted">=</span>{rateNum(r)}{ico(b)}
          </span>)
      })}
    </div>
  )
}
