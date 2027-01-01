"""Command line entry point.

  python -m arbitrage serve              # API + dashboard + background scanner
  python -m arbitrage scan [--force]     # one scan, print the best opportunities
  python -m arbitrage route chaos divine 500
  python -m arbitrage backfill [--hours 168] [--top 40]
  python -m arbitrage export --out site/data   # static JSON for the GitHub Pages dashboard
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys


def _fmt_opp(o: dict, names: dict[str, str]) -> str:
    route = " → ".join(names.get(c, c) for c in o["route"])
    return (f"[{o['tier']:<15}] {o['status']:<14} conf {o['confidence']:5.1f}  ROI {o['net_roi'] * 100:6.2f}%  "
            f"net {o['net_profit_div']:+8.3f} div  invest {o['invested_units']:.0f} {o['start']}  "
            f"(theo {o['theoretical_edge'] * 100:.1f}%)  {route}")


async def _scan(force: bool, top: int) -> int:
    from .context import build_context
    ctx = build_context()
    try:
        res = await ctx.scanner.scan(force=force)
        print(json.dumps(res, indent=2))
        st = ctx.scanner.state
        if st:
            names = {k: c.name for k, c in st.currencies.items()}
            print(f"\nLeague: {st.league} | epoch {st.epoch} | 1 div = {st.ex_per_div:.1f} ex | "
                  f"{len(st.consensus.values)} currencies | {st.n_cycles} cycles\n")
            for o in st.opportunities[:top]:
                print(_fmt_opp(o, names))
        return 0 if res["status"] in ("ok", "skipped") else 1
    finally:
        await ctx.http.aclose()


async def _route(frm: str, to: str, amount: float) -> int:
    from .context import build_context
    from .engine.routing import best_routes
    ctx = build_context()
    try:
        if not ctx.scanner.restore_from_db():
            await ctx.scanner.scan(force=True)
        st = ctx.scanner.state
        assert st is not None
        for r in best_routes(st.graph, frm, to, amount, st.consensus.values, ctx.cfg.model):
            vs = f"{r.vs_direct_pct:+.2f}% vs direct" if r.vs_direct_pct is not None else ""
            print(f"{' → '.join(r.path):<60} out {r.amount_out:.0f} {to}  eff {r.efficiency:.3f}  {vs}")
        return 0
    finally:
        await ctx.http.aclose()


async def _backfill(hours: int, top: int) -> int:
    from .backfill import backfill_history
    from .context import build_context
    ctx = build_context()
    try:
        n = await backfill_history(ctx, hours, top)
        print(f"Imported {n} history points")
        return 0
    finally:
        await ctx.http.aclose()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="poe2arb")
    sub = p.add_subparsers(dest="cmd", required=True)
    sv = sub.add_parser("serve")
    sv.add_argument("--host")
    sv.add_argument("--port", type=int)
    sc = sub.add_parser("scan")
    sc.add_argument("--force", action="store_true")
    sc.add_argument("--top", type=int, default=15)
    rt = sub.add_parser("route")
    rt.add_argument("frm")
    rt.add_argument("to")
    rt.add_argument("amount", type=float)
    bf = sub.add_parser("backfill")
    bf.add_argument("--hours", type=int, default=168)
    bf.add_argument("--top", type=int, default=40)
    ex = sub.add_parser("export")
    ex.add_argument("--out", required=True)
    ex.add_argument("--currency-details", type=int, default=80)
    ex.add_argument("--no-scan", action="store_true", help="export the stored state without fetching")
    a = p.parse_args(argv)

    if a.cmd == "serve":
        import uvicorn
        from .config import load_config
        cfg = load_config()
        uvicorn.run("arbitrage.api.app:create_app", factory=True, host=a.host or cfg.host, port=a.port or cfg.port,
                    log_level=cfg.log_level.lower())
        return 0
    if a.cmd == "scan":
        return asyncio.run(_scan(a.force, a.top))
    if a.cmd == "route":
        return asyncio.run(_route(a.frm, a.to, a.amount))
    if a.cmd == "backfill":
        return asyncio.run(_backfill(a.hours, a.top))
    if a.cmd == "export":
        from .export import export_static
        print(json.dumps(export_static(a.out, a.currency_details, scan=not a.no_scan), indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
