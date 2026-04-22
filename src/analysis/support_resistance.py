"""Pivot-based support and resistance level detection."""

import pandas as pd
import numpy as np

from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def find_pivot_highs(df: pd.DataFrame, lookback: int = 5) -> list[float]:
    """Find pivot high points in price data.

    A pivot high is a candle whose high is higher than the `lookback`
    candles on both sides.
    """
    highs = df["high"].values
    pivots = []

    for i in range(lookback, len(highs) - lookback):
        is_pivot = True
        for j in range(1, lookback + 1):
            if highs[i] <= highs[i - j] or highs[i] <= highs[i + j]:
                is_pivot = False
                break
        if is_pivot:
            pivots.append(highs[i])

    return pivots


def find_pivot_lows(df: pd.DataFrame, lookback: int = 5) -> list[float]:
    """Find pivot low points in price data."""
    lows = df["low"].values
    pivots = []

    for i in range(lookback, len(lows) - lookback):
        is_pivot = True
        for j in range(1, lookback + 1):
            if lows[i] >= lows[i - j] or lows[i] >= lows[i + j]:
                is_pivot = False
                break
        if is_pivot:
            pivots.append(lows[i])

    return pivots


def cluster_levels(levels: list[float], tolerance_pct: float = 0.002) -> list[float]:
    """Cluster nearby price levels together.

    Groups levels that are within `tolerance_pct` of each other
    and returns the average of each cluster.
    """
    if not levels:
        return []

    sorted_levels = sorted(levels)
    clusters = [[sorted_levels[0]]]

    for level in sorted_levels[1:]:
        cluster_avg = np.mean(clusters[-1])
        if abs(level - cluster_avg) / cluster_avg <= tolerance_pct:
            clusters[-1].append(level)
        else:
            clusters.append([level])

    return [round(np.mean(c), 5) for c in clusters]


def find_support_resistance(df: pd.DataFrame, lookback: int = 5,
                             tolerance_pct: float = 0.002) -> dict:
    """Find clustered support and resistance levels.

    Args:
        df: OHLCV DataFrame
        lookback: Number of candles on each side for pivot detection
        tolerance_pct: Percentage tolerance for clustering levels

    Returns:
        Dict with 'support' and 'resistance' lists, sorted by proximity to current price
    """
    if df is None or len(df) < lookback * 2 + 1:
        return {"support": [], "resistance": []}

    pivot_highs = find_pivot_highs(df, lookback)
    pivot_lows = find_pivot_lows(df, lookback)

    resistance_levels = cluster_levels(pivot_highs, tolerance_pct)
    support_levels = cluster_levels(pivot_lows, tolerance_pct)

    current_price = df["close"].iloc[-1]

    # Filter: support below current price, resistance above
    support = sorted([s for s in support_levels if s < current_price], reverse=True)
    resistance = sorted([r for r in resistance_levels if r > current_price])

    logger.debug("Found %d support, %d resistance levels for price %.5f",
                 len(support), len(resistance), current_price)

    return {
        "support": support[:5],       # Top 5 nearest support levels
        "resistance": resistance[:5],  # Top 5 nearest resistance levels
        "current_price": current_price,
    }


def nearest_support(levels: dict) -> float | None:
    """Get the nearest support level below current price."""
    supports = levels.get("support", [])
    return supports[0] if supports else None


def nearest_resistance(levels: dict) -> float | None:
    """Get the nearest resistance level above current price."""
    resistances = levels.get("resistance", [])
    return resistances[0] if resistances else None
