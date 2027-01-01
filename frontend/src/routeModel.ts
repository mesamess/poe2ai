/**
 * Browser copy of the scanner's cost model, so the hosted page can price any round trip ("custom chain")
 * exactly like the local app's /api/route/check. It mirrors, line for line:
 *   backend/arbitrage/engine/rates.py        (impact, effective rate, capacity, fill time)
 *   backend/arbitrage/engine/simulate.py     (integer-lot simulation, size grid, profit curve)
 *   backend/arbitrage/engine/confidence.py   (confidence score)
 *   backend/arbitrage/engine/opportunities.py (evaluate_cycle, tiers, status)
 *   backend/arbitrage/scanner.py check_route  (the result shape)
 * Input: data/route-graph.json (Scanner.route_graph). tests/test_route_model.py runs this file against the
 * Python model, so change both together. Still an estimate from hourly averages, never a quote.
 */
import type { Json } from './api'

type Edge = {
  frm: string; to: string; vwap: number; value_ex: number; vol_frm: number; vol_to: number; highest_stock_to: number
  residual: number; half_spread: number; spread_basis: string[]; gold_fee: number | null; stability: number | null
}
type Model = { impact_k: number; participation_cap: number; stock_share_cap: number; fill_participation: number
  ui_minutes_per_leg: number; gold_value_ex_per_1000: number; gold_fee_basis: string }
type Detection = { min_roi: number; min_trade_value_ex: number; target_investment_div: number; high_confidence_threshold: number
  min_epochs_for_high_confidence: number; suspicious_roi: number; stale_after_minutes: number }
export type RouteGraph = {
  ok: boolean; league: string; epoch: number; ex_per_div: number; edges: Map<string, Edge>; values: Record<string, number>
  quote_bias: Record<string, number>; categories: Record<string, string>; epochs_seen: Record<string, number>
  listed: Set<string>; model: Model; detection: Detection
}

/** Python's round(): halves go to the even neighbour (JS Math.round always rounds halves up). */
export function pyRound(x: number, nd = 0): number {
  const m = 10 ** nd, y = x * m, f = Math.floor(y), d = y - f
  const r = d > 0.5 ? f + 1 : d < 0.5 ? f : (f % 2 === 0 ? f : f + 1)
  return r / m
}

export function parseGraph(raw: Json): RouteGraph {
  const f: string[] = raw.edge_fields
  const edges = new Map<string, Edge>()
  for (const row of raw.edges ?? []) {
    const e = Object.fromEntries(f.map((k, i) => [k, row[i]])) as Edge
    edges.set(`${e.frm}>${e.to}`, e)
  }
  return { ...raw, edges, listed: new Set(raw.listed ?? []) } as RouteGraph
}

// ---- rates.py ----
const impact = (tradeEx: number, pairEx: number, m: Model) =>
  tradeEx <= 0 ? 0 : Math.min(0.5, m.impact_k * Math.sqrt(tradeEx / Math.max(pairEx, 1)))
const effectiveRate = (e: Edge, tradeEx: number, m: Model): [number, number] => {
  const imp = impact(tradeEx, e.value_ex, m)
  return [e.vwap * (1 - e.half_spread) * (1 - imp), imp]
}
const legCapacityEx = (e: Edge, valueTo: number, m: Model) => {
  const flow = m.participation_cap * e.value_ex
  return e.highest_stock_to > 0 && valueTo > 0 ? Math.min(flow, m.stock_share_cap * e.highest_stock_to * valueTo) : flow
}
const fillMinutes = (tradeEx: number, e: Edge, m: Model) =>
  m.ui_minutes_per_leg + tradeEx / (Math.max(e.value_ex, 1) * m.fill_participation / 60)

// ---- simulate.py ----
type Leg = Json
type Sim = { start: string; start_units: number; final_units: number; invested_ex: number; gross_return_ex: number
  net_return_ex: number; change_value_ex: number; minutes: number; legs: Leg[]; completed: boolean; gold: number
  gold_unknown_legs: number; gold_cost_ex: number; net_profit_ex: number; gross_profit_ex: number; net_roi: number }

const legGold = (e: Edge, qOut: number, m: Model) =>
  e.gold_fee == null ? null : qOut <= 0 ? 0 : m.gold_fee_basis === 'per_unit_received' ? e.gold_fee * qOut : e.gold_fee

export function simulate(edges: Edge[], startUnits: number, values: Record<string, number>, m: Model): Sim {
  const start = edges[0].frm, vStart = values[start], invested = startUnits * vStart
  let q = startUnits, grossQ = startUnits, changeValue = 0, minutes = 0, completed = true
  const legs: Leg[] = []
  for (const e of edges) {
    grossQ *= e.vwap
    const tradeVal = q * values[e.frm]
    const [r, imp] = effectiveRate(e, tradeVal, m)
    const out = Math.floor(q * r + 1e-9)
    const spent = out > 0 ? Math.min(q, Math.ceil(out / r - 1e-9)) : 0
    const change = q - spent
    changeValue += change * values[e.frm] * (1 - e.half_spread)
    const mins = fillMinutes(tradeVal, e, m)
    minutes += mins
    legs.push({ frm: e.frm, to: e.to, q_in: q, q_spent: spent, q_out: out, vwap: e.vwap, r_eff: r, half_spread: e.half_spread,
      impact: imp, trade_value_ex: tradeVal, pair_value_ex: e.value_ex, minutes: mins, change, spread_basis: [...e.spread_basis],
      gold: legGold(e, out, m) })
    q = out
    if (q <= 0) { completed = false; break }
  }
  const final = completed ? q : 0
  const gold = legs.reduce((a, l) => a + (l.gold ?? 0), 0)
  const goldCost = m.gold_value_ex_per_1000 > 0 ? gold / 1000 * m.gold_value_ex_per_1000 : 0
  const gross = grossQ * vStart, net = final * vStart + changeValue - goldCost
  return { start, start_units: startUnits, final_units: final, invested_ex: invested, gross_return_ex: gross, net_return_ex: net,
    change_value_ex: changeValue, minutes, legs, completed, gold, gold_unknown_legs: legs.filter(l => l.gold == null).length,
    gold_cost_ex: goldCost, net_profit_ex: net - invested, gross_profit_ex: gross - invested,
    net_roi: invested > 0 ? (net - invested) / invested : 0 }
}

const capacityUnits = (edges: Edge[], values: Record<string, number>, m: Model) =>
  Math.min(...edges.map(e => legCapacityEx(e, values[e.to], m))) / values[edges[0].frm]

function sizeGrid(lo0: number, hi0: number, n = 24): number[] {
  const lo = Math.max(1, Math.ceil(lo0)), hi = Math.max(lo, Math.floor(hi0))
  if (hi <= lo) return [lo]
  const pts = new Set([lo, hi]), ratio = (hi / lo) ** (1 / (n - 1))
  let x = lo
  for (let i = 0; i < n; i++) { pts.add(pyRound(x)); x *= ratio }
  return [...pts].filter(p => lo <= p && p <= hi).sort((a, b) => a - b)
}

function profitCurve(edges: Edge[], values: Record<string, number>, m: Model, minTradeEx: number) {
  const vStart = values[edges[0].frm], minUnits = Math.max(1, Math.ceil(minTradeEx / vStart))
  const cap = capacityUnits(edges, values, m)
  if (cap < minUnits) return { points: [] as number[][], optimal: null as Sim | null, max_profitable_units: 0, capacity_units: cap, min_units: minUnits }
  let best: Sim | null = null, maxProf = 0
  const points: number[][] = []
  for (const u of sizeGrid(minUnits, cap)) {
    const s = simulate(edges, u, values, m)
    points.push([u, s.net_profit_ex, s.net_roi])
    if (s.net_profit_ex > 0) maxProf = u
    if (best === null || s.net_profit_ex > best.net_profit_ex) best = s
  }
  return { points, optimal: best, max_profitable_units: maxProf, capacity_units: cap, min_units: minUnits }
}

// ---- confidence.py (as check_route calls it: no cross-source confirmations) ----
const WEIGHTS: Record<string, number> = { freshness: 1.5, liquidity: 1.5, trade_count: 1.0, stability: 1.0, cross_source: 0.6,
  persistence: 1.2, legs: 0.5, plausibility: 1.5 }
const HARD_FLAGS = new Set(['stale', 'implausible-roi', 'contradicted', 'rate-jump'])
const clamp = (x: number, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, x))

function scoreRoute(edges: Edge[], netRoi: number, epochsSeen: number, ageMin: number, d: Detection) {
  const flags: string[] = [], c: Record<string, number> = {}
  c.freshness = ageMin <= 75 ? 1 : clamp(1 - (ageMin - 75) / Math.max(d.stale_after_minutes - 15, 1))
  if (ageMin > d.stale_after_minutes) flags.push('stale')
  c.liquidity = clamp(Math.log10(Math.max(Math.min(...edges.map(e => e.value_ex)), 1) / 1e3) / 3)
  if (c.liquidity < 0.25) flags.push('thin-leg')
  c.trade_count = clamp(Math.log10(Math.max(Math.min(...edges.map(e => Math.min(e.vol_frm, e.vol_to))), 1)) / 3.5)
  if (c.trade_count < 0.4) flags.push('low-trade-count')
  const devs = edges.map(e => e.stability).filter((x): x is number => x != null)
  if (devs.length) {
    const worst = Math.max(...devs)
    c.stability = Math.exp(-worst / 0.12)
    if (worst > 0.25) flags.push('rate-jump')
  } else { c.stability = 0.6; flags.push('no-history') }
  c.cross_source = 0.6; flags.push('unverified')
  c.persistence = ({ 1: 0.45, 2: 0.7, 3: 0.85 } as Record<number, number>)[epochsSeen] ?? (epochsSeen > 3 ? 1 : 0.45)
  if (epochsSeen <= 1) flags.push('new')
  c.legs = ({ 2: 1, 3: 1, 4: 0.85, 5: 0.7 } as Record<number, number>)[edges.length] ?? 0.6
  c.plausibility = netRoi <= 0.05 ? 1 : Math.exp(-(netRoi - 0.05) / 0.15)
  if (netRoi > d.suspicious_roi) flags.push('implausible-roi')
  if (edges.some(e => e.spread_basis.includes('poe2db-range'))) flags.push('wide-range')
  const wsum = Object.values(WEIGHTS).reduce((a, b) => a + b, 0)
  const order = ['freshness', 'liquidity', 'trade_count', 'stability', 'cross_source', 'persistence', 'legs', 'plausibility']
  const score = Math.exp(order.reduce((a, k) => a + WEIGHTS[k] * Math.log(Math.max(c[k], 0.02)), 0) / wsum) * 100
  const liq = 100 * Math.sqrt(c.liquidity * c.trade_count)
  return { score: pyRound(score, 1), liquidity_score: pyRound(liq, 1),
    components: Object.fromEntries(order.map(k => [k, pyRound(c[k], 3)])), flags }
}

// ---- opportunities.py ----
function familyKey(edges: Edge[]): string {
  // Python's sorted() is stable: ties keep route order
  const drivers = edges.map((e, i) => ({ e, i })).sort((a, b) => b.e.residual - a.e.residual || a.i - b.i).slice(0, 2)
  return drivers.map(x => `${x.e.frm}>${x.e.to}`).sort().join('|')
}
function structuralComponent(edges: Edge[], qb: Record<string, number>): number {
  let total = 0
  for (const e of edges) {
    if (e.to in qb && !(e.frm in qb)) total += qb[e.to]
    else if (e.frm in qb && !(e.to in qb)) total -= qb[e.frm]
  }
  return total
}
function classifyStatus(tier: string, netRoi: number, conf: number, flags: string[], d: Detection) {
  if (flags.includes('stale')) return 'stale'
  if (tier === 'theoretical') return 'not-executable'
  if (conf < 40 || flags.some(f => HARD_FLAGS.has(f))) return 'risky'
  return netRoi >= d.min_roi ? 'profitable' : 'marginal'
}

function evaluateCycle(nodes: string[], edges: Edge[], g: RouteGraph, epochsSeen: number, ageMin: number): Json | null {
  const { values, ex_per_div: exPerDiv, model: m, detection: d } = g
  if (nodes.some(n => !(n in values))) return null
  const start = nodes[0], vStart = values[start]
  const logEdge = edges.reduce((a, e) => a + Math.log(e.vwap), 0)
  const cae = Math.exp(edges.reduce((a, e) => a + Math.log(e.vwap * (1 - e.half_spread)), 0)) - 1
  const curve = cae > 0 ? profitCurve(edges, values, m, d.min_trade_value_ex) : null
  const minUnits = Math.max(1, Math.ceil(d.min_trade_value_ex / vStart))
  let targetUnits = Math.max(minUnits, pyRound(d.target_investment_div * exPerDiv / vStart))
  if (curve && curve.capacity_units >= minUnits) targetUnits = Math.min(targetUnits, Math.max(minUnits, Math.floor(curve.capacity_units)))
  const target = simulate(edges, targetUnits, values, m)
  const executable = !!(curve?.optimal && curve.optimal.completed && curve.optimal.net_profit_ex > 0)
  const head = executable && curve?.optimal ? curve.optimal : simulate(edges, minUnits, values, m)
  const conf = scoreRoute(edges, head.net_roi, epochsSeen, ageMin, d)
  const flags = [...conf.flags]
  const structural = structuralComponent(edges, g.quote_bias ?? {})
  const share = logEdge > 0 ? Math.max(0, Math.min(1, structural / logEdge)) : 0
  const spreadCost = -edges.reduce((a, e) => a + Math.log(1 - e.half_spread), 0)
  const idio = Math.exp(logEdge - Math.max(structural, 0) - spreadCost) - 1
  const style = share >= 0.5 ? 'flip' : 'take'
  if (style === 'flip') flags.push('structural-premium')
  const sizeFragile = executable && target.net_profit_ex <= 0
  if (sizeFragile) flags.push('size-fragile')
  if (!executable && cae <= 0) flags.push('spread-eats-edge')
  else if (!executable) flags.push('lot-size-or-capacity')
  let tier = 'theoretical'
  if (executable) {
    tier = 'executable'
    if (target.net_roi >= d.min_roi && conf.score >= d.high_confidence_threshold && !flags.some(f => HARD_FLAGS.has(f))
      && idio >= d.min_roi && epochsSeen >= d.min_epochs_for_high_confidence && !flags.includes('no-history')) tier = 'high_confidence'
  }
  const status = classifyStatus(tier, head.net_roi, conf.score, flags, d)
  const cats = [...new Set(nodes.map(n => g.categories?.[n] ?? '').filter(Boolean))].sort()
  const netDiv = head.net_profit_ex / exPerDiv
  return {
    key: [...nodes, start].join('>'), kind: 'cycle', route: [...nodes, start], start, end: start, n_steps: edges.length, tier, status,
    theoretical_edge: Math.exp(logEdge) - 1, cost_adjusted_edge: cae, confidence: conf.score, liquidity_score: conf.liquidity_score,
    components: conf.components, flags, invested_units: head.start_units, invested_ex: head.invested_ex,
    expected_return_units: head.net_return_ex / vStart, gross_profit_ex: head.gross_profit_ex, net_profit_ex: head.net_profit_ex,
    net_roi: head.net_roi, minutes: head.minutes, target_units: targetUnits, target_net_profit_ex: target.net_profit_ex,
    target_net_roi: target.net_roi, min_units: minUnits, capacity_units: curve ? curve.capacity_units : 0,
    max_profitable_units: curve ? curve.max_profitable_units : 0, size_fragile: sizeFragile, legs: head.legs,
    curve: curve ? curve.points : [], epochs_seen: epochsSeen, first_seen_at: null,
    risk_adjusted_profit_ex: executable ? Math.max(head.net_profit_ex, 0) * conf.score / 100 : 0, categories: cats,
    structural_share: share, idiosyncratic_edge: idio, execution_style: style, family: familyKey(edges), is_primary: true,
    variants: 1, gold: head.gold, gold_unknown_legs: head.gold_unknown_legs, gold_cost_ex: head.gold_cost_ex, target_gold: target.gold,
    net_profit_div: netDiv, gross_profit_div: head.gross_profit_ex / exPerDiv, invested_div: head.invested_ex / exPerDiv,
    gold_per_div_profit: netDiv > 0 ? head.gold / netDiv : null, target_net_profit_div: target.net_profit_ex / exPerDiv,
    risk_adjusted_profit_div: (executable ? Math.max(head.net_profit_ex, 0) * conf.score / 100 : 0) / exPerDiv,
  }
}

/** scanner.check_route, minus the "listed" shortcut (the caller uses the published listing for those).
 *  ageMin: minutes since the end of the snapshot hour. */
export function checkRoute(g: RouteGraph, nodes: string[], units?: number | null, ageMin?: number): Json {
  if (!g.ok) return { ok: false, reason: 'No market data yet.' }
  if (nodes.length < 3 || nodes[0] !== nodes[nodes.length - 1]) return { ok: false, reason: 'Only round trips (ending in the currency they start with) can be re-checked.' }
  const key = nodes.join('>')
  const pairs = nodes.slice(0, -1).map((a, i) => [a, nodes[i + 1]])
  const missing = pairs.filter(([a, b]) => !g.edges.has(`${a}>${b}`)).map(([a, b]) => `${a} → ${b}`)
  if (missing.length) return { ok: false, key, listed: false, reason: `No trades in the latest hour for: ${missing.join(', ')}. It can't be priced right now.` }
  const edges = pairs.map(([a, b]) => g.edges.get(`${a}>${b}`)!)
  const age = ageMin ?? (Date.now() / 1000 - (g.epoch + 3600)) / 60
  const opp = evaluateCycle(nodes.slice(0, -1), edges, g, (g.epochs_seen?.[key] ?? 0) + 1, age)
  if (!opp) return { ok: false, key, listed: false, reason: 'Some currencies on this route have no value right now.' }
  const out: Json = { ok: true, key, listed: false, opportunity: opp }
  if (units && units > 0) out.at_size = atSize(g, edges, units)
  return out
}

function atSize(g: RouteGraph, edges: Edge[], units: number): Json {
  const r = simulate(edges, units, g.values, g.model)
  return { units, net_profit_div: r.net_profit_ex / g.ex_per_div, net_roi: r.net_roi, completed: r.completed, gold: r.gold,
    gold_unknown_legs: r.gold_unknown_legs, legs: r.legs }
}

/** at_size for a listed route (the listing itself comes from the published opportunity files). */
export function atSizeFor(g: RouteGraph, nodes: string[], units: number): Json | null {
  const edges = nodes.slice(0, -1).map((a, i) => g.edges.get(`${a}>${nodes[i + 1]}`))
  return edges.every(Boolean) ? atSize(g, edges as Edge[], units) : null
}
