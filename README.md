# PoE2 Arbitrage Intelligence

A local trading-intelligence platform for the **Path of Exile 2 Currency Exchange**. It pulls real market data, normalises
it, finds multi-step arbitrage and conversion routes, sizes them against real liquidity, scores how much to trust them,
tracks how long they last, and shows it all in a dashboard.

It tries to answer one question: *what is the best realistically executable trade right now, how much currency does it
need, what will it likely return, and how sure are we?*

> **Read first:** no public data source exposes an order book. Every rate is an hourly volume-weighted average of
> completed trades. Profits are estimates after a spread/impact/rounding model, never guaranteed fills. See
> [docs/RESEARCH.md](docs/RESEARCH.md).

**Hosted read-only dashboard:** https://mesamess.github.io/poe2ai/ refreshes hourly via GitHub Actions
(Overview, Opportunities, Market, Analytics, Journal). Its journal keeps your trades **in your browser only**
(localStorage: nothing is uploaded, no sync between devices; use *Export backup* / *Import backup*), priced from the hourly
`data/journal-market.json`. It can re-price a repeated route only while that route is listed. The route planner,
game-log watcher and on-demand scans only exist in the local app. **Custom chains ("My routes"):** in Opportunities and Journal (desktop and phone), *+ Custom chain* lets you pick
your own round trip; it is priced on the latest hourly data with the scanner's cost model (spread, impact, whole items,
gold) and can be saved, opened in Details or logged as a trade. Saved routes stay in that browser and go into journal
backups. On the hosted page the pricing runs in the browser (`frontend/src/routeModel.ts` on `data/route-graph.json`);
`tests/test_route_model.py` checks it gives the same numbers as the Python model. The hosted page counts visits anonymously with
[GoatCounter](https://www.goatcounter.com/) (no cookies, no personal data); the local app sends nothing.

## Quick start

```bash
./run.sh              # creates .venv, installs deps, builds the dashboard, serves http://127.0.0.1:8000
```

Requirements: Python ≥ 3.12 (uv recommended), Node ≥ 20 (only to build the dashboard once).

Other commands (run with `.venv/bin/python -m arbitrage …`):

| Command | What it does |
|---|---|
| `serve` | API + dashboard + background scanner (interval from config) |
| `scan [--force] [--top N]` | one scan, prints the ranked opportunities |
| `route chaos divine 500` | best conversion routes for an amount |
| `backfill --hours 168 --top 40` | import hourly price history from poe2scout for charts/analytics |
| `export --out site/data [--no-scan]` | scan if a new snapshot exists, then write the static JSON the hosted page reads |

Tests: `.venv/bin/python -m pytest`. API docs: `http://127.0.0.1:8000/docs`.
Frontend dev with hot reload: `cd frontend && npm run dev` (proxies `/api` to :8000).

### How the hosted page works

[`.github/workflows/pages.yml`](.github/workflows/pages.yml) runs at :17 and :47 every hour. It restores the SQLite history
from the Actions cache, runs `export` (with [`deploy/ci-config.yaml`](deploy/ci-config.yaml): 7-day retention, no game
log), builds the frontend with `npm run build:static` (static mode reads `data/*.json` instead of the API and does the
filtering in the browser, see `frontend/src/staticApi.ts`), and deploys to GitHub Pages. If the cache is ever evicted,
history starts over, so "seen in N snapshots" and confidence dip for a few hours. GitHub can start scheduled runs 5–30
minutes late.

## Configuration

Copy `config.example.yaml` to `config.yaml` (`run.sh` does this). Everything is configurable without code changes:
league (`auto` or a name), scan interval, liquidity thresholds, cost model, tiers, alert thresholds, Discord webhook, and the database
URL (SQLite by default; set a `postgresql+psycopg://…` URL and `pip install .[postgres]` for PostgreSQL).
Environment variables override the file: `ARB_SCANNER__INTERVAL_SECONDS=300`.

## What's in the dashboard

* **Overview**: league, snapshot freshness, counts, best risk-adjusted opportunity, aggregate potential, source health,
  structural quote-currency premiums, unusual moves, limitations.
* **Opportunities**: sortable and filterable table (route, start/end, investment, expected return, gross/net profit, ROI,
  theoretical edge, liquidity, confidence, persistence, steps, tier, status). Click a row for the full route: per-leg
  quantities, VWAP vs effective rates, spread, impact, change kept, time, gold fee, profit waterfall, profit-vs-size curve,
  confidence breakdown, flags, variants and history.
* **Market**: every currency with consensus value (Divine/Exalted), 1h/24h/7d change, volume, pair count, cross-pair
  dispersion, poe.ninja / poe2db values and discrepancy, plus a watchlist star. Click for price history with moving averages,
  poe.ninja pair history per quote currency, and every pair market ranked from cheapest to richest vs consensus.
* **Analytics**: volatility, liquidity, unusual-move and trend rankings, correlation heatmap, opportunity lifetime
  statistics, cross-source discrepancies, anomalous (excluded) pair markets.
* **Route planner**: best path from A to B for a given amount vs the direct pair (credible routes first).
* **Journal**: log real trades step by step (the **+** on any opportunity pre-fills the route; quantity boxes accept pasted in-game item text), keep trades *in progress* and finish them later, realized P&L incl. leftovers, your cost per step vs the model's assumption (with a suggested `base_half_spread` after 8+ steps), game-log activity feed, watchlist, alerts.
* **Game log watcher**: tails PoE2's `logs/Client.txt` (auto-detected) for Currency Exchange activity; fills in trade times and shows a "log it?" banner after an order fills. The log has no quantities, so those are typed. Chat lines are never stored. See [docs/TRADE_LOGGING.md](docs/TRADE_LOGGING.md).

## Gold fees

The Currency Exchange charges **gold** for each item you receive (e.g. 800 per Divine Orb, 360 per Greater Exalted Orb), paid when the order is placed and lost if you cancel it. The fee list comes from [poe2db's Currency Exchange page](https://poe2db.tw/us/Currency_Exchange) (refreshed daily; the last good copy is kept if it's unavailable), and every opportunity, step and planner route shows its total gold fee plus "gold per div of profit". Routes can be filtered by a gold ceiling.

Gold is not a tradable currency, so by default the fee is **reported, not subtracted** from profit. To make it count, set `model.gold_value_ex_per_1000` to what 1000 gold is worth to you in Exalted; it is then subtracted in every simulation (and so affects ranking and optimal size). The fee scales with quantity: checked in game on 2027-01-01, an order for 200 Medved's Saga showed 400,000 gold, i.e. poe2db's 2,000 per item received. That is the default `gold_fee_basis: per_unit_received` (`per_order` exists only in case GGG changes it).

## How opportunities are classified

| Tier | Meaning |
|---|---|
| **Theoretical** | Profitable at raw hourly average rates, but estimated spreads, lot sizes or capacity eliminate it. |
| **Potentially executable** | Still profitable after spread, market impact and whole-item rounding at some practical size. |
| **High confidence** | Executable, ≥ `min_roi` at the target size, confidence ≥ threshold, item-specific edge survives spreads, no hard flags, **and seen in ≥ 2 consecutive hourly snapshots**. |

Status badges: *profitable*, *marginal*, *risky* (low confidence or hard flags such as implausible ROI, rate jump or
contradiction), *stale*. Execution style: *take* (fill existing orders) or *flip* (the edge comes from a structural
quote-currency premium: post orders and wait).

## What the live data showed (2027-01-01)

* One market: poe.ninja, poe2scout and poe2db all read GGG's Currency Exchange digest. Cross-source gaps flag data
  quality issues; they are not arbitrage.
* Within the exchange, the same item often trades 10–50% apart in different pair markets (for example item/Chaos vs item/Divine).
  A naive scan flags about half of all triangles as >1% profitable, which is almost all bid/ask noise. After costs about 140
  distinct mispricing families remain "potentially executable"; none qualify as high confidence on a first snapshot by design.
* Items fetch about 17% less in **Exalted** than their consensus value, a structural premium. Routes built on it are marked *flip*.
* Some pair markets sit far from consensus (e.g. a 3-leg route claiming 5× value). They are excluded as anomalies and
  listed in Analytics.

## Project layout

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the data flow and algorithms and [docs/RESEARCH.md](docs/RESEARCH.md)
for the source investigation.

## Roadmap (prioritised by usefulness × data availability)

1. **Calibrate the cost model from the journal**: per-step realized cost is now recorded and a `base_half_spread` is suggested; next is fitting `liquidity_spread_k`/`impact_k` per pair size and applying it automatically.
2. **Backtesting** of the scanner over stored hourly snapshots: "if I had taken every high-confidence route, what would have happened next hour?" The data is already being stored.
3. **Official GGG Currency Exchange API** (`service:cxapi` OAuth scope) gives hourly `lowest_ratio` / `highest_ratio`, a real spread proxy. It needs an app registration with GGG; the source layer is pluggable.
4. **Portfolio tracking**: holdings valued at consensus with allocation over time (extends the journal).
5. **Trend strategies**: signals from moving-average crossovers and z-score reversion. The analytics exist, but edges are unproven.
6. **Item (unique/base) arbitrage**: poe2scout exposes unique prices, but execution is player-to-player via the trade site, whose
   API needs a logged-in session. Not automated here by design.
