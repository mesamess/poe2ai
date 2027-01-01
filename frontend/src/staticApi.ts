/**
 * Static mode (VITE_STATIC=1): the hosted GitHub Pages copy has no backend. It reads JSON files
 * exported hourly by `python -m arbitrage export` and repeats the API's filtering here.
 * The URL → file table must match FIXED in backend/arbitrage/export.py.
 */
import type { Json } from './api'
import { deleteTrade, listTrades, pauseTrade, saveTrade } from './localJournal'
import { atSizeFor, checkRoute, parseGraph, type RouteGraph } from './routeModel'

export const STATIC = import.meta.env.VITE_STATIC === '1'
const BASE = `${import.meta.env.BASE_URL}data/`
const TTL_MS = 5 * 60_000

const FIXED: Record<string, string> = {
  '/api/status': 'status.json',
  '/api/market/currencies': 'market-currencies.json',
  '/api/analytics/rankings?min_volume_ex=5000': 'analytics-rankings.json',
  '/api/analytics/correlation?top=18': 'analytics-correlation.json',
  '/api/analytics/lifetimes': 'analytics-lifetimes.json',
  '/api/analytics/movers': 'analytics-movers.json',
  '/api/market/cross-source?min_discrepancy=15&limit=60': 'market-cross-source.json',
  '/api/market/anomalies?limit=60': 'market-anomalies.json',
  '/api/journal/market': 'journal-market.json',        // also read directly by localJournal.ts
  '/api/route/graph': 'route-graph.json',              // read by routeCheck below (custom chains, repeats)
}

export const LOCAL_ONLY = 'Not available on the hosted read-only page: run the app locally (./run.sh) for this.'

class Missing extends Error {}
const cache = new Map<string, { at: number; p: Promise<Json> }>()

export function staticFile(name: string): Promise<Json> {
  const hit = cache.get(name)
  if (hit && Date.now() - hit.at < TTL_MS) return hit.p
  const p = fetch(BASE + name, { cache: 'no-cache' }).then(r => {
    if (r.status === 404) throw new Missing(name)
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`)
    return r.json()
  })
  p.catch(() => cache.delete(name))
  cache.set(name, { at: Date.now(), p })
  return p
}

/** Same rule as safe_name() in export.py. */
const safe = (s: string) => s.replace(/[^A-Za-z0-9-]/g, '_')

async function withCurrencies(name: string): Promise<Json> {
  const [d, currencies] = await Promise.all([staticFile(name), staticFile('currencies.json')])
  return { ...d, currencies }
}

async function opportunities(q: URLSearchParams): Promise<Json> {
  const all = await staticFile('opportunities.json')
  const tier = q.get('tier'), status = q.get('status'), start = q.get('start')
  const num = (k: string) => (q.get(k) != null && q.get(k) !== '' ? Number(q.get(k)) : null)
  const minRoi = num('min_roi'), minConf = num('min_confidence'), maxSteps = num('max_steps')
  let rows: Json[] = all.items
  if (q.get('primary_only') !== 'false') rows = rows.filter(o => o.is_primary ?? true)
  if (q.get('include_theoretical') !== 'true' && !tier) rows = rows.filter(o => o.tier !== 'theoretical')
  if (tier) rows = rows.filter(o => o.tier === tier)
  if (status) rows = rows.filter(o => o.status === status)
  if (start) rows = rows.filter(o => o.start === start)
  if (minRoi != null) rows = rows.filter(o => o.net_roi >= minRoi)
  if (minConf != null) rows = rows.filter(o => o.confidence >= minConf)
  if (maxSteps != null) rows = rows.filter(o => o.n_steps <= maxSteps)
  return { ...all, items: rows.slice(0, num('limit') ?? 300), total: rows.length }
}

async function marketCurrencies(q: URLSearchParams): Promise<Json> {
  const all = await staticFile('market-currencies.json')
  const minVol = Number(q.get('min_volume_ex') ?? 0), cat = q.get('category')
  return { ...all, items: all.items.filter((r: Json) => r.volume_ex >= minVol && (!cat || r.category === cat)) }
}

/** Price any round trip on the hosted page, like the local app's /api/route/check: a listed route comes from the
 *  published listing; any other is priced in the browser with the same cost model (routeModel.ts). */
let graphCache: { raw: Json; g: RouteGraph } | null = null
async function routeGraph(): Promise<RouteGraph | null> {
  try {
    const raw = await staticFile('route-graph.json')
    if (!graphCache || graphCache.raw !== raw) graphCache = { raw, g: parseGraph(raw) }
    return graphCache.g
  } catch { return null }
}

async function routeCheck(q: URLSearchParams): Promise<Json> {
  const key = q.get('route') ?? ''
  const nodes = key.split('>').filter(Boolean)
  const units = q.get('units') ? Number(q.get('units')) : null
  const [all, g] = await Promise.all([staticFile('opportunities.json'), routeGraph()])
  const o = all.items.find((x: Json) => x.key === key)
  if (o) {
    let opportunity = o
    try { opportunity = (await staticFile(`opportunity/${safe(key)}.json`)).opportunity } catch { /* listing row is enough */ }
    const at = g && units ? atSizeFor(g, nodes, units) : null
    return { ok: true, listed: true, key, opportunity, ...(at ? { at_size: at } : {}), ex_per_div: all.ex_per_div,
      currencies: await staticFile('currencies.json').catch(() => ({})) }
  }
  if (!g) return { ok: false, listed: false, key, currencies: await staticFile('currencies.json').catch(() => ({})), reason: 'Pricing data for custom routes isn\'t published yet; it appears with the next hourly update.' }
  return { ...checkRoute(g, nodes, units), ex_per_div: g.ex_per_div, currencies: await staticFile('currencies.json').catch(() => ({})) }
}

export async function staticGet(url: string): Promise<Json> {
  if (FIXED[url]) return staticFile(FIXED[url])
  const [path, qs = ''] = url.split('?')
  const q = new URLSearchParams(qs)
  if (path === '/api/trades') return listTrades()                       // this browser's own journal
  if (path === '/api/route/check') return routeCheck(q)
  try {
    if (path === '/api/opportunities') return await opportunities(q)
    if (path === '/api/opportunities/detail') return await withCurrencies(`opportunity/${safe(q.get('key') ?? '')}.json`)
    if (path === '/api/market/currencies') return await marketCurrencies(q)
    if (path.startsWith('/api/market/currency/')) {
      return await withCurrencies(`currency/${safe(decodeURIComponent(path.slice('/api/market/currency/'.length)))}.json`)
    }
  } catch (e) {
    if (e instanceof Missing) {
      throw new Error(path.startsWith('/api/market/currency/')
        ? 'The hosted page only includes details for the most traded currencies. Run the app locally for every currency.'
        : 'This opportunity is not in the latest hosted snapshot.')
    }
    throw e
  }
  throw new Error(LOCAL_ONLY)
}

/** Writes on the hosted page: only the journal, stored in this browser. */
const tradeId = (url: string) => { const m = url.match(/^\/api\/trades\/(\d+)$/); return m ? Number(m[1]) : null }
export async function staticWrite(method: 'POST' | 'PUT' | 'DELETE', url: string, body?: unknown): Promise<Json> {
  const id = tradeId(url)
  const pause = url.match(/^\/api\/trades\/(\d+)\/pause\?paused=(true|false)$/)
  if (method === 'POST' && pause) return pauseTrade(Number(pause[1]), pause[2] === 'true')
  if (method === 'POST' && url === '/api/trades') return saveTrade(body)
  if (method === 'PUT' && id != null) return saveTrade(body, id)
  if (method === 'DELETE' && id != null) return deleteTrade(id)
  throw new Error(LOCAL_ONLY)
}
