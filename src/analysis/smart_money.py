"""Smart Money Concepts — order blocks, fair value gaps, liquidity sweeps.

Identifies where institutional traders place large orders:
- Order Blocks: last opposing candle before a major move
- Fair Value Gaps (FVG): 3-candle gaps showing price inefficiency
- Liquidity Sweeps: stop hunts above/below swing points
"""

import pandas as pd
import numpy as np

from src.analysis.market_structure import find_swing_points
from src.utils.constants import SWING_LOOKBACK
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def find_order_blocks(df: pd.DataFrame, lookback: int = 20) -> dict:
    """Find bullish and bearish order blocks.

    A bullish OB is the last bearish candle before a strong bullish move.
    A bearish OB is the last bullish candle before a strong bearish move.

    Returns {'bullish': list of zones, 'bearish': list of zones}
    Each zone is {'top': price, 'bottom': price, 'index': int}
    """
    bullish_obs = []
    bearish_obs = []

    if df is None or len(df) < lookback:
        return {"bullish": [], "bearish": []}

    closes = df["close"].values
    opens = df["open"].values
    highs = df["high"].values
    lows = df["low"].values

    # Look for strong moves (candle range > 2x average range)
    ranges = highs - lows
    avg_range = np.mean(ranges[-lookback:])

    for i in range(lookback, len(df) - 1):
        curr_range = highs[i] - lows[i]

        # Strong bullish move
        if closes[i] > opens[i] and curr_range > avg_range * 1.5:
            # Look back for the last bearish candle before this move
            for j in range(i - 1, max(i - 5, 0), -1):
                if closes[j] < opens[j]:  # Bearish candle = bullish OB
                    bullish_obs.append({
                        "top": float(opens[j]),
                        "bottom": float(closes[j]),
                        "index": j,
                    })
                    break

        # Strong bearish move
        if closes[i] < opens[i] and curr_range > avg_range * 1.5:
            for j in range(i - 1, max(i - 5, 0), -1):
                if closes[j] > opens[j]:  # Bullish candle = bearish OB
                    bearish_obs.append({
                        "top": float(closes[j]),
                        "bottom": float(opens[j]),
                        "index": j,
                    })
                    break

    # Keep only recent and unmitigated (price hasn't returned to zone)
    current_price = float(closes[-1])
    bullish_obs = [
        ob for ob in bullish_obs[-5:]
        if ob["bottom"] < current_price  # Zone is below current price
    ]
    bearish_obs = [
        ob for ob in bearish_obs[-5:]
        if ob["top"] > current_price  # Zone is above current price
    ]

    return {"bullish": bullish_obs[-3:], "bearish": bearish_obs[-3:]}


def find_fair_value_gaps(df: pd.DataFrame) -> dict:
    """Find bullish and bearish Fair Value Gaps (FVG).

    Bullish FVG: candle[i-1].high < candle[i+1].low (gap up)
    Bearish FVG: candle[i-1].low > candle[i+1].high (gap down)

    Returns {'bullish': list of gaps, 'bearish': list of gaps}
    Each gap is {'top': price, 'bottom': price, 'index': int}
    """
    bullish_fvgs = []
    bearish_fvgs = []

    if df is None or len(df) < 3:
        return {"bullish": [], "bearish": []}

    highs = df["high"].values
    lows = df["low"].values
    current_price = float(df["close"].iloc[-1])

    for i in range(1, len(df) - 1):
        # Bullish FVG: gap between candle before and candle after
        if highs[i - 1] < lows[i + 1]:
            gap = {
                "top": float(lows[i + 1]),
                "bottom": float(highs[i - 1]),
                "index": i,
            }
            # Only keep unfilled gaps below current price (potential support)
            if gap["top"] < current_price:
                bullish_fvgs.append(gap)

        # Bearish FVG
        if lows[i - 1] > highs[i + 1]:
            gap = {
                "top": float(lows[i - 1]),
                "bottom": float(highs[i + 1]),
                "index": i,
            }
            if gap["bottom"] > current_price:
                bearish_fvgs.append(gap)

    return {"bullish": bullish_fvgs[-3:], "bearish": bearish_fvgs[-3:]}


def detect_liquidity_sweep(df: pd.DataFrame, lookback: int = SWING_LOOKBACK) -> dict:
    """Detect if price swept liquidity above/below swing points then reversed.

    A sweep occurs when price briefly pierces a swing high/low then closes
    back inside the range, trapping stop losses.

    Returns {'sweep_high': bool, 'sweep_low': bool}
    """
    result = {"sweep_high": False, "sweep_low": False}

    if df is None or len(df) < lookback * 2 + 3:
        return result

    swings = find_swing_points(df.iloc[:-2], lookback)  # Exclude last 2 bars
    if not swings:
        return result

    # Get recent swing high and low
    swing_highs = [s["price"] for s in swings if s["type"] == "high"]
    swing_lows = [s["price"] for s in swings if s["type"] == "low"]

    if not swing_highs or not swing_lows:
        return result

    recent_high = max(swing_highs[-3:]) if len(swing_highs) >= 3 else max(swing_highs)
    recent_low = min(swing_lows[-3:]) if len(swing_lows) >= 3 else min(swing_lows)

    # Check last 2 candles for a sweep
    last = df.iloc[-1]
    prev = df.iloc[-2]

    # Sweep high: wick above swing high but close below it
    if (prev["high"] > recent_high or last["high"] > recent_high) and last["close"] < recent_high:
        result["sweep_high"] = True
        logger.debug("Liquidity sweep above %.5f detected", recent_high)

    # Sweep low: wick below swing low but close above it
    if (prev["low"] < recent_low or last["low"] < recent_low) and last["close"] > recent_low:
        result["sweep_low"] = True
        logger.debug("Liquidity sweep below %.5f detected", recent_low)

    return result


def get_smart_money_score(df: pd.DataFrame, direction: str) -> float:
    """Get a composite Smart Money Concepts score.

    Checks order blocks, FVGs, and liquidity sweeps in the given direction.
    Returns 0.0 to 1.0.
    """
    if df is None or len(df) < 20:
        return 0.0

    score = 0.0
    current_price = float(df["close"].iloc[-1])

    # Order blocks
    obs = find_order_blocks(df)
    if direction == "BUY":
        for ob in obs["bullish"]:
            # Price near or at bullish OB
            if ob["bottom"] <= current_price <= ob["top"] * 1.005:
                score += 0.4
                break
    else:
        for ob in obs["bearish"]:
            if ob["bottom"] * 0.995 <= current_price <= ob["top"]:
                score += 0.4
                break

    # Fair Value Gaps
    fvgs = find_fair_value_gaps(df)
    if direction == "BUY":
        for fvg in fvgs["bullish"]:
            distance = abs(current_price - fvg["top"]) / current_price
            if distance < 0.005:
                score += 0.3
                break
    else:
        for fvg in fvgs["bearish"]:
            distance = abs(fvg["bottom"] - current_price) / current_price
            if distance < 0.005:
                score += 0.3
                break

    # Liquidity sweeps
    sweeps = detect_liquidity_sweep(df)
    if direction == "BUY" and sweeps["sweep_low"]:
        score += 0.3  # Swept lows then reversed = bullish
    elif direction == "SELL" and sweeps["sweep_high"]:
        score += 0.3  # Swept highs then reversed = bearish

    return min(score, 1.0)
