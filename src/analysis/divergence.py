"""RSI and MACD divergence detection for reversal confirmation.

Regular divergence signals trend exhaustion:
- Bullish: price makes lower low, but RSI/MACD makes higher low
- Bearish: price makes higher high, but RSI/MACD makes lower high

Hidden divergence signals trend continuation:
- Bullish: price makes higher low, but RSI makes lower low (trend continues up)
- Bearish: price makes lower high, but RSI makes higher high (trend continues down)
"""

import pandas as pd
import numpy as np

from src.utils.constants import SWING_LOOKBACK
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def _find_recent_swings(series: pd.Series, swing_type: str,
                         lookback: int = SWING_LOOKBACK,
                         max_bars_back: int = 50) -> list[tuple[int, float]]:
    """Find recent swing highs or lows in a series.

    Returns list of (index, value) tuples, most recent first.
    """
    values = series.values
    swings = []
    start = max(lookback, len(values) - max_bars_back)

    for i in range(len(values) - lookback - 1, start - 1, -1):
        is_swing = True
        for j in range(1, lookback + 1):
            if swing_type == "high":
                if values[i] <= values[i - j] or values[i] <= values[i + j]:
                    is_swing = False
                    break
            else:  # low
                if values[i] >= values[i - j] or values[i] >= values[i + j]:
                    is_swing = False
                    break
        if is_swing:
            swings.append((i, float(values[i])))
            if len(swings) >= 3:  # Only need last 3 swings
                break

    return swings


def detect_rsi_divergence(df: pd.DataFrame) -> dict:
    """Detect RSI divergence on the given DataFrame.

    Requires 'close' and 'rsi' columns.

    Returns:
        {
            'regular_bullish': bool,   # Price lower low, RSI higher low
            'regular_bearish': bool,   # Price higher high, RSI lower high
            'hidden_bullish': bool,    # Price higher low, RSI lower low
            'hidden_bearish': bool,    # Price lower high, RSI higher high
        }
    """
    result = {
        "regular_bullish": False,
        "regular_bearish": False,
        "hidden_bullish": False,
        "hidden_bearish": False,
    }

    if "rsi" not in df.columns or len(df) < 20:
        return result

    # Find swing lows in price and RSI
    price_lows = _find_recent_swings(df["close"], "low", lookback=3)
    rsi_lows = _find_recent_swings(df["rsi"].dropna(), "low", lookback=3)

    # Find swing highs in price and RSI
    price_highs = _find_recent_swings(df["close"], "high", lookback=3)
    rsi_highs = _find_recent_swings(df["rsi"].dropna(), "high", lookback=3)

    # Regular bullish: price lower low, RSI higher low
    if len(price_lows) >= 2 and len(rsi_lows) >= 2:
        if (price_lows[0][1] < price_lows[1][1] and
                rsi_lows[0][1] > rsi_lows[1][1]):
            result["regular_bullish"] = True
            logger.debug("Regular bullish divergence detected")

        # Hidden bullish: price higher low, RSI lower low
        if (price_lows[0][1] > price_lows[1][1] and
                rsi_lows[0][1] < rsi_lows[1][1]):
            result["hidden_bullish"] = True
            logger.debug("Hidden bullish divergence detected")

    # Regular bearish: price higher high, RSI lower high
    if len(price_highs) >= 2 and len(rsi_highs) >= 2:
        if (price_highs[0][1] > price_highs[1][1] and
                rsi_highs[0][1] < rsi_highs[1][1]):
            result["regular_bearish"] = True
            logger.debug("Regular bearish divergence detected")

        # Hidden bearish: price lower high, RSI higher high
        if (price_highs[0][1] < price_highs[1][1] and
                rsi_highs[0][1] > rsi_highs[1][1]):
            result["hidden_bearish"] = True
            logger.debug("Hidden bearish divergence detected")

    return result


def detect_macd_divergence(df: pd.DataFrame) -> dict:
    """Detect MACD histogram divergence.

    Same logic as RSI but uses MACD histogram values.
    """
    result = {
        "regular_bullish": False,
        "regular_bearish": False,
        "hidden_bullish": False,
        "hidden_bearish": False,
    }

    if "macd_hist" not in df.columns or len(df) < 30:
        return result

    price_lows = _find_recent_swings(df["close"], "low", lookback=3)
    macd_lows = _find_recent_swings(df["macd_hist"].dropna(), "low", lookback=3)
    price_highs = _find_recent_swings(df["close"], "high", lookback=3)
    macd_highs = _find_recent_swings(df["macd_hist"].dropna(), "high", lookback=3)

    if len(price_lows) >= 2 and len(macd_lows) >= 2:
        if price_lows[0][1] < price_lows[1][1] and macd_lows[0][1] > macd_lows[1][1]:
            result["regular_bullish"] = True
        if price_lows[0][1] > price_lows[1][1] and macd_lows[0][1] < macd_lows[1][1]:
            result["hidden_bullish"] = True

    if len(price_highs) >= 2 and len(macd_highs) >= 2:
        if price_highs[0][1] > price_highs[1][1] and macd_highs[0][1] < macd_highs[1][1]:
            result["regular_bearish"] = True
        if price_highs[0][1] < price_highs[1][1] and macd_highs[0][1] > macd_highs[1][1]:
            result["hidden_bearish"] = True

    return result


def get_divergence_score(df: pd.DataFrame, direction: str) -> float:
    """Get a composite divergence score for a given trade direction.

    Returns 0.0 to 1.0 — higher means stronger divergence confirmation.
    """
    rsi_div = detect_rsi_divergence(df)
    macd_div = detect_macd_divergence(df)

    score = 0.0

    if direction == "BUY":
        if rsi_div["regular_bullish"]:
            score += 0.5
        if macd_div["regular_bullish"]:
            score += 0.3
        if rsi_div["hidden_bullish"]:
            score += 0.3
        if macd_div["hidden_bullish"]:
            score += 0.2
    else:  # SELL
        if rsi_div["regular_bearish"]:
            score += 0.5
        if macd_div["regular_bearish"]:
            score += 0.3
        if rsi_div["hidden_bearish"]:
            score += 0.3
        if macd_div["hidden_bearish"]:
            score += 0.2

    return min(score, 1.0)
