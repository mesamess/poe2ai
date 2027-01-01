"""Normalised, source-independent market data structures."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Currency:
    id: str                 # GGG trade id, shared by all sources (e.g. "divine")
    name: str
    category: str = ""
    icon: str | None = None


@dataclass(frozen=True)
class PairObservation:
    """One Currency-Exchange pair market over one snapshot period.

    ``vol_a`` / ``vol_b`` are units of each currency that changed hands; their ratio is the pair VWAP.
    Values are in Exalted Orbs as reported by the source.
    """

    a: str
    b: str
    vol_a: float
    vol_b: float
    value_traded_ex: float
    stock_value_a_ex: float = 0.0
    stock_value_b_ex: float = 0.0
    highest_stock_a: float = 0.0
    highest_stock_b: float = 0.0

    @property
    def has_volume(self) -> bool:
        return self.vol_a > 0 and self.vol_b > 0

    def rate(self, frm: str, to: str) -> float:
        """VWAP: units of ``to`` per unit of ``frm``."""
        if frm == self.a and to == self.b:
            return self.vol_b / self.vol_a
        if frm == self.b and to == self.a:
            return self.vol_a / self.vol_b
        raise KeyError((frm, to))

    def volume_of(self, cid: str) -> float:
        return self.vol_a if cid == self.a else self.vol_b

    def highest_stock_of(self, cid: str) -> float:
        return self.highest_stock_a if cid == self.a else self.highest_stock_b


@dataclass
class ExchangeSnapshot:
    """A single, internally consistent snapshot of all pair markets (one source, one epoch)."""

    source: str
    league: str
    epoch: int                       # unix seconds of the snapshot period
    fetched_at: float
    pairs: list[PairObservation]
    currencies: dict[str, Currency]
    total_volume_ex: float | None = None
    market_cap_ex: float | None = None
    from_cache: bool = False


@dataclass
class Valuation:
    """A currency valuation from one source, normalised to Exalted (and Divine)."""

    currency_id: str
    source: str
    value_ex: float
    value_div: float
    volume: float | None = None          # source-specific volume indicator
    change_7d_pct: float | None = None
    sparkline: list[float] | None = None
    fetched_at: float = 0.0
    extra: dict = field(default_factory=dict)


@dataclass
class PairRateRef:
    """An independent observation of a pair rate (for cross-source confirmation)."""

    frm: str
    to: str
    rate: float              # units of ``to`` per unit of ``frm``
    source: str
    volume: float | None = None
    history: list[tuple[str, float]] | None = None   # (iso date, rate)


@dataclass
class Candle:
    date: str
    open: float
    close: float
    low: float
    high: float

    @property
    def range_frac(self) -> float:
        mid = (self.high + self.low) / 2
        return (self.high - self.low) / mid if mid > 0 else 0.0
