import type { CurrencyMap } from './api'

export const fmt = (x: number | null | undefined, d = 2): string =>
  x == null || Number.isNaN(x) ? '—' : x.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d })

export const fmtSig = (x: number | null | undefined, sig = 4): string => {
  if (x == null || Number.isNaN(x)) return '—'
  if (x === 0) return '0'
  const a = Math.abs(x)
  if (a >= 1000) return x.toLocaleString(undefined, { maximumFractionDigits: 0 })
  return Number(x.toPrecision(sig)).toString()
}

export const pct = (x: number | null | undefined, d = 1, ratio = true): string =>
  x == null || Number.isNaN(x) ? '—' : `${x >= 0 && ratio ? '' : ''}${(ratio ? x * 100 : x).toFixed(d)}%`

export const signedPct = (x: number | null | undefined, d = 1): string =>
  x == null || Number.isNaN(x) ? '—' : `${x > 0 ? '+' : ''}${x.toFixed(d)}%`

export const compact = (x: number | null | undefined): string => {
  if (x == null || Number.isNaN(x)) return '—'
  const a = Math.abs(x)
  if (a >= 1e9) return (x / 1e9).toFixed(2) + 'B'
  if (a >= 1e6) return (x / 1e6).toFixed(2) + 'M'
  if (a >= 1e3) return (x / 1e3).toFixed(1) + 'k'
  return x.toFixed(a < 10 ? 2 : 0)
}

export const name = (cur: CurrencyMap, id: string) => cur[id]?.name ?? id

export const ago = (iso: string | null | undefined): string => {
  if (!iso) return '—'
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 90) return `${Math.round(s)}s ago`
  if (s < 5400) return `${Math.round(s / 60)} min ago`
  if (s < 172800) return `${(s / 3600).toFixed(1)} h ago`
  return `${(s / 86400).toFixed(1)} d ago`
}

export const minutes = (m: number) => (m < 90 ? `${Math.round(m)} min` : `${(m / 60).toFixed(1)} h`)

export const FLAG_HELP: Record<string, string> = {
  stale: 'Snapshot is older than the freshness threshold.',
  'thin-leg': 'At least one leg has low hourly traded value.',
  'low-trade-count': 'Few units traded on at least one leg: rate is noisy.',
  'rate-jump': 'A leg rate deviates strongly from its recent history (possible outlier or manipulation).',
  'no-history': 'No history yet to verify rate stability.',
  contradicted: 'An independent source disagrees with a leg rate by more than 20%.',
  unverified: 'Not cross-checked against poe.ninja or poe2db (outside the enrichment top-N).',
  new: 'First time seen. High confidence requires persistence across snapshots.',
  'implausible-roi': 'ROI is so high it is more likely a data artifact than free money.',
  'wide-range': 'poe2db daily high/low range indicates wide spreads; the spread estimate was widened.',
  'size-fragile': 'Profitable at small size but not at the target investment.',
  'spread-eats-edge': 'Estimated spreads exceed the theoretical edge.',
  'lot-size-or-capacity': 'Whole-item rounding or capacity kills the edge at any practical size.',
  'structural-premium': 'Edge mostly comes from a systematic quote-currency premium: post orders and wait (flip), not instant.',
}

export const TIER_LABEL: Record<string, string> = {
  high_confidence: 'High confidence', executable: 'Potentially executable', theoretical: 'Theoretical',
}

/** Local wall-clock time (HH:MM) of an ISO timestamp. */
export const hm = (iso: string | null | undefined): string =>
  iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '—'

/** Currency Exchange gold fee, e.g. "1.09M gold"; a trailing "+" means some legs' fees are unknown (lower bound). */
export const goldText = (g: number | null | undefined, unknownLegs = 0): string =>
  g == null ? '—' : `${g >= 1000 ? compact(g) : Math.round(g)}${unknownLegs > 0 ? '+' : ''} gold`
export const GOLD_HELP = 'Currency Exchange gold fee: charged on each item you receive (per poe2db\'s fee list), paid when you place the order and not refunded if you cancel. Gold is not a tradable currency, so it is shown separately, not subtracted from profit.'

/** Ratio number as the game shows it: two decimals ("1.60"), no decimals from 10,000 up. */
export const fmtRatio = (x: number): string =>
  x >= 10000 ? Math.round(x).toLocaleString('en-US') : x.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
