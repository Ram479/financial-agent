"""Fibonacci retracement and extension level detection.

Uses swing highs/lows to calculate key Fibonacci levels (38.2%, 50%, 61.8%, 78.6%)
for identifying high-probability reversal zones and take-profit targets.
"""

import pandas as pd
import numpy as np

from src.utils.constants import FIB_LEVELS, FIB_EXTENSIONS, FIB_GOLDEN_POCKET, SWING_LOOKBACK
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def find_swing_high(df: pd.DataFrame, lookback: int = SWING_LOOKBACK) -> tuple[float, int] | None:
    """Find the most recent significant swing high.

    Returns (price, index) or None.
    """
    highs = df["high"].values
    for i in range(len(highs) - lookback - 1, lookback - 1, -1):
        is_swing = True
        for j in range(1, lookback + 1):
            if highs[i] <= highs[i - j] or highs[i] <= highs[i + j]:
                is_swing = False
                break
        if is_swing:
            return float(highs[i]), i
    return None


def find_swing_low(df: pd.DataFrame, lookback: int = SWING_LOOKBACK) -> tuple[float, int] | None:
    """Find the most recent significant swing low.

    Returns (price, index) or None.
    """
    lows = df["low"].values
    for i in range(len(lows) - lookback - 1, lookback - 1, -1):
        is_swing = True
        for j in range(1, lookback + 1):
            if lows[i] >= lows[i - j] or lows[i] >= lows[i + j]:
                is_swing = False
                break
        if is_swing:
            return float(lows[i]), i
    return None


def calculate_retracement_levels(swing_high: float, swing_low: float,
                                  trend: str = "BULLISH") -> dict:
    """Calculate Fibonacci retracement levels between two swing points.

    In a bullish trend, retracements are measured from high to low (pullback zones).
    In a bearish trend, retracements are measured from low to high.

    Returns dict mapping level name to price.
    """
    diff = swing_high - swing_low
    levels = {}

    if trend == "BULLISH":
        # Pullback levels below the high
        for fib in FIB_LEVELS:
            price = swing_high - (diff * fib)
            levels[f"fib_{fib}"] = round(price, 5)
    else:
        # Pullback levels above the low
        for fib in FIB_LEVELS:
            price = swing_low + (diff * fib)
            levels[f"fib_{fib}"] = round(price, 5)

    levels["swing_high"] = swing_high
    levels["swing_low"] = swing_low

    return levels


def calculate_extension_levels(swing_high: float, swing_low: float,
                                trend: str = "BULLISH") -> dict:
    """Calculate Fibonacci extension levels for take-profit targets.

    Extensions project beyond the swing range.
    """
    diff = swing_high - swing_low
    levels = {}

    if trend == "BULLISH":
        for ext in FIB_EXTENSIONS:
            levels[f"ext_{ext}"] = round(swing_low + (diff * ext), 5)
    else:
        for ext in FIB_EXTENSIONS:
            levels[f"ext_{ext}"] = round(swing_high - (diff * ext), 5)

    return levels


def get_fibonacci_zones(df: pd.DataFrame) -> dict:
    """Get complete Fibonacci analysis for a price series.

    Returns retracement and extension levels, plus whether price
    is in the golden pocket (61.8%-78.6%).
    """
    if df is None or len(df) < SWING_LOOKBACK * 2 + 1:
        return {"retracements": {}, "extensions": {}, "in_golden_pocket": False}

    sh = find_swing_high(df)
    sl = find_swing_low(df)

    if sh is None or sl is None:
        return {"retracements": {}, "extensions": {}, "in_golden_pocket": False}

    swing_high, sh_idx = sh
    swing_low, sl_idx = sl
    current_price = float(df["close"].iloc[-1])

    # Determine trend by which swing came first
    if sh_idx < sl_idx:
        trend = "BEARISH"  # High came first, then low
    else:
        trend = "BULLISH"  # Low came first, then high

    retracements = calculate_retracement_levels(swing_high, swing_low, trend)
    extensions = calculate_extension_levels(swing_high, swing_low, trend)

    # Check if price is in the golden pocket
    diff = swing_high - swing_low
    if trend == "BULLISH":
        gp_top = swing_high - (diff * FIB_GOLDEN_POCKET[0])
        gp_bottom = swing_high - (diff * FIB_GOLDEN_POCKET[1])
    else:
        gp_bottom = swing_low + (diff * FIB_GOLDEN_POCKET[0])
        gp_top = swing_low + (diff * FIB_GOLDEN_POCKET[1])

    in_golden_pocket = gp_bottom <= current_price <= gp_top

    logger.debug(
        "Fibonacci: trend=%s, high=%.5f, low=%.5f, golden_pocket=%s, current=%.5f",
        trend, swing_high, swing_low, in_golden_pocket, current_price,
    )

    return {
        "retracements": retracements,
        "extensions": extensions,
        "in_golden_pocket": in_golden_pocket,
        "golden_pocket_range": (gp_bottom, gp_top),
        "trend": trend,
        "current_price": current_price,
    }
