"""Application configuration.

Loaded from (lowest → highest precedence):
  1. defaults in this file
  2. ``config.yaml`` (path overridable with ``ARB_CONFIG``)
  3. environment variables ``ARB_<SECTION>__<KEY>`` e.g. ``ARB_SCANNER__INTERVAL_SECONDS=300``

Nothing here is a market value: all numbers are model parameters / thresholds.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

ROOT_DIR = Path(__file__).resolve().parents[2]


class SourcesConfig(BaseModel):
    user_agent: str = "poe2-arbitrage-tool/0.1 (local personal trading analytics)"
    timeout_seconds: float = 20.0
    max_retries: int = 4
    backoff_base_seconds: float = 1.5
    poe2scout_base: str = "https://api.poe2scout.com"
    poe2scout_realm: str = "poe2"
    poeninja_base: str = "https://poe.ninja"
    poe2db_base: str = "https://poe2db.tw"
    # Minimum seconds between requests to the same host (politeness / rate limit).
    min_interval_seconds: dict[str, float] = Field(
        default_factory=lambda: {"api.poe2scout.com": 0.5, "poe.ninja": 0.5, "poe2db.tw": 1.5}
    )
    # Cache TTLs (seconds) per logical endpoint.
    cache_ttl: dict[str, int] = Field(
        default_factory=lambda: {
            "scout_pairs": 300,
            "scout_snapshot": 45,
            "scout_leagues": 3600,
            "scout_history": 1800,
            "ninja_overview": 600,
            "poe2db_gold_fees": 86400,
            "ninja_details": 1800,
            "ninja_leagues": 3600,
            "poe2db_page": 3600,
        }
    )
    poeninja_types: list[str] = Field(
        default_factory=lambda: [
            "Currency", "Fragments", "Runes", "Essences", "Ritual", "Breach", "Delirium", "Expedition",
            "SoulCores", "Idols", "UncutGems", "Abyss", "LineageSupportGems", "Verisium",
        ]
    )
    enable_poeninja: bool = True
    enable_poe2db: bool = True


class ModelConfig(BaseModel):
    """Execution-cost model parameters (see docs/ARCHITECTURE.md)."""

    base_half_spread: float = 0.01          # 1% per leg minimum assumed spread cost
    liquidity_spread_k: float = 0.01        # extra half-spread scale for thin pairs
    reference_volume_ex: float = 100_000.0  # pair volume (ex/hour) at which liquidity term == k
    max_half_spread: float = 0.15
    poe2db_range_alpha: float = 0.35        # fraction of poe2db daily (high-low)/mid used as spread floor
    impact_k: float = 0.08                  # sqrt market-impact coefficient (≈ hourly volatility scale)
    participation_cap: float = 0.05         # max share of a pair's hourly traded value we assume we can take
    stock_share_cap: float = 0.25           # max share of the largest observed stock on the book
    fill_participation: float = 0.10        # share of flow captured when waiting for fills (time estimate)
    ui_minutes_per_leg: float = 1.5         # manual handling time per exchange
    # Currency Exchange gold fee (from poe2db's Currency Exchange list). Gold is not a tradable currency, so by
    # default the fee is reported, not subtracted. Set gold_value_ex_per_1000 > 0 to price gold and subtract it.
    gold_fee_basis: Literal["per_unit_received", "per_order"] = "per_unit_received"
    gold_value_ex_per_1000: float = 0.0


class DetectionConfig(BaseModel):
    anchors: list[str] = Field(default_factory=lambda: ["divine", "exalted", "chaos"])
    max_cycle_length: int = 4
    min_theoretical_edge: float = 0.003
    min_leg_value_ex: float = 2_000.0       # min hourly traded value of a leg (Exalted)
    min_leg_units: int = 20                 # min units traded on each side of a leg
    max_edge_residual: float = 0.5          # |ln(pair rate / consensus rate)| above this ⇒ anomaly, not tradable
    max_cycles_evaluated: int = 20_000
    min_roi: float = 0.02                   # 2% net ROI for high-confidence tier
    min_trade_value_ex: float = 50.0        # smallest trade worth doing
    target_investment_div: float = 10.0     # "typical" trade size used for headline numbers
    high_confidence_threshold: float = 65.0
    min_epochs_for_high_confidence: int = 2   # must be seen in ≥ N distinct hourly snapshots
    suspicious_roi: float = 0.25
    stale_after_minutes: float = 120.0     # after the end of the hourly window
    enrich_top_n: int = 15
    keep_top_n: int = 300
    report_theoretical_top_n: int = 200


class ScannerConfig(BaseModel):
    enabled: bool = True
    interval_seconds: int = 600             # idle poll interval while no new snapshot is due
    fast_poll_seconds: int = 90             # poll interval once the next hourly snapshot is due
    fast_poll_start_minutes: float = 3.0    # start fast polling this long after the hourly window ends
    run_on_startup: bool = True
    history_retention_days: int = 45


class AlertsConfig(BaseModel):
    discord_webhook_url: str | None = None
    min_confidence: float = 70.0
    min_roi: float = 0.03
    min_profit_div: float = 0.5
    price_move_zscore: float = 4.0
    cooldown_minutes: int = 120


class GameLogConfig(BaseModel):
    enabled: bool = True
    path: str | None = None                # None = auto-detect the Steam / standalone install
    poll_seconds: float = 2.0
    backfill_bytes: int = 2_000_000        # on startup, also read this much of the existing log
    exchange_npcs: list[str] = Field(default_factory=lambda: ["Ange"])
    suggest_gap_minutes: float = 20.0      # events closer than this belong to the same trading session


class AppConfig(BaseModel):
    league: str = "auto"
    database_url: str = f"sqlite:///{ROOT_DIR / 'data' / 'arbitrage.db'}"
    cache_dir: str = str(ROOT_DIR / "data" / "cache")
    log_level: str = "INFO"
    log_file: str | None = str(ROOT_DIR / "data" / "arbitrage.log")
    host: str = "127.0.0.1"
    port: int = 8000
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    model: ModelConfig = Field(default_factory=ModelConfig)
    detection: DetectionConfig = Field(default_factory=DetectionConfig)
    scanner: ScannerConfig = Field(default_factory=ScannerConfig)
    alerts: AlertsConfig = Field(default_factory=AlertsConfig)
    game_log: GameLogConfig = Field(default_factory=GameLogConfig)


def _deep_set(d: dict[str, Any], path: list[str], value: Any) -> None:
    for key in path[:-1]:
        d = d.setdefault(key, {})
    d[path[-1]] = yaml.safe_load(value) if isinstance(value, str) else value


def load_config(path: str | os.PathLike[str] | None = None) -> AppConfig:
    cfg_path = Path(path or os.environ.get("ARB_CONFIG") or ROOT_DIR / "config.yaml")
    data: dict[str, Any] = {}
    if cfg_path.exists():
        data = yaml.safe_load(cfg_path.read_text()) or {}
    for key, value in os.environ.items():
        if not key.startswith("ARB_") or key == "ARB_CONFIG":
            continue
        parts = [p.lower() for p in key[4:].split("__")]
        _deep_set(data, parts, value)
    return AppConfig.model_validate(data)
