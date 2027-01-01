/**
 * Trade journal for the hosted page (GitHub Pages has no server): trades live in this browser's
 * localStorage and never leave the device. It mirrors the local app's /api/trades endpoints
 * (backend/arbitrage/journal.py + the trade handlers in api/app.py) so the Journal page and the
 * trade dialog work unchanged. Prices come from data/journal-market.json, exported hourly.
 *
 * Keep the maths in step with journal.py: price_legs, derive, gold, pnl, calibration.
 */
import type { Json } from './api'
import { loadRoutes, mergeRoutes } from './myRoutes'

const KEY = 'poe2ai.journal.v1'
const FORMAT = 'poe2ai-journal'

type Leg = {
  give_currency: string; get_currency: string; give_qty: number | null; get_qty: number | null
  expected_get_qty?: number | null
  market_rate?: number | null; model_rate?: number | null; model_half_spread?: number | null; model_impact?: number | null
  [k: string]: unknown
}
type Trade = {
  id: number; status: 'draft' | 'open' | 'closed'; created_at: number
  started_at: number | null; finished_at: number | null
  opportunity_key: string | null; route: string[] | null; notes: string | null; description: string | null
  currency: string | null; amount_in: number | null; amount_out: number | null; expected_out: number | null
  leftover_ex: number | null; league?: string | null; snapshot_epoch?: number | null; legs: Leg[]
  paused_at?: number | null; paused_seconds?: number | null
}
type Store = { format: string; version: 1; next_id: number; trades: Trade[] }
export type Market = {
  epoch: number; ex_per_div: number | null; values: Record<string, number>
  edges: Record<string, [number, number, number]>; gold_fees: Record<string, number>
  gold_fee_basis: 'per_unit_received' | 'per_order'; model: { impact_k: number; base_half_spread: number }
}

// ------------------------------------------------------------------ storage
function load(): Store {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    if (s && Array.isArray(s.trades)) return s
  } catch { /* corrupt: start empty rather than crash */ }
  return { format: FORMAT, version: 1, next_id: 1, trades: [] }
}
function store(s: Store) {
  try { localStorage.setItem(KEY, JSON.stringify(s)) } catch (e) {
    throw new Error(`Couldn't save in this browser (${(e as Error).message}). Export a backup and free some space.`)
  }
}

// market data: loaded once per page view (refreshed with the hourly files); kept for synchronous saves
let market: Market | null = null
let marketAt = 0
export async function loadMarket(): Promise<Market | null> {
  if (market && Date.now() - marketAt < 5 * 60_000) return market
  try {
    const r = await fetch(`${import.meta.env.BASE_URL}data/journal-market.json`, { cache: 'no-cache' })
    if (r.ok) { market = await r.json(); marketAt = Date.now() }
  } catch { /* offline: keep the last one */ }
  return market
}

// --------------------------------------------------------------- journal.py
const done = (l: Leg) => !!l.give_qty && l.get_qty != null
const prod = (xs: number[]) => xs.reduce((a, x) => a * x, 1)

/** Market VWAP and the model's rate at the logged size; a step keeps its stored prices unless it changed. */
function priceLegs(legs: Leg[], m: Market | null, previous?: Leg[]): Leg[] {
  const prev = new Map((previous ?? []).map((p, i) => [`${i}|${p.give_currency}|${p.get_currency}|${p.give_qty}`, p]))
  return legs.map((leg, i) => {
    const l = { ...leg }
    const old = prev.get(`${i}|${l.give_currency}|${l.get_currency}|${l.give_qty}`)
    if (old && old.market_rate != null) {
      for (const k of ['market_rate', 'model_rate', 'model_half_spread', 'model_impact'] as const) l[k] = old[k]
    } else if (m && l.give_qty) {
      const e = m.edges[`${l.give_currency}>${l.get_currency}`]
      if (e) {
        const [vwap, hs, pairValue] = e
        const size = l.give_qty * (m.values[l.give_currency] ?? 0)
        const imp = size <= 0 ? 0 : Math.min(0.5, m.model.impact_k * Math.sqrt(size / Math.max(pairValue, 1)))
        Object.assign(l, { market_rate: vwap, model_rate: vwap * (1 - hs) * (1 - imp), model_half_spread: hs, model_impact: imp })
      }
    }
    return l
  })
}

function derive(legs: Leg[], values: Record<string, number>) {
  const cur = legs[0].give_currency
  const amountIn = legs[0].give_qty
  const last = legs[legs.length - 1]
  const closedLoop = last.get_currency === cur
  const amountOut = closedLoop && done(last) ? last.get_qty : null
  let leftoverEx = 0
  const leftovers: { currency: string; qty: number }[] = []
  legs.slice(0, -1).forEach((a, i) => {
    const b = legs[i + 1]
    if (done(a) && b.give_qty != null && a.get_currency === b.give_currency) {
      const left = a.get_qty! - b.give_qty
      if (Math.abs(left) > 1e-9) { leftovers.push({ currency: a.get_currency, qty: left }); leftoverEx += left * (values[a.get_currency] ?? 0) }
    }
  })
  const rates = legs.map(l => l.model_rate)
  const expectedOut = amountIn && closedLoop && rates.every(r => r) ? amountIn * prod(rates as number[]) : null
  for (const l of legs) {
    l.actual_rate = done(l) ? l.get_qty! / l.give_qty! : null
    l.realized_cost = l.actual_rate && l.market_rate ? 1 - (l.actual_rate as number) / l.market_rate : null
    l.model_cost = l.model_rate && l.market_rate ? 1 - l.model_rate / l.market_rate : null
  }
  return { currency: cur, amount_in: amountIn, amount_out: amountOut, expected_out: expectedOut, leftover_ex: leftoverEx,
    leftovers, closed_loop: closedLoop, steps_done: legs.filter(done).length }
}

function gold(legs: Leg[], fees: Record<string, number>, basis: string) {
  let total = 0, unknown = 0
  for (const l of legs) {
    const fee = fees[l.get_currency]
    if (!done(l)) { l.gold = null; continue }
    if (fee == null) { l.gold = null; unknown++; continue }
    l.gold = basis === 'per_unit_received' ? fee * l.get_qty! : (l.get_qty! > 0 ? fee : 0)
    total += l.gold as number
  }
  return { gold: total, gold_unknown_legs: unknown }
}

function pnl(t: Json, values: Record<string, number>, exPerDiv: number | null) {
  const aIn = t.amount_in, aOut = t.amount_out
  if (aIn == null || aOut == null) return { profit: null, roi: null, vs_expected: null, profit_div: null }
  const v = values[t.currency]
  const leftoverUnits = v ? (t.leftover_ex ?? 0) / v : 0
  const profit = aOut + leftoverUnits - aIn
  const exp = t.expected_out
  return { profit, roi: aIn ? profit / aIn : null, vs_expected: exp ? (aOut + leftoverUnits) / exp - 1 : null,
    profit_div: v && exPerDiv ? profit * v / exPerDiv : null }
}

const median = (xs: number[]) => { const s = [...xs].sort((a, b) => a - b), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2 }
function calibration(trades: Json[], baseHalfSpread: number) {
  const real: number[] = [], modeled: number[] = []
  for (const t of trades) for (const l of t.legs ?? []) {
    if (l.realized_cost != null && l.model_cost != null) { real.push(l.realized_cost); modeled.push(l.model_cost) }
  }
  if (!real.length) return { n_steps: 0 }
  const r = median(real), m = median(modeled)
  const out: Json = { n_steps: real.length, median_realized_cost: r, median_model_cost: m, model_error: r - m }
  if (real.length >= 8) out.suggested_base_half_spread = Math.max(0, Math.round((baseHalfSpread + (r - m)) * 1e4) / 1e4)
  out.verdict = real.length < 8 ? 'not enough steps yet' : r > m + 0.005 ? 'model too optimistic' : r < m - 0.005 ? 'model too cautious' : 'model about right'
  return out
}

// ------------------------------------------------------------- api/app.py
const iso = (t: number | null | undefined) => (t ? new Date(t * 1000).toISOString() : null)

function tradeOut(stored: Trade, m: Market | null): Json {
  const t: Json = structuredClone(stored)
  const values = m?.values ?? {}
  if (t.legs.length) {
    derive(t.legs, values)
    Object.assign(t, gold(t.legs, m?.gold_fees ?? {}, m?.gold_fee_basis ?? 'per_unit_received'))
  } else Object.assign(t, { gold: null, gold_unknown_legs: 0 })
  Object.assign(t, pnl(t, values, m?.ex_per_div ?? null))
  t.gold_per_div_profit = t.gold && (t.profit_div ?? 0) > 0 ? t.gold / t.profit_div : null
  t.slippage_vs_expected = t.vs_expected
  t.paused = !!t.paused_at
  if (t.finished_at && t.started_at) t.duration_minutes = Math.max(0, t.finished_at - t.started_at - (t.paused_seconds ?? 0)) / 60
  for (const k of ['created_at', 'started_at', 'finished_at', 'paused_at']) t[k] = iso(t[k])
  return t
}

const bad = (msg: string) => { throw new Error(msg) }

function saveWith(m: Market | null, body: Json, id?: number): Json {
  const s = load()
  const existing = id != null ? s.trades.find(t => t.id === id) : undefined
  if (id != null && !existing) bad('No such trade')
  const status = body.status ?? 'closed'
  const vals: Json = {
    status, opportunity_key: body.opportunity_key ?? null, route: body.route ?? null, notes: body.notes ?? null,
    description: body.description ?? null,
    // like the server: a field that was sent wins (even null); one that wasn't keeps the stored value
    started_at: 'started_at' in body ? body.started_at : existing?.started_at ?? null,
    finished_at: 'finished_at' in body ? body.finished_at : existing?.finished_at ?? null,
  }
  let legs: Leg[] = []
  if (body.legs?.length) {
    const raw: Leg[] = body.legs.map((l: Json) => ({ give_currency: l.give_currency, get_currency: l.get_currency,
      give_qty: l.give_qty ?? null, get_qty: l.get_qty ?? null, expected_get_qty: l.expected_get_qty ?? null }))
    if (status !== 'draft') raw.slice(0, -1).forEach((a, i) => {
      if (a.get_currency !== raw[i + 1].give_currency) bad(`Step sequence broken: received ${a.get_currency}, then gave ${raw[i + 1].give_currency}`)
    })
    if (status === 'closed' && !raw.every(done)) bad('Fill in every step\'s quantities, or save the trade as still in progress')
    legs = priceLegs(raw, m, existing?.legs)
    const d = derive(legs.map(l => ({ ...l })), m?.values ?? {})
    Object.assign(vals, { currency: d.currency, amount_in: d.amount_in, amount_out: d.amount_out, expected_out: d.expected_out, leftover_ex: d.leftover_ex })
  } else if (body.currency && body.amount_in && body.amount_out != null) {
    Object.assign(vals, { currency: body.currency, amount_in: body.amount_in, amount_out: body.amount_out, expected_out: body.expected_out ?? null, leftover_ex: 0 })
  } else bad('Give either steps, or currency + amount in + amount out')
  const now = Date.now() / 1000
  if ((!existing || existing.status === 'draft') && status === 'open' && !vals.started_at) vals.started_at = now
  if (status === 'closed' && !vals.finished_at) vals.finished_at = now
  if (status === 'closed' && existing?.paused_at) {                  // finishing ends a pause
    vals.paused_seconds = (existing.paused_seconds ?? 0) + Math.max(0, now - existing.paused_at); vals.paused_at = null
  }
  if (!vals.started_at && vals.finished_at && body.duration_minutes) vals.started_at = vals.finished_at - body.duration_minutes * 60
  let t: Trade
  if (existing) { t = Object.assign(existing, vals, { legs }) } else {
    t = { id: s.next_id++, created_at: now, snapshot_epoch: m?.epoch ?? null, legs, ...vals }
    s.trades.push(t)
  }
  store(s)
  return tradeOut(t, m)
}

const sortKey = (t: Trade) => t.finished_at ?? t.started_at ?? t.created_at

export async function listTrades(): Promise<Json> {
  const m = await loadMarket()
  const rows = load().trades.sort((a, b) => sortKey(b) - sortKey(a)).map(t => tradeOut(t, m))
  const real = rows.filter(r => r.status !== 'draft')
  const closed = real.filter(r => r.status !== 'open' && r.profit != null)
  const slips = closed.map(r => r.vs_expected).filter((x: number | null) => x != null) as number[]
  const currencies = await fetch(`${import.meta.env.BASE_URL}data/currencies.json`).then(r => r.json()).catch(() => ({}))
  return { items: rows, local: true, currencies, summary: {
    n: closed.length, open: rows.filter(r => r.status === 'open').length, drafts: rows.filter(r => r.status === 'draft').length,
    realized_profit_div: closed.reduce((a, r) => a + (r.profit_div ?? 0), 0),
    win_rate: closed.length ? closed.filter(r => r.profit > 0).length / closed.length : null,
    avg_vs_expected: slips.length ? slips.reduce((a, x) => a + x, 0) / slips.length : null,
    gold_spent: real.reduce((a, r) => a + (r.gold ?? 0), 0),
    gold_unknown_legs: real.reduce((a, r) => a + (r.gold_unknown_legs ?? 0), 0),
    has_gold_fees: !!m && Object.keys(m.gold_fees).length > 0,
    calibration: calibration(real, m?.model.base_half_spread ?? 0),
  } }
}

export async function saveTrade(body: Json, id?: number): Promise<Json> { return saveWith(await loadMarket(), body, id) }
/** For the last-chance draft save when the page is being closed (no time to wait for the network). */
export function saveTradeNow(body: Json, id?: number): Json { return saveWith(market, body, id) }
/** Pause or resume a trade in progress: paused time is left out of its duration. */
export async function pauseTrade(id: number, paused: boolean): Promise<Json> {
  const s = load()
  const t = s.trades.find(x => x.id === id) ?? bad('No such trade')
  if (t.status !== 'open') bad('Only a trade in progress can be paused')
  const now = Date.now() / 1000
  if (paused && !t.paused_at) t.paused_at = now
  else if (!paused && t.paused_at) { t.paused_seconds = (t.paused_seconds ?? 0) + Math.max(0, now - t.paused_at); t.paused_at = null }
  store(s)
  return tradeOut(t, await loadMarket())
}
export function deleteTrade(id: number) {
  const s = load()
  s.trades = s.trades.filter(t => t.id !== id)
  store(s)
  return { ok: 'deleted' }
}

// ------------------------------------------------------------ backup file
export function exportJournal(): { name: string; text: string; count: number } {
  const s = load()
  const day = new Date().toISOString().slice(0, 10)
  return { name: `poe2ai-journal-${day}.json`, text: JSON.stringify({ ...s, routes: loadRoutes(), exported_at: new Date().toISOString() }, null, 1), count: s.trades.length }
}

/** Merge a backup into this browser's journal; trades already here (same start time and steps) are skipped. */
export function importJournal(text: string): { added: number; skipped: number; routes: number } {
  let data: Json
  try { data = JSON.parse(text) } catch { return bad('That file isn\'t a journal backup (not valid JSON).') }
  if (data?.format !== FORMAT || !Array.isArray(data.trades)) bad('That file isn\'t a PoE2 AI journal backup.')
  const s = load()
  const sig = (t: Json) => JSON.stringify([t.created_at, t.started_at, (t.legs ?? []).map((l: Json) => [l.give_currency, l.get_currency, l.give_qty, l.get_qty])])
  const have = new Set(s.trades.map(sig))
  let added = 0, skipped = 0
  for (const t of data.trades as Json[]) {
    if (!t || !Array.isArray(t.legs) || !['draft', 'open', 'closed'].includes(t.status)) { skipped++; continue }
    if (have.has(sig(t))) { skipped++; continue }
    s.trades.push({ ...t, id: s.next_id++ }); have.add(sig(t)); added++
  }
  store(s)
  return { added, skipped, routes: mergeRoutes(data.routes) }
}
