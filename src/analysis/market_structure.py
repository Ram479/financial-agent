"""Market structure analysis — HH/HL/LH/LL, Break of Structure, Change of Character.

Defines trend direction through swing point sequences:
- Uptrend: Higher Highs (HH) + Higher Lows (HL)
- Downtrend: Lower Highs (LH) + Lower Lows (LL)
- Break of Structure (BoS): break in the direction of the trend (continuation)
- Change of Character (ChoCH): first break against the trend (reversal signal)
"""

import pandas as pd
import numpy as np

from src.utils.constants import SWING_LOOKBACK
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def find_swing_points(df: pd.DataFrame, lookback: int = SWING_LOOKBACK) -> list[dict]:
    """Identify all swing highs and lows in price data.

    Returns a list of dicts: {'type': 'high'/'low', 'price': float, 'index': int}
    sorted by index (chronological).
    """
    highs = df["high"].values
    lows = df["low"].values
    swings = []

    for i in range(lookback, len(highs) - lookback):
        # Check swing high
        is_high = True
        for j in range(1, lookback + 1):
            if highs[i] <= highs[i - j] or highs[i] <= highs[i + j]:
                is_high = False
                break
        if is_high:
            swings.append({"type": "high", "price": float(highs[i]), "index": i})

        # Check swing low
        is_low = True
        for j in range(1, lookback + 1):
            if lows[i] >= lows[i - j] or lows[i] >= lows[i + j]:
                is_low = False
                break
        if is_low:
            swings.append({"type": "low", "price": float(lows[i]), "index": i})

    swings.sort(key=lambda x: x["index"])
    return swings


def label_swing_points(swings: list[dict]) -> list[dict]:
    """Label each swing as HH, HL, LH, or LL relative to previous swing of same type.

    HH = Higher High, HL = Higher Low, LH = Lower High, LL = Lower Low.
    """
    last_high = None
    last_low = None

    for swing in swings:
        if swing["type"] == "high":
            if last_high is None:
                swing["label"] = "HH"  # First one, assume HH
            elif swing["price"] > last_high:
                swing["label"] = "HH"
            else:
                swing["label"] = "LH"
            last_high = swing["price"]
        else:  # low
            if last_low is None:
                swing["label"] = "HL"
            elif swing["price"] > last_low:
                swing["label"] = "HL"
            else:
                swing["label"] = "LL"
            last_low = swing["price"]

    return swings


def determine_structure(swings: list[dict]) -> dict:
    """Determine current market structure from labeled swing points.

    Returns:
        {
            'trend': 'BULLISH' / 'BEARISH' / 'NEUTRAL',
            'last_swing_high': float,
            'last_swing_low': float,
            'last_high_label': 'HH' or 'LH',
            'last_low_label': 'HL' or 'LL',
            'bos': bool,          # Break of structure detected
            'choch': bool,        # Change of character detected
            'swings': list,       # Recent labeled swings
        }
    """
    if len(swings) < 4:
        return {
            "trend": "NEUTRAL",
            "last_swing_high": 0.0,
            "last_swing_low": 0.0,
            "last_high_label": "",
            "last_low_label": "",
            "bos": False,
            "choch": False,
            "swings": swings,
        }

    # Get last swing high and low
    last_high = None
    last_low = None
    prev_high = None
    prev_low = None

    for swing in reversed(swings):
        if swing["type"] == "high":
            if last_high is None:
                last_high = swing
            elif prev_high is None:
                prev_high = swing
        else:
            if last_low is None:
                last_low = swing
            elif prev_low is None:
                prev_low = swing
        if all(x is not None for x in [last_high, last_low, prev_high, prev_low]):
            break

    if last_high is None or last_low is None:
        return {
            "trend": "NEUTRAL",
            "last_swing_high": 0.0,
            "last_swing_low": 0.0,
            "last_high_label": "",
            "last_low_label": "",
            "bos": False,
            "choch": False,
            "swings": swings[-8:],
        }

    high_label = last_high.get("label", "")
    low_label = last_low.get("label", "")

    # Determine trend
    if high_label == "HH" and low_label == "HL":
        trend = "BULLISH"
    elif high_label == "LH" and low_label == "LL":
        trend = "BEARISH"
    else:
        trend = "NEUTRAL"

    # Detect Break of Structure and Change of Character
    bos = False
    choch = False

    if prev_high and prev_low:
        if trend == "BULLISH":
            # BoS: new HH breaks above previous swing high
            if last_high["price"] > prev_high["price"] and high_label == "HH":
                bos = True
            # ChoCH: price breaks below previous swing low (first bearish break)
            if low_label == "LL":
                choch = True
                trend = "BEARISH"  # Trend has shifted
        elif trend == "BEARISH":
            # BoS: new LL breaks below previous swing low
            if last_low["price"] < prev_low["price"] and low_label == "LL":
                bos = True
            # ChoCH: price breaks above previous swing high
            if high_label == "HH":
                choch = True
                trend = "BULLISH"

    result = {
        "trend": trend,
        "last_swing_high": last_high["price"],
        "last_swing_low": last_low["price"],
        "last_high_label": high_label,
        "last_low_label": low_label,
        "bos": bos,
        "choch": choch,
        "swings": swings[-8:],
    }

    logger.debug(
        "Market structure: trend=%s, HH/LH=%s, HL/LL=%s, BoS=%s, ChoCH=%s",
        trend, high_label, low_label, bos, choch,
    )

    return result


def analyze_market_structure(df: pd.DataFrame, lookback: int = SWING_LOOKBACK) -> dict:
    """Full market structure analysis on a DataFrame.

    Returns complete structure analysis including trend, swing labels,
    BoS, and ChoCH detection.
    """
    if df is None or len(df) < lookback * 3:
        return {
            "trend": "NEUTRAL",
            "last_swing_high": 0.0,
            "last_swing_low": 0.0,
            "last_high_label": "",
            "last_low_label": "",
            "bos": False,
            "choch": False,
            "swings": [],
        }

    swings = find_swing_points(df, lookback)
    labeled = label_swing_points(swings)
    return determine_structure(labeled)
