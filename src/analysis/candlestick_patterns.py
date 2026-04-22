"""Candlestick pattern detection — engulfing, pin bars, doji, morning/evening star.

These patterns are used as CONFIRMATION signals at key levels, never in isolation.
"""

import pandas as pd
import numpy as np

from src.utils.constants import PIN_BAR_WICK_RATIO, DOJI_BODY_RATIO, ENGULFING_MIN_BODY
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def detect_engulfing(df: pd.DataFrame) -> dict:
    """Detect bullish/bearish engulfing at the latest candle.

    Bullish engulfing: current candle completely engulfs previous bearish candle.
    Bearish engulfing: current candle completely engulfs previous bullish candle.

    Returns {'bullish': bool, 'bearish': bool}
    """
    if len(df) < 2:
        return {"bullish": False, "bearish": False}

    curr = df.iloc[-1]
    prev = df.iloc[-2]

    curr_body = abs(curr["close"] - curr["open"])
    prev_body = abs(prev["close"] - prev["open"])
    curr_range = curr["high"] - curr["low"]

    # Body must be significant portion of the range
    if curr_range == 0 or curr_body / curr_range < ENGULFING_MIN_BODY:
        return {"bullish": False, "bearish": False}

    # Bullish engulfing: prev was bearish, current is bullish and engulfs
    bullish = (
        prev["close"] < prev["open"] and  # Previous was bearish
        curr["close"] > curr["open"] and  # Current is bullish
        curr["close"] > prev["open"] and  # Current close > prev open
        curr["open"] <= prev["close"]     # Current open <= prev close
    )

    # Bearish engulfing: prev was bullish, current is bearish and engulfs
    bearish = (
        prev["close"] > prev["open"] and  # Previous was bullish
        curr["close"] < curr["open"] and  # Current is bearish
        curr["close"] < prev["open"] and  # Current close < prev open
        curr["open"] >= prev["close"]     # Current open >= prev close
    )

    return {"bullish": bool(bullish), "bearish": bool(bearish)}


def detect_pin_bar(df: pd.DataFrame) -> dict:
    """Detect bullish/bearish pin bars (hammers/shooting stars).

    Bullish pin bar: long lower wick (rejection of lower prices).
    Bearish pin bar: long upper wick (rejection of higher prices).

    Returns {'bullish': bool, 'bearish': bool}
    """
    if len(df) < 1:
        return {"bullish": False, "bearish": False}

    candle = df.iloc[-1]
    body = abs(candle["close"] - candle["open"])
    full_range = candle["high"] - candle["low"]

    if full_range == 0:
        return {"bullish": False, "bearish": False}

    upper_wick = candle["high"] - max(candle["close"], candle["open"])
    lower_wick = min(candle["close"], candle["open"]) - candle["low"]

    # Bullish pin bar: long lower wick, small upper wick
    bullish = (
        lower_wick >= body * PIN_BAR_WICK_RATIO and
        upper_wick < body * 0.5 and
        body > 0
    )

    # Bearish pin bar: long upper wick, small lower wick
    bearish = (
        upper_wick >= body * PIN_BAR_WICK_RATIO and
        lower_wick < body * 0.5 and
        body > 0
    )

    return {"bullish": bool(bullish), "bearish": bool(bearish)}


def detect_doji(df: pd.DataFrame) -> bool:
    """Detect doji pattern (indecision candle).

    Body is extremely small relative to the full range.
    """
    if len(df) < 1:
        return False

    candle = df.iloc[-1]
    body = abs(candle["close"] - candle["open"])
    full_range = candle["high"] - candle["low"]

    if full_range == 0:
        return False

    return (body / full_range) < DOJI_BODY_RATIO


def detect_morning_star(df: pd.DataFrame) -> bool:
    """Detect morning star (3-candle bullish reversal).

    1. Large bearish candle
    2. Small body candle (star) — gap down preferred
    3. Large bullish candle that closes above midpoint of candle 1
    """
    if len(df) < 3:
        return False

    c1 = df.iloc[-3]
    c2 = df.iloc[-2]
    c3 = df.iloc[-1]

    c1_body = abs(c1["close"] - c1["open"])
    c2_body = abs(c2["close"] - c2["open"])
    c3_body = abs(c3["close"] - c3["open"])
    c1_range = c1["high"] - c1["low"]

    if c1_range == 0:
        return False

    midpoint = (c1["open"] + c1["close"]) / 2

    return bool(
        c1["close"] < c1["open"] and          # Candle 1 bearish
        c1_body / c1_range > 0.5 and           # Candle 1 has significant body
        c2_body < c1_body * 0.4 and            # Candle 2 is small
        c3["close"] > c3["open"] and           # Candle 3 bullish
        c3["close"] > midpoint                 # Candle 3 closes above midpoint
    )


def detect_evening_star(df: pd.DataFrame) -> bool:
    """Detect evening star (3-candle bearish reversal).

    1. Large bullish candle
    2. Small body candle (star)
    3. Large bearish candle that closes below midpoint of candle 1
    """
    if len(df) < 3:
        return False

    c1 = df.iloc[-3]
    c2 = df.iloc[-2]
    c3 = df.iloc[-1]

    c1_body = abs(c1["close"] - c1["open"])
    c2_body = abs(c2["close"] - c2["open"])
    c3_body = abs(c3["close"] - c3["open"])
    c1_range = c1["high"] - c1["low"]

    if c1_range == 0:
        return False

    midpoint = (c1["open"] + c1["close"]) / 2

    return bool(
        c1["close"] > c1["open"] and           # Candle 1 bullish
        c1_body / c1_range > 0.5 and            # Candle 1 has significant body
        c2_body < c1_body * 0.4 and             # Candle 2 is small
        c3["close"] < c3["open"] and            # Candle 3 bearish
        c3["close"] < midpoint                  # Candle 3 closes below midpoint
    )


def detect_all_patterns(df: pd.DataFrame) -> dict:
    """Run all candlestick pattern detections.

    Returns a dict with pattern names and their bullish/bearish results,
    plus an overall score (-1 to 1).
    """
    if df is None or len(df) < 3:
        return {"patterns": [], "score": 0.0}

    patterns = []
    score = 0.0

    # Engulfing
    eng = detect_engulfing(df)
    if eng["bullish"]:
        patterns.append("Bullish Engulfing")
        score += 0.8
    elif eng["bearish"]:
        patterns.append("Bearish Engulfing")
        score -= 0.8

    # Pin bars
    pin = detect_pin_bar(df)
    if pin["bullish"]:
        patterns.append("Bullish Pin Bar")
        score += 0.6
    elif pin["bearish"]:
        patterns.append("Bearish Pin Bar")
        score -= 0.6

    # Doji
    if detect_doji(df):
        patterns.append("Doji (Indecision)")
        # Doji doesn't change score — needs context

    # Morning/Evening Star
    if detect_morning_star(df):
        patterns.append("Morning Star")
        score += 1.0
    elif detect_evening_star(df):
        patterns.append("Evening Star")
        score -= 1.0

    # Normalize score to -1..1
    if score > 0:
        score = min(score, 1.0)
    elif score < 0:
        score = max(score, -1.0)

    return {"patterns": patterns, "score": score}
