"""Passive watcher for the PoE2 client log (``logs/Client.txt``).

The log says *when* you used the Currency Exchange (the exchange NPC's lines) and when a
player trade completed, but never *what* was traded: no item names, quantities or rates.
We use it for timing and "log this trade?" prompts only.

Privacy: only exchange-NPC lines and the two player-trade result lines are kept. Chat
(global/trade/party/guild/whispers/local) is never stored.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import GameLogConfig
from .storage.repository import Repository

log = logging.getLogger(__name__)

LINE_RE = re.compile(r"^(\d{4})/(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d) \d+ [0-9a-f]+ \[[A-Z]+ Client \d+\] (.*)$")
# "Speaker: text" with a plain speaker name (chat lines start with #, $, %, &, @ or a <guild> tag)
SPEAKER_RE = re.compile(r"^([A-Za-z][A-Za-z' .-]{0,39}): (.+)$")

EXCHANGE_POSTED = {
    "Alright, your order is registered.",
    "I'll post it right away.",
    "Let's see if there are any takers.",
    "I'll fill that in as soon as I can.",
}
EXCHANGE_FILLED = {
    "Sold it!",
    "Come check out what came in for you!",
}
SYSTEM_LINES = {
    ": Trade accepted.": "trade-accepted",
    ": Trade cancelled.": "trade-cancelled",
}


@dataclass
class GameEvent:
    at: float
    kind: str
    text: str


def parse_line(line: str, exchange_npcs: set[str]) -> GameEvent | None:
    """Return the event a log line represents, or None for anything else (including all chat)."""
    m = LINE_RE.match(line.rstrip("\r\n"))
    if not m:
        return None
    y, mo, d, h, mi, s, rest = m.groups()
    at = time.mktime((int(y), int(mo), int(d), int(h), int(mi), int(s), 0, 0, -1))  # log uses local time
    if rest in SYSTEM_LINES:
        return GameEvent(at, SYSTEM_LINES[rest], rest.lstrip(": "))
    sm = SPEAKER_RE.match(rest)
    if not sm:
        return None
    speaker, text = sm.groups()
    if text in EXCHANGE_FILLED:
        kind = "exchange-filled"
    elif text in EXCHANGE_POSTED:
        kind = "exchange-posted"
    elif speaker in exchange_npcs:
        kind = "exchange-other"   # the exchange NPC said something we have not classified yet
    else:
        return None               # could be a player in local chat: never keep it
    return GameEvent(at, kind, f"{speaker}: {text}")


def candidate_paths() -> list[Path]:
    home = Path.home()
    rel = Path("steamapps/common/Path of Exile 2/logs/Client.txt")
    steam_roots = [home / ".local/share/Steam", home / ".steam/steam",
                   home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    # extra Steam libraries listed in libraryfolders.vdf
    for root in list(steam_roots):
        vdf = root / "steamapps/libraryfolders.vdf"
        try:
            for p in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(errors="ignore")):
                steam_roots.append(Path(p))
        except OSError:
            pass
    out = [r / rel for r in steam_roots]
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
            if base:
                out += [Path(base) / "Grinding Gear Games/Path of Exile 2/logs/Client.txt",
                        Path(base) / "Steam" / rel]
    return out


def find_client_log(configured: str | None) -> Path | None:
    if configured:
        p = Path(configured).expanduser()
        return p if p.is_file() else None
    seen: set[Path] = set()
    for p in candidate_paths():
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp not in seen and rp.is_file():
            return rp
        seen.add(rp)
    return None


@dataclass
class WatcherStatus:
    enabled: bool = False
    path: str | None = None
    found: bool = False
    lines_read: int = 0
    events_stored: int = 0
    last_read_at: float | None = None
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class GameLogWatcher:
    def __init__(self, cfg: GameLogConfig, repo: Repository) -> None:
        self.cfg = cfg
        self.repo = repo
        self.npcs = set(cfg.exchange_npcs)
        self.status = WatcherStatus(enabled=cfg.enabled)
        self._pos = 0
        self._ino: int | None = None

    def _read_new(self, path: Path) -> list[GameEvent]:
        st = path.stat()
        if self._ino != st.st_ino or st.st_size < self._pos:      # first run, replaced or truncated
            self._pos = max(0, st.st_size - self.cfg.backfill_bytes) if self._ino is None else 0
            self._ino = st.st_ino
            skip_partial = self._pos > 0
        else:
            skip_partial = False
        if st.st_size == self._pos:
            return []
        with path.open("rb") as f:
            f.seek(self._pos)
            chunk = f.read(st.st_size - self._pos)
        last_nl = chunk.rfind(b"\n")
        if last_nl < 0:
            return []                                              # wait for the line to be completed
        self._pos += last_nl + 1
        lines = chunk[: last_nl + 1].decode("utf-8", errors="replace").splitlines()
        if skip_partial and lines:
            lines = lines[1:]
        self.status.lines_read += len(lines)
        return [e for e in (parse_line(l, self.npcs) for l in lines) if e]

    def poll_once(self) -> int:
        path = find_client_log(self.cfg.path)
        self.status.path = str(path) if path else self.cfg.path
        self.status.found = path is not None
        if not path:
            self.status.error = "Client.txt not found: set game_log.path in config.yaml"
            return 0
        events = self._read_new(path)
        n = self.repo.insert_game_events(events) if events else 0
        self.status.events_stored += n
        self.status.last_read_at = time.time()
        self.status.error = None
        return n

    async def run_forever(self) -> None:
        if not self.cfg.enabled:
            return
        while True:
            try:
                n = await asyncio.to_thread(self.poll_once)
                if n:
                    log.info("Game log: %d new exchange/trade events", n)
            except Exception as exc:  # never let the loop die
                self.status.error = str(exc)
                log.exception("Game log watcher error")
            await asyncio.sleep(max(1.0, self.cfg.poll_seconds))
