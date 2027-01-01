import { STATIC, staticGet, staticWrite } from './staticApi'
export type CurrencyMeta = { name: string; icon?: string | null; category?: string }
export type CurrencyMap = Record<string, CurrencyMeta>

export type Leg = {
  frm: string; to: string; q_in: number; q_spent: number; q_out: number; vwap: number; r_eff: number
  half_spread: number; impact: number; trade_value_ex: number; pair_value_ex: number; minutes: number
  change: number; spread_basis: string[]; gold?: number | null
}

export type Opportunity = {
  key: string; kind: string; route: string[]; start: string; end: string; n_steps: number
  tier: 'theoretical' | 'executable' | 'high_confidence'; status: string
  theoretical_edge: number; cost_adjusted_edge: number; confidence: number; liquidity_score: number
  components: Record<string, number>; flags: string[]
  invested_units: number; invested_ex: number; invested_div: number; expected_return_units: number
  gross_profit_ex: number; gross_profit_div: number; net_profit_ex: number; net_profit_div: number; net_roi: number
  minutes: number; target_units: number; target_net_profit_div: number; target_net_roi: number
  min_units: number; capacity_units: number; max_profitable_units: number; size_fragile: boolean
  legs?: Leg[]; curve?: [number, number, number][]
  epochs_seen: number; first_seen_at: number | null; risk_adjusted_profit_div: number
  categories: string[]; family: string; is_primary: boolean; variants: number
  structural_share: number; idiosyncratic_edge: number; execution_style: 'take' | 'flip'
  gold?: number; gold_unknown_legs?: number; gold_cost_ex?: number; target_gold?: number; gold_per_div_profit?: number | null
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init)
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`
    try { const j = await r.json(); msg = j.detail ?? msg } catch { /* not json */ }
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = any

export const api = STATIC ? {
  get: <T = Json>(url: string) => staticGet(url) as Promise<T>,
  post: <T = Json>(url: string, body?: unknown) => staticWrite('POST', url, body) as Promise<T>,
  put: <T = Json>(url: string, body?: unknown) => staticWrite('PUT', url, body) as Promise<T>,
  del: <T = Json>(url: string) => staticWrite('DELETE', url) as Promise<T>,
} : {
  get: <T = Json>(url: string) => req<T>(url),
  post: <T = Json>(url: string, body?: unknown) =>
    req<T>(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }),
  put: <T = Json>(url: string, body?: unknown) =>
    req<T>(url, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }),
  del: <T = Json>(url: string) => req<T>(url, { method: 'DELETE' }),
}

/** What the "log a trade" dialog starts from: an opportunity, an existing journal trade, or nothing. */
/** repeat: start a new trade on a route you traded before, re-priced on the latest snapshot (listed or not) */
export type TradeDraft = { edit?: boolean; opp?: Opportunity; oppKey?: string; trade?: Json; cur?: CurrencyMap; repeat?: { route: string[]; units?: number; last?: { give: number | null; get: number | null }[] } }

/** A past trade as a "repeat this route" draft: its route (from the steps) and starting size, or null if it isn't a round trip. */
export function repeatOf(t: Json | null | undefined): TradeDraft['repeat'] | null {
  const legs = t?.legs ?? []
  const route: string[] = legs.length ? [...legs.map((l: Json) => l.give_currency), legs[legs.length - 1].get_currency] : (t?.route ?? [])
  if (route.length < 3 || route[0] !== route[route.length - 1] || route.some(c => !c)) return null
  const units = Number(legs[0]?.give_qty ?? t?.amount_in)
  // what you gave/received last time, shown as hints when the route can't be re-priced
  const last = legs.map((l: Json) => ({ give: l.give_qty ?? null, get: l.get_qty ?? null }))
  return { route, units: units > 0 ? units : undefined, last: last.length ? last : undefined }
}
/** The most recent non-draft trade that was a round trip. */
export const lastRepeatable = (items: Json[] = []) =>
  [...items].filter(t => t.status !== 'draft' && repeatOf(t))
    .sort((a, b) => Date.parse(b.started_at ?? b.created_at) - Date.parse(a.started_at ?? a.created_at))[0] ?? null
