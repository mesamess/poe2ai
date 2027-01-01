# Data-source research & feasibility assessment

_Research performed 2027-01-01 against the live "Conquerors of Wraeclast" league. All findings below were
verified with real HTTP requests; nothing is assumed from memory._

## TL;DR

* **All three sources ultimately derive from the same upstream dataset: GGG's official Currency Exchange (CX)
  hourly market digest.** There is effectively **one market** (the in-game Currency Exchange). Cross-site price
  differences are therefore mostly *methodology / timing* differences, not exploitable inter-market spreads.
  The tool treats cross-source disagreement as a **data-quality signal**, not as a trade.
* The genuinely tradable inefficiency is **cross-pair mispricing inside the CX**: each currency trades against many
  counterparts (Divine, Exalted, Chaos, and hundreds of direct pairs), and the implied value of the same item can
  differ by 5–50 % between pair markets. Multi-step cycles (e.g. `Chaos → Greater Exalted → Divine → Chaos`) exploit
  this.
* **No source exposes an order book or executable bid/ask.** Rates are hourly volume-weighted averages (VWAP) of
  completed trades. A raw VWAP cycle scan flags ~50 % of all triangles as ">1 % profitable" — overwhelmingly a
  bid/ask-bounce artifact. Every opportunity in this tool is therefore passed through a spread + slippage + integer
  lot model and a confidence score, and is labelled **theoretical / executable / high-confidence** accordingly.
* Best primary source: **poe2scout `SnapshotPairs`** (3 400+ pairs, both-side volumes and stock levels, one atomic
  hourly snapshot ⇒ internally consistent). poe.ninja provides independent pair rates + 21-day daily history for
  confirmation and charts. poe2db provides per-pair **daily OHLC candles** (the only spread proxy available) via HTML.

## 1. poe2scout — `https://api.poe2scout.com` (primary)

Documented REST API with an OpenAPI 3.1 spec at `/openapi/v1.json` (Swagger UI at `/swagger/index.html`).
The website `poe2scout.com/api/*` paths are SPA routes and return HTML — the real API is on the `api.` subdomain.

| Endpoint | Content | Use |
|---|---|---|
| `GET /Realms` | realms (`poe2/poe2`, `poe1/pc`…) | — |
| `GET /{realm}/Leagues` | leagues with `IsCurrent`, `DivinePrice` (ex per div), `ChaosDivinePrice` | league auto-detect |
| `GET /{realm}/Leagues/{league}/SnapshotPairs` | **every CX pair of the latest hourly snapshot** (3 434 pairs, 636 currencies, 17 categories; ~2 200 with volume) | **arbitrage graph** |
| `GET …/ExchangeSnapshot` | snapshot `Epoch`, total volume, market cap | snapshot identity / freshness |
| `GET …/SnapshotHistory?limit=N` | hourly total volume / market cap | market activity |
| `GET …/Currencies/ByCategory?category=&dataPoints=7\|8&frequencyHours=` | per-currency price (ex) + price logs | valuations |
| `GET …/Items/{itemId}/History?logCount=N` | **hourly** price history per item | chart backfill |
| `GET …/ReferenceCurrencies` | ex / chaos / divine relative prices | normalisation |
| `GET …/Currencies/Pairs/{a}/{b}/History` | pair history — **returned empty in testing** | not used |

`SnapshotPairs` record (per side `CurrencyOneData` / `CurrencyTwoData`):

```
VolumeTraded  units of THIS currency traded in the pair during the snapshot hour
RelativePrice pair-implied price of this currency in Exalted (valued via the counterpart's price)
ValueTraded   VolumeTraded × RelativePrice  (Exalted)
StockValue    value of this currency's stock on the book (Exalted)
HighestStock  highest stock of this currency offered in the pair during the hour (units)
```

**Pair VWAP:** `rate(A→B) = VolumeTraded_B / VolumeTraded_A` (units of B per unit of A). Verified:
Divine/Exalted gives 4 748 828 / 13 779 = 344.6 ex per div, matching the site. Numeric fields are sometimes
JSON strings (the schema allows `number | string`) — the client coerces them.

Update frequency: hourly (`Epoch` on the hour, verified 48 consecutive hourly epochs). Served via Cloudflare
(cache ~5 min). No auth, no published rate limit — we poll at most a few requests per scan.

## 2. poe.ninja — `https://poe.ninja/poe2/api/...` (secondary / confirmation)

Undocumented but stable JSON endpoints used by the site itself:

| Endpoint | Content |
|---|---|
| `GET /poe2/api/data/index-state` | economy leagues (`name`, `url` slug, `indexed`) |
| `GET /poe2/api/economy/exchange/current/overview?league=&type=` | per item: `primaryValue` (in Divine), `volumePrimaryValue`, `maxVolumeCurrency`, `maxVolumeRate`, 7-point `sparkline` (% change) |
| `GET /poe2/api/economy/exchange/current/details?league=&type=&id={detailsId}` | per item: **pair rates vs Divine/Exalted/Chaos** with volume and **21 days of daily history** |

Working `type` values (verified): `Currency, Fragments, Runes, Essences, Ritual, Breach, Delirium, Expedition,
SoulCores, Idols, UncutGems, Abyss, LineageSupportGems, Verisium`.
Item ids are the same GGG trade ids used by poe2scout (`divine`, `exalted`, `alch`, …) — sources join on id.
`Cache-Control: max-age=600` ⇒ data changes at most every 10 min; `details` is one request per item so it is fetched
lazily (charts, opportunity confirmation) and cached, never for all ~700 items per scan.

Limitation: pair rates only against the three core currencies, not direct pairs (e.g. Vaal↔GCP).

## 3. poe2db — `https://poe2db.tw/Economy` (tertiary, HTML only)

No JSON API. Server-rendered tables:

* `/Economy` — per currency: ratio against its most-traded counterpart (`A <icon> ↔ B <icon>`), 7-day % change,
  24h volume. Counterparts are identifiable from `href="Economy_<id>"` links (same GGG ids).
* `/Economy_<id>` — **every pair for that currency** (e.g. 188 for Annulment) with 24h ratio + volume, and an inline
  ECharts script containing **daily OHLC candles** `[date, open, close, low, high]` for the main pair.

The OHLC low/high range is the **only spread/volatility evidence available anywhere** without an authenticated API,
so poe2db is used as a rate-limited, cached *enrichment* for the legs of top-ranked opportunities.

## 4. Other sources investigated

| Source | Result |
|---|---|
| Official trade API `POST /api/trade2/exchange/poe2/{league}` (live bulk listings ≈ order book) | **401 Unauthorized** without a logged-in session. Automating a personal session cookie is a ToS/credential risk → **not used**. |
| Official CX API `GET /currency-exchange` (pathofexile.com developer docs) | Requires an OAuth app with the `service:cxapi` scope (manual GGG approval). Same digest the sites use, plus `lowest_ratio`/`highest_ratio` per hour, which would give a true spread proxy. **Recommended future upgrade** if you register an app — the source layer is pluggable for this. |

## 5. What can (and cannot) support executable arbitrage

| Need | Available? | How we handle it |
|---|---|---|
| Executable bid/ask | ❌ none | Spread model per leg (base + liquidity term, widened by poe2db OHLC range) |
| Order-book depth | ❌ | `HighestStock` + hourly volume as depth proxies; square-root impact model |
| Traded volume | ✅ hourly, per pair, per side | liquidity score, max trade size (participation cap) |
| Integer lot sizes | ✅ (items are discrete) | simulation floors every leg; kills "profits" through expensive items at small size |
| History | ✅ hourly (scout items, our own stored snapshots), daily (ninja pairs, poe2db candles) | volatility, MAs, stability checks |
| Trade fees | CX charges **gold**, not currency | reported separately as an estimated gold cost, not deducted from currency P&L |

## 6. Known false-positive mechanisms

1. **Bid/ask bounce:** pair A/X VWAP dominated by sellers, pair X/B by buyers ⇒ an apparent cycle with no real edge.
   *Mitigation:* per-leg spread model; poe2db high/low range; persistence requirement.
2. **Time-averaging:** a trending currency's hourly VWAP differs by pair because trades happened at different times.
   *Mitigation:* compare leg rate to its rolling median; penalise jumps.
3. **Thin pairs:** 3–30 units traded produce absurd rates (observed: a 30 000× "cycle" through a shard with 32 ex
   volume). *Mitigation:* minimum volume/value per leg, trade-count score.
4. **Manipulation / fat-finger listings:** one trade at an absurd ratio. *Mitigation:* same as 3 plus ROI-plausibility
   penalty (ROI > 30 % is treated as suspicious, not as a jackpot).
5. **Stale / mixed snapshots:** combining different hours' data creates fake cycles. *Mitigation:* the arbitrage graph
   is built from exactly one poe2scout epoch; scans are deduplicated by epoch; data older than the freshness threshold
   marks opportunities stale.
6. **Cross-source "arbitrage":** the sites are views of the same market; their differences are not tradable.

## 7. Feasibility verdict

Feasible and useful, with honest framing. The tool can rank cross-pair cycles and **conversion routes** by
liquidity-adjusted, spread-adjusted profit, size them realistically, and track how long they persist. It cannot
guarantee fills — no public data can — so every number is labelled as an estimate with a confidence score, and the
built-in trade journal lets you compare predicted vs. realised results to calibrate the spread model over time.
