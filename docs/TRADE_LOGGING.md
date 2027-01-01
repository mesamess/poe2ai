# Trade logging: what can be automated

Research done 2027-01-01 against the local PoE2 install, GGG's developer docs and the
Currency Exchange (CX) data we already ingest.

## Options evaluated

| Option | What it gives | Verdict |
|---|---|---|
| **GGG API** (`pathofexile.com/developer/docs`) | No endpoint returns *your own* CX orders or completed trades. The only CX endpoint is the public hourly aggregate we already use. Account stash endpoints are PoE1-only, and new app registrations are currently closed. | Not possible today |
| **Game log** (`<PoE2>/logs/Client.txt`) | Timestamped lines from the exchange NPC: order posted (`Alright, your order is registered.`, `I'll post it right away.`, …), order filled (`Sold it!`, `Come check out what came in for you!`). **No item names, no quantities, no rates.** Player trades only log `: Trade accepted.` / `: Trade cancelled.`. | **Use it** for timing and prompts: it tells us *when* you traded, not *what* |
| **Clipboard** (Ctrl+C on an item in game) | The game copies item text, including the name and `Stack Size: N/M`. | **Use it** as an input shortcut: paste into a quantity box to fill currency + amount |
| **Screenshot OCR** | Could read the CX order panel. Needs an OCR engine (Tesseract isn't installed, and adding it on an atomic Fedora system means layering or a toolbox), screen capture on Wayland needs portal approval each time, and game fonts on textured backgrounds OCR poorly. We also have no sample of the order panel to check what it shows. | Deferred: revisit with a real screenshot of the order panel |
| **Memory reading / packet sniffing** | Would give exact fills. | Rejected: against GGG's terms of use, account risk |

Reading `Client.txt` is passive and is what many community tools already do. The watcher only
keeps exchange-NPC lines and player-trade results; **chat lines are never stored**.

## What was built

1. **"+" on every opportunity** (table row and detail drawer) opens a dialog prefilled with the
   route. For each step you type what you gave and what you received. The model's expected
   quantities are shown as placeholders, never copied into the actual fields automatically.
   Quantity boxes also accept pasted in-game item text.
2. **Per-step comparison**: each logged step stores the market rate (hourly VWAP) and the
   model's effective rate *at your trade size* from the snapshot live at logging time. The journal
   then shows your realized cost per step versus what the model assumed; that is the
   calibration signal for `model.base_half_spread` / `liquidity_spread_k` / `impact_k`.
3. **Open trades**: save after the first step and finish later (flips can take hours).
4. **Game-log watcher**: tails `Client.txt`, records exchange events, shows them in the Journal,
   fills the trade's start/end time from the events, and shows a "log it?" banner after a fill.

## Known limits

- The NPC phrases were learned from one log; unknown phrasings are kept as `exchange-other`.
- Log timestamps are local time without a time zone; the app assumes it runs on the same machine.
- Leftovers (change) in intermediate currencies are valued at the current consensus value.
