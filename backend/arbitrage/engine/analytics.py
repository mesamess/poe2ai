"""Time-series analytics: moving averages, volatility, trends, correlation, unusual moves."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

Series = list[tuple[float, float]]   # (unix ts, value) sorted ascending


def log_returns(values: list[float]) -> np.ndarray:
    v = np.asarray([x for x in values if x > 0], dtype=float)
    if len(v) < 2:
        return np.array([])
    return np.diff(np.log(v))


def moving_average(values: list[float], window: int) -> list[float | None]:
    out: list[float | None] = []
    s = 0.0
    for i, x in enumerate(values):
        s += x
        if i >= window:
            s -= values[i - window]
        out.append(s / window if i >= window - 1 else None)
    return out


def trend_slope(series: Series) -> float | None:
    """Least-squares slope of ln(value) per day (≈ daily % drift)."""
    pts = [(t, v) for t, v in series if v > 0]
    if len(pts) < 3:
        return None
    t = np.array([p[0] for p in pts]) / 86400.0
    y = np.log([p[1] for p in pts])
    t = t - t.mean()
    denom = float((t * t).sum())
    return float((t * (y - y.mean())).sum() / denom) if denom > 0 else None


@dataclass
class SeriesStats:
    currency_id: str
    n: int
    last: float | None
    change_pct: float | None          # first→last over the window
    volatility: float | None          # std of per-step log returns
    volatility_daily: float | None    # scaled to one day using the median step
    trend_short: float | None         # ln-slope per day over the last ~24h
    trend_long: float | None          # over the full window
    last_return_z: float | None       # z-score of the latest step vs trailing steps


def series_stats(cid: str, series: Series, short_window_s: float = 86400) -> SeriesStats:
    if not series:
        return SeriesStats(cid, 0, None, None, None, None, None, None, None)
    vals = [v for _, v in series]
    r = log_returns(vals)
    vol = float(r.std(ddof=1)) if len(r) > 2 else None
    steps = np.diff([t for t, _ in series]) if len(series) > 1 else np.array([])
    step = float(np.median(steps)) if len(steps) else None
    vol_daily = vol * math.sqrt(86400 / step) if vol is not None and step else None
    z = None
    if len(r) > 6:
        hist = r[:-1]
        sd = float(hist.std(ddof=1))
        z = float((r[-1] - hist.mean()) / sd) if sd > 0 else None
    t_last = series[-1][0]
    short = [(t, v) for t, v in series if t >= t_last - short_window_s]
    return SeriesStats(
        cid, len(series), vals[-1],
        (vals[-1] / vals[0] - 1) * 100 if vals[0] > 0 else None,
        vol, vol_daily, trend_slope(short), trend_slope(series), z,
    )


def correlation_matrix(series: dict[str, Series], min_points: int = 8) -> tuple[list[str], list[list[float | None]]]:
    """Pearson correlation of log returns on timestamps common to each pair of series."""
    maps = {cid: dict(s) for cid, s in series.items() if len(s) >= min_points}
    ids = sorted(maps)
    n = len(ids)
    mat: list[list[float | None]] = [[None] * n for _ in range(n)]
    for i in range(n):
        mat[i][i] = 1.0
        for j in range(i + 1, n):
            common = sorted(set(maps[ids[i]]) & set(maps[ids[j]]))
            if len(common) < min_points:
                continue
            a = log_returns([maps[ids[i]][t] for t in common])
            b = log_returns([maps[ids[j]][t] for t in common])
            if len(a) < 3 or a.std() == 0 or b.std() == 0:
                continue
            c = float(np.corrcoef(a, b)[0, 1])
            mat[i][j] = mat[j][i] = round(c, 3)
    return ids, mat
