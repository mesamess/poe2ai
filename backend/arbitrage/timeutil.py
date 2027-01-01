"""Time helpers."""
from __future__ import annotations

import re
import time
from datetime import UTC, datetime

_FRAC = re.compile(r"\.(\d+)")


def parse_ts(s: str) -> datetime:
    """Parse ISO-8601 timestamps with any number of fractional digits and a Z suffix."""
    s = s.strip().replace("Z", "+00:00")
    s = _FRAC.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), s, count=1)
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def now() -> float:
    return time.time()


def iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, UTC).isoformat()
