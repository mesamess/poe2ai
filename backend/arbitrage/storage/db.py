"""Database schema (SQLAlchemy Core) — SQLite by default, any SQLAlchemy URL (PostgreSQL) works."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON, Boolean, Column, Float, ForeignKey, Index, Integer, MetaData, String, Table, Text, UniqueConstraint,
    create_engine, event, inspect, text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.schema import CreateTable

metadata = MetaData()

currencies = Table(
    "currencies", metadata,
    Column("id", String(128), primary_key=True),
    Column("name", String(256), nullable=False),
    Column("category", String(64), default=""),
    Column("icon", Text),
    Column("scout_item_id", Integer),
)

snapshots = Table(
    "snapshots", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("league", String(128), nullable=False),
    Column("source", String(32), nullable=False),
    Column("epoch", Integer, nullable=False),
    Column("fetched_at", Float, nullable=False),
    Column("n_pairs", Integer, default=0),
    Column("total_volume_ex", Float),
    Column("market_cap_ex", Float),
    UniqueConstraint("league", "source", "epoch", name="uq_snapshot"),
)

pair_obs = Table(
    "pair_obs", metadata,
    Column("snapshot_id", Integer, ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False),
    Column("a", String(128), nullable=False),
    Column("b", String(128), nullable=False),
    Column("vol_a", Float, nullable=False),
    Column("vol_b", Float, nullable=False),
    Column("value_ex", Float, nullable=False),
    Column("hs_a", Float), Column("hs_b", Float),
    Column("sv_a", Float), Column("sv_b", Float),
    Index("ix_pair_obs_snapshot", "snapshot_id"),
    Index("ix_pair_obs_pair", "a", "b"),
)

valuations = Table(
    "valuations", metadata,
    Column("snapshot_id", Integer, ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False),
    Column("currency_id", String(128), nullable=False),
    Column("source", String(32), nullable=False),
    Column("value_ex", Float, nullable=False),
    Column("value_div", Float, nullable=False),
    Column("volume_ex", Float),
    Column("n_pairs", Integer),
    Column("dispersion", Float),
    Index("ix_val_snap", "snapshot_id"),
    Index("ix_val_cur", "currency_id", "source"),
)

scans = Table(
    "scans", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("league", String(128), nullable=False),
    Column("started_at", Float, nullable=False),
    Column("finished_at", Float),
    Column("status", String(16), nullable=False),     # running / ok / skipped / error
    Column("snapshot_id", Integer, ForeignKey("snapshots.id", ondelete="SET NULL")),
    Column("epoch", Integer),
    Column("n_currencies", Integer), Column("n_pairs", Integer),
    Column("n_cycles", Integer), Column("n_opportunities", Integer),
    Column("sources", JSON),
    Column("message", Text),
)

opportunities = Table(
    "opportunities", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("scan_id", Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False),
    Column("key", String(512), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("tier", String(32), nullable=False),
    Column("status", String(16), nullable=False),
    Column("start", String(128), nullable=False),
    Column("n_steps", Integer, nullable=False),
    Column("theoretical_edge", Float),
    Column("net_roi", Float),
    Column("net_profit_div", Float),
    Column("confidence", Float),
    Column("liquidity_score", Float),
    Column("data", JSON, nullable=False),
    Index("ix_opp_scan", "scan_id"),
    Index("ix_opp_key", "key"),
)

tracking = Table(
    "opportunity_tracking", metadata,               # one row per continuous lifetime of a route
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("key", String(512), nullable=False, index=True),
    Column("league", String(128), nullable=False),
    Column("kind", String(32)),
    Column("n_steps", Integer),
    Column("categories", String(256)),
    Column("first_seen_at", Float, nullable=False),
    Column("last_seen_at", Float, nullable=False),
    Column("first_epoch", Integer), Column("last_epoch", Integer),
    Column("epochs_seen", Integer, default=1),
    Column("best_roi", Float), Column("last_roi", Float),
    Column("best_tier", String(32)),
    Column("active", Boolean, default=True),
    Column("closed_at", Float),
)

alerts = Table(
    "alerts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", Float, nullable=False),
    Column("kind", String(32), nullable=False),
    Column("key", String(512)),
    Column("message", Text, nullable=False),
    Column("delivered", Boolean, default=False),
    Column("payload", JSON),
)

watchlist = Table(
    "watchlist", metadata,
    Column("currency_id", String(128), primary_key=True),
    Column("note", Text),
    Column("added_at", Float, nullable=False),
)

trades = Table(
    "trades", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", Float, nullable=False),
    Column("league", String(128)),
    Column("opportunity_key", String(512)),
    Column("description", Text),
    Column("currency", String(128), nullable=False),     # currency P&L is measured in
    Column("amount_in", Float),                           # null while the first step isn't done
    Column("amount_out", Float),                          # null while the trade is open
    Column("expected_out", Float),
    Column("duration_minutes", Float),
    Column("notes", Text),
    Column("status", String(16), default="closed"),       # open (still executing) | closed
    Column("started_at", Float),
    Column("finished_at", Float),
    Column("snapshot_epoch", Integer),                     # market snapshot the expectations were taken from
    Column("route", JSON),                                 # planned route (currency ids), if logged from an opportunity
    Column("leftover_ex", Float),                          # intermediate currency left over, valued at consensus
    Column("paused_at", Float),                            # set while a trade in progress is paused
    Column("paused_seconds", Float),                       # total paused time, left out of the duration
)

trade_legs = Table(
    "trade_legs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("trade_id", Integer, ForeignKey("trades.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("idx", Integer, nullable=False),
    Column("give_currency", String(128), nullable=False),
    Column("give_qty", Float),                             # null = step not done yet
    Column("get_currency", String(128), nullable=False),
    Column("get_qty", Float),
    Column("market_rate", Float),                          # hourly VWAP (get per give) when logged
    Column("model_rate", Float),                           # model's effective rate at the logged size
    Column("model_half_spread", Float),
    Column("model_impact", Float),
    Column("expected_get_qty", Float),                     # what the opportunity plan said, if any
)

gold_fees = Table(
    "gold_fees", metadata,
    Column("currency_id", String(128), primary_key=True),
    Column("gold", Float, nullable=False),          # Currency Exchange gold fee per unit received
    Column("updated_at", Float, nullable=False),
)

game_events = Table(
    "game_events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("at", Float, nullable=False, index=True),       # unix time (log lines are local time)
    Column("kind", String(32), nullable=False),            # exchange-posted | exchange-filled | exchange-other | trade-accepted | trade-cancelled
    Column("text", Text, nullable=False),                  # the matched system/NPC line (never chat)
    Column("trade_id", Integer),                           # linked journal trade, if any
    UniqueConstraint("at", "text", name="uq_game_event"),
)

# columns added after the first release; added to existing databases by _migrate()
_ADDED_COLUMNS = {
    "trades": ["status", "started_at", "finished_at", "snapshot_epoch", "route", "leftover_ex", "paused_at", "paused_seconds"],
}


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    else:
        engine = create_engine(url, pool_pre_ping=True)
    metadata.create_all(engine)
    _migrate(engine)
    return engine


def _migrate(engine: Engine) -> None:
    """Add columns introduced after a table was first created (create_all never alters tables)."""
    insp = inspect(engine)
    _relax_not_null(engine, insp, "trades", ["amount_in", "amount_out"])
    insp = inspect(engine)
    with engine.begin() as conn:
        for tname, cols in _ADDED_COLUMNS.items():
            have = {c["name"] for c in insp.get_columns(tname)}
            table = metadata.tables[tname]
            for cname in cols:
                if cname not in have:
                    col = table.c[cname]
                    conn.execute(text(f'ALTER TABLE {tname} ADD COLUMN {cname} {col.type.compile(engine.dialect)}'))


def _relax_not_null(engine: Engine, insp: Any, tname: str, cols: list[str]) -> None:
    """Drop NOT NULL from columns that became optional. SQLite can't alter a column, so rebuild the table."""
    strict = [c["name"] for c in insp.get_columns(tname) if c["name"] in cols and not c["nullable"]]
    if not strict:
        return
    if engine.dialect.name != "sqlite":
        with engine.begin() as conn:
            for c in strict:
                conn.execute(text(f"ALTER TABLE {tname} ALTER COLUMN {c} DROP NOT NULL"))
        return
    old_cols = [c["name"] for c in insp.get_columns(tname)]
    table = metadata.tables[tname]
    keep = ", ".join(c for c in old_cols if c in table.c)
    ddl = str(CreateTable(table).compile(engine)).replace(f"CREATE TABLE {tname}", f"CREATE TABLE {tname}__new", 1)
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")          # must be set outside a transaction
        conn.commit()
        try:
            with conn.begin():
                conn.exec_driver_sql(ddl)
                conn.exec_driver_sql(f"INSERT INTO {tname}__new ({keep}) SELECT {keep} FROM {tname}")
                conn.exec_driver_sql(f"DROP TABLE {tname}")
                conn.exec_driver_sql(f"ALTER TABLE {tname}__new RENAME TO {tname}")
        finally:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.commit()
