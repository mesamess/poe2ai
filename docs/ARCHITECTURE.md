# Architecture & algorithms

## Stack (and why)

| Layer | Choice | Reason |
|---|---|---|
| Backend | Python 3.13+, FastAPI, httpx (async) | async fetching of several sources, typed API, auto docs at `/docs` |
| Storage | SQLAlchemy Core on SQLite (WAL); any SQLAlchemy URL (e.g. PostgreSQL) via config | zero-setup locally, portable |
| Numerics | NumPy | consensus-valuation least squares, analytics |
| Frontend | React + TypeScript + Vite, Plotly (`plotly.js-dist-min`) | dense dashboard, sortable tables, interactive charts |
| Serving | FastAPI serves the built frontend ⇒ **one process, one port** | "easy to run locally" |

## Module layout

```
backend/arbitrage/
  config.py          YAML + env (ARB_*) settings, no code edits needed
  http.py            resilient HTTP: retries w/ exponential backoff + jitter, per-host rate limit,
                     429/Retry-After handling, TTL disk cache, stale-if-error fallback
  sources/           one adapter per source → normalised dataclasses (models.py)
    poe2scout.py     leagues, SnapshotPairs (primary), item history
    poeninja.py      overview (all categories), pair details (lazy)
    poe2db.py        Economy table + per-currency pair tables & OHLC (HTML parsing, lazy)
  engine/
    rates.py         pair VWAP, spread model, impact/slippage, effective rate
    valuation.py     consensus fair value of every currency (weighted log least squares)
    graph.py         rate graph from one snapshot, liquidity pruning
    cycles.py        cycle enumeration (DFS from anchors + Bellman-Ford sweep)
    simulate.py      integer-lot trade simulation, profit curve, optimal size
    confidence.py    confidence score + flags
    opportunities.py orchestration → ranked, tiered Opportunity objects
    routing.py       best conversion route A→B (max-product path with costs)
    crosssource.py   cross-source comparison & anomaly detection
    analytics.py     volatility, MAs, trends, correlation, movers
    tracking.py      opportunity lifetime tracking
  storage/           schema + repository
  scanner.py         scan pipeline + background loop
  alerts.py          Discord webhook alerts
  api/               FastAPI app & routes
frontend/            React dashboard
```

## Data flow of one scan

1. Resolve league (config value or `auto` ⇒ poe2scout `IsCurrent` softcore league).
2. Fetch poe2scout `ExchangeSnapshot` (epoch). **If this epoch was already scanned, skip the heavy work** (no
   duplicate snapshots). Otherwise fetch `SnapshotPairs`.
3. Persist the raw pair snapshot (unique on `league, source, epoch`).
4. Compute consensus valuations (below) and persist them.
5. Fetch poe.ninja overview for all categories (10-min cache) → cross-source table.
6. Build the rate graph, enumerate cycles, simulate each with integer lots and costs, score confidence.
7. Enrich top-N candidates with poe.ninja pair details and poe2db OHLC (cached, rate-limited) → re-score.
8. Tier, rank, persist, update lifetime tracking, fire alerts.

## Rates & costs

For pair (A, B) in the snapshot: `vwap(A→B) = vol_B / vol_A`.

Effective rate when converting `q` units of A:

```
r_eff(q) = vwap · (1 − h) · (1 − k_imp · sqrt(value(q) / V))
h        = min(h_max, max(h_base + k_liq · sqrt(V_ref / V), α · range_poe2db))
```

* `V` = value traded in the pair during the hour (Exalted), `V_ref` a reference volume (config).
* `h` = estimated half-spread; thin pairs get wider spreads; a poe2db daily (high−low)/mid range, when available,
  can only widen it.
* square-root market-impact term grows with trade size relative to hourly flow.
* Output is **floored to whole items** at every leg.
* Gold fees (CX) are reported separately; they are not currency.

## Arbitrage detection

1. **Graph:** nodes = currencies, directed edges both ways for each pair with volume. Edges failing liquidity minimums
   (`min_leg_value_ex`, `min_leg_units`) are dropped before search.
2. **Enumeration:** DFS for simple cycles of length 3…`max_cycle_length` (default 4) starting and ending at each
   **anchor** currency (default Divine, Exalted, Chaos — what traders actually hold). Branches are pruned when the
   optimistic log-product bound cannot reach `min_theoretical_edge`. Every cycle is canonicalised (rotation to anchor)
   so duplicates across anchors collapse. A Bellman-Ford sweep on `−log(r)` additionally reports negative cycles not
   touching anchors (informational). 2-cycles through one pair are impossible with a single VWAP and are skipped.
3. **Theoretical edge:** `Π vwap − 1` (no costs).
4. **Simulation:** for investment sizes on a geometric grid between `min_trade` and the cycle's capacity, simulate
   with `r_eff` and integer flooring ⇒ profit curve. Capacity per leg = `min(participation · V, stock_share · HighestStock
   · value)`. We report the **optimal size** (max absolute profit), the **max profitable size**, and the profit at the
   configured **target size** — opportunities that vanish at realistic size are flagged `size_fragile`.
5. **Confidence (0–100):** weighted geometric mean of freshness, weakest-leg liquidity, trade-count, rate stability
   (leg vs rolling median of stored history), cross-source confirmation (poe.ninja pair rates), persistence (number of
   consecutive epochs seen), leg count and ROI plausibility.
6. **Tiers:**
   * `theoretical` — VWAP product > 1 + min edge.
   * `executable` — positive net profit after spread/impact/lots at a size ≥ min trade, all legs pass liquidity.
   * `high_confidence` — executable, net ROI ≥ `min_roi` at target size, confidence ≥ threshold, no anomaly flags.
7. **Status badge:** profitable / marginal / risky / stale.

## Consensus valuation

Solve weighted least squares in log space over all pairs:
`min Σ w_ij (ln p_i − ln p_j − ln r_ij)²`, `p_exalted = 1`, `w_ij = ln(1 + V_ij)`.
This yields a single fair value per currency that uses every pair (not just the core three) and a **residual per
pair** (how cheap/rich that pair market is versus consensus) — the "mispriced pair" view in the UI. It is also the
normalisation used to express everything in Divine / Exalted.

## Conversion routing

Many traders do not want a cycle; they want "I have 500 Chaos and need Divines — what's the best path?".
`routing.py` runs a bounded best-first search maximising `Σ ln r_eff` from A to B (≤ 3 hops) and compares it to the
direct pair. This is often the most practically valuable output and is exposed in the UI.

## Opportunity lifetime tracking

Key = canonical route. Each scan of a **new epoch** updates `first_seen`, `last_seen`, `epochs_seen`, best/last ROI;
routes absent from an epoch are closed with a lifetime. Aggregates by route length / category show which kinds of
opportunities persist long enough to execute.

## Resilience

* per-source failures are isolated: a scan succeeds if the primary source succeeds; secondary sources degrade
  confidence but don't abort.
* HTTP cache with TTL + stale-if-error; exponential backoff; `Retry-After` respected; per-host min interval.
* scans are idempotent per epoch; DB writes happen in one transaction per scan.
