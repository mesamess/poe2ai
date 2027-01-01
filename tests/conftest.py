"""Shared fixtures: small synthetic markets with known answers (no network, no real market data)."""
from __future__ import annotations

import pytest

from arbitrage.config import DetectionConfig, ModelConfig
from arbitrage.sources.models import Currency, ExchangeSnapshot, PairObservation


def pair(a: str, b: str, vol_a: float, vol_b: float, value_ex: float = 1_000_000, hs_a: float = 1e9, hs_b: float = 1e9):
    return PairObservation(a, b, vol_a, vol_b, value_ex, highest_stock_a=hs_a, highest_stock_b=hs_b)


@pytest.fixture
def model() -> ModelConfig:
    # zero-cost model: lets tests check pure math first
    return ModelConfig(base_half_spread=0.0, liquidity_spread_k=0.0, impact_k=0.0, participation_cap=1.0,
                       stock_share_cap=1.0)


@pytest.fixture
def det() -> DetectionConfig:
    return DetectionConfig(anchors=["divine", "exalted", "chaos"], min_leg_value_ex=0, min_leg_units=1,
                           min_theoretical_edge=0.0, min_trade_value_ex=1, target_investment_div=1,
                           min_roi=0.01, high_confidence_threshold=0, min_epochs_for_high_confidence=1)


def snapshot(pairs: list[PairObservation]) -> ExchangeSnapshot:
    ids = {p.a for p in pairs} | {p.b for p in pairs}
    return ExchangeSnapshot("test", "L", 0, 0.0, pairs, {i: Currency(i, i.title()) for i in ids})


@pytest.fixture
def consistent_market() -> ExchangeSnapshot:
    """div=100 ex, chaos=10 ex, alch=1 ex — every pair priced consistently (no arbitrage)."""
    return snapshot([
        pair("divine", "exalted", 1_000, 100_000),
        pair("chaos", "exalted", 10_000, 100_000),
        pair("divine", "chaos", 1_000, 10_000),
        pair("alch", "exalted", 100_000, 100_000),
        pair("alch", "chaos", 100_000, 10_000),
        pair("alch", "divine", 100_000, 1_000),
    ])


@pytest.fixture
def mispriced_market() -> ExchangeSnapshot:
    """As consistent_market, but alch sells for 20% more Divine in the alch/divine pair (1.2 ex)."""
    return snapshot([
        pair("divine", "exalted", 1_000, 100_000),
        pair("chaos", "exalted", 10_000, 100_000),
        pair("divine", "chaos", 1_000, 10_000),
        pair("alch", "exalted", 100_000, 100_000),
        pair("alch", "chaos", 100_000, 10_000),
        pair("alch", "divine", 100_000, 1_200),
    ])
