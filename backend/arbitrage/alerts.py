"""Discord webhook alerts (optional: set alerts.discord_webhook_url)."""
from __future__ import annotations

import logging
import time

import httpx

from .config import AlertsConfig
from .storage.repository import Repository

log = logging.getLogger(__name__)


class Alerter:
    def __init__(self, cfg: AlertsConfig, repo: Repository) -> None:
        self.cfg = cfg
        self.repo = repo

    async def _post(self, content: str) -> bool:
        if not self.cfg.discord_webhook_url:
            return False
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.post(self.cfg.discord_webhook_url, json={"content": content[:1900]})
                if r.status_code >= 300:
                    log.warning("Discord webhook HTTP %s: %s", r.status_code, r.text[:200])
                    return False
                return True
        except httpx.HTTPError as exc:
            log.warning("Discord webhook failed: %s", exc)
            return False

    async def notify(self, kind: str, key: str, message: str, payload: dict | None = None) -> bool:
        since = time.time() - self.cfg.cooldown_minutes * 60
        if self.repo.recent_alert(kind, key, since):
            return False
        delivered = await self._post(message)
        self.repo.add_alert(kind, key, message, payload, delivered)
        return True

    async def opportunities(self, opps: list[dict], names: dict[str, str]) -> int:
        n = 0
        for o in opps:
            if (o["tier"] != "high_confidence" or o["confidence"] < self.cfg.min_confidence
                    or o["target_net_roi"] < self.cfg.min_roi or o["net_profit_div"] < self.cfg.min_profit_div):
                continue
            route = " → ".join(names.get(c, c) for c in o["route"])
            msg = (f"**PoE2 arbitrage** ({o['confidence']:.0f}% confidence)\n{route}\n"
                   f"Invest {o['invested_units']:.0f} {names.get(o['start'], o['start'])} "
                   f"→ est. net +{o['net_profit_div']:.2f} div ({o['net_roi'] * 100:.1f}% ROI), "
                   f"{o['n_steps']} trades, ~{o['minutes']:.0f} min. Estimates, not guaranteed fills.")
            if await self.notify("opportunity", o["key"], msg, {"key": o["key"]}):
                n += 1
        return n

    async def price_moves(self, movers: list[dict], names: dict[str, str]) -> int:
        n = 0
        for m in movers:
            if m["z"] is None or abs(m["z"]) < self.cfg.price_move_zscore:
                continue
            msg = (f"**Unusual move** {names.get(m['currency_id'], m['currency_id'])}: "
                   f"{m['last_change_pct']:+.1f}% in the last snapshot (z={m['z']:.1f}).")
            if await self.notify("price_move", m["currency_id"], msg, m):
                n += 1
        return n
