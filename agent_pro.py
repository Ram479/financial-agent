"""
PRO TRADING SIGNAL AGENT v7 — $50M Strategist Upgrade
=====================================================
Day-trading strategist: hold for hours to a full day. No scalping.

v7 NEW:
  + FVG ENTRIES          - Fair Value Gap detection on H1 for institutional entries
  + RISK-BASED LOT SIZING - $50-60 max risk per trade (was fixed 0.01 lot)
  + INDICATOR RATINGS    - 10 indicators rated 1-10 each, overall /100
  + TRADE MANAGEMENT     - SL trail, partial TP (33% at 1R/2R/3R), duration est
  + EXTREME PRICE FILTER - Block BUY at range highs, SELL at range lows
  + TRENDING NEWS        - RSS feeds from MarketWatch/ForexLive, keyword matching
  + 1-MINUTE SCAN        - Was 5 minutes, now every 60 seconds
  + MIN $100 TP1         - TP1 scaled to ensure minimum $100 profit target

Preserved from v6:
  1. HTF TREND FILTER     - H1/H4 set direction, LTF = timing only
  2. HTF EXHAUSTION       - OS bottom / OB top blocks all entries
  3. CORRELATION GROUPS   - Metals/Crypto/Oil cross-check
  4. TF WEIGHTING         - M30 4x > M1
  5. MOMENTUM CONFIRM     - MACD + EMA9 reclaim
  6. SESSION AWARENESS    - LDN/NY overlap best, Asian avoid
  7. CHOP FILTER          - Tight BB + flat RSI = ranging
  8. EXHAUSTION VETO      - Cross-TF RSI extremes block entries
  9. ENTRY QUALITY GRADE  - A/B/C grade
  10. MACRO/NEWS          - Econ calendar + event risk

Press Ctrl+C to stop.
"""

import time
import sys
import os
import io
import json
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import MetaTrader5 as mt5
import pandas as pd
import pandas_ta as ta

# ── Config ──
SYMBOLS = ["XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL"]
INTERVAL = 180          # 1 minute scan (was 300)
CANDLE_COUNT = 300

# Risk parameters — $50M strategist risk management
MAX_RISK_DOLLARS = 55.0     # max $50-60 loss per trade (midpoint)
MIN_PROFIT_DOLLARS = 100.0  # minimum acceptable profit target

# Correlation groups: leader first, follower second
CORR_GROUPS = {
    "METALS": {"leader": "XAUUSD", "follower": "XAGUSD"},
    "CRYPTO": {"leader": "BTCUSD", "follower": "ETHUSD"},
    "OIL":    {"leader": "UKOIL",  "follower": "USOIL"},
}

# TF weights — higher TFs carry more conviction
TF_WEIGHTS = {"M1": 1.0, "M5": 2.0, "M15": 3.0, "M30": 4.0}

# Per-symbol trading profiles — realistic levels based on H1 ATR
# NOTE: pip_value_001lot is calculated LIVE from MT5 contract size (see get_pip_value)
SYMBOL_PROFILES = {
    "XAGUSD": {
        "typical_session_range": (3.0, 6.0),  # silver moves $3-6 per session
        "min_sl_distance": 1.30,        # never tighter than $1.30 SL
        "min_tp1_distance": 1.50,       # never tighter than $1.50 TP1
        "sl_atr_mult": 1.5,             # H1 ATR multipliers
        "tp1_atr_mult": 2.0,
        "tp2_atr_mult": 3.0,
        "tp3_atr_mult": 4.5,
        "rev_sl_mult": 1.2,             # tighter for reversal entries
        "rev_tp_mults": (1.5, 2.5, 3.5),
    },
    "XAUUSD": {
        "typical_session_range": (20.0, 45.0),
        "min_sl_distance": 8.0,
        "min_tp1_distance": 10.0,
        "sl_atr_mult": 1.5,
        "tp1_atr_mult": 2.0,
        "tp2_atr_mult": 3.0,
        "tp3_atr_mult": 4.5,
        "rev_sl_mult": 1.2,
        "rev_tp_mults": (1.5, 2.5, 3.5),
    },
    "BTCUSD": {
        "typical_session_range": (1500.0, 4000.0),
        "min_sl_distance": 500.0,
        "min_tp1_distance": 600.0,
        "sl_atr_mult": 1.5,
        "tp1_atr_mult": 2.0,
        "tp2_atr_mult": 3.0,
        "tp3_atr_mult": 4.5,
        "rev_sl_mult": 1.2,
        "rev_tp_mults": (1.5, 2.5, 3.5),
    },
    "ETHUSD": {
        "typical_session_range": (80.0, 250.0),
        "min_sl_distance": 30.0,
        "min_tp1_distance": 40.0,
        "sl_atr_mult": 1.5,
        "tp1_atr_mult": 2.0,
        "tp2_atr_mult": 3.0,
        "tp3_atr_mult": 4.5,
        "rev_sl_mult": 1.2,
        "rev_tp_mults": (1.5, 2.5, 3.5),
    },
    "UKOIL": {
        "typical_session_range": (1.0, 3.0),
        "min_sl_distance": 0.50,
        "min_tp1_distance": 0.60,
        "sl_atr_mult": 1.5,
        "tp1_atr_mult": 2.0,
        "tp2_atr_mult": 3.0,
        "tp3_atr_mult": 4.5,
        "rev_sl_mult": 1.2,
        "rev_tp_mults": (1.5, 2.5, 3.5),
    },
    "USOIL": {
        "typical_session_range": (1.0, 3.0),
        "min_sl_distance": 0.50,
        "min_tp1_distance": 0.60,
        "sl_atr_mult": 1.5,
        "tp1_atr_mult": 2.0,
        "tp2_atr_mult": 3.0,
        "tp3_atr_mult": 4.5,
        "rev_sl_mult": 1.2,
        "rev_tp_mults": (1.5, 2.5, 3.5),
    },
}

_DEFAULT_PROFILE = {
    "typical_session_range": (5.0, 15.0),
    "min_sl_distance": 1.0,
    "min_tp1_distance": 1.5,
    "sl_atr_mult": 1.5,
    "tp1_atr_mult": 2.0,
    "tp2_atr_mult": 3.0,
    "tp3_atr_mult": 4.5,
    "rev_sl_mult": 1.2,
    "rev_tp_mults": (1.5, 2.5, 3.5),
}

# Cache for pip values queried from MT5 (populated once per session)
_pip_value_cache = {}


def get_pip_value(sym):
    """Get dollar P&L per $1 price move at 0.01 lot — queried LIVE from MT5.

    Uses mt5.symbol_info().trade_contract_size which is the lot size in units
    (e.g. Gold=100 oz, Silver=5000 oz, BTC=1 coin, Oil=varies by broker).
    Formula: pip_value = contract_size * 0.01 (for 0.01 lot)
    """
    if sym in _pip_value_cache:
        return _pip_value_cache[sym]

    try:
        info = mt5.symbol_info(sym)
        if info is not None and info.trade_contract_size > 0:
            pv = info.trade_contract_size * 0.01
            _pip_value_cache[sym] = pv
            return pv
    except Exception:
        pass

    # Fallback: $1/pt (conservative guess, will be overwritten on next successful query)
    return 1.0

def detect_fvg(sym, tf_val, lookback=50):
    """Detect Fair Value Gaps on a given timeframe.

    Bullish FVG: candle[i-1].high < candle[i+1].low (gap up — unfilled support)
    Bearish FVG: candle[i-1].low > candle[i+1].high (gap down — unfilled resistance)

    Returns dict with bullish/bearish FVG lists, nearest gaps, and proximity flag.
    """
    empty = {"bullish": [], "bearish": [], "nearest_bull": None, "nearest_bear": None, "at_fvg": False}
    rates = mt5.copy_rates_from_pos(sym, tf_val, 0, lookback + 2)
    if rates is None or len(rates) < 3:
        return empty

    df = pd.DataFrame(rates)
    highs = df["high"].values
    lows = df["low"].values
    current_price = float(df["close"].iloc[-1])

    bullish_fvgs = []
    bearish_fvgs = []

    for i in range(1, len(df) - 1):
        # Bullish FVG: gap between candle before and candle after
        if highs[i - 1] < lows[i + 1]:
            gap = {
                "top": float(lows[i + 1]),
                "bottom": float(highs[i - 1]),
                "mid": float((lows[i + 1] + highs[i - 1]) / 2),
                "index": i,
            }
            # Keep unfilled gaps below current price (potential support)
            if gap["top"] < current_price:
                bullish_fvgs.append(gap)

        # Bearish FVG
        if lows[i - 1] > highs[i + 1]:
            gap = {
                "top": float(lows[i - 1]),
                "bottom": float(highs[i + 1]),
                "mid": float((lows[i - 1] + highs[i + 1]) / 2),
                "index": i,
            }
            if gap["bottom"] > current_price:
                bearish_fvgs.append(gap)

    # Keep most recent 5
    bullish_fvgs = bullish_fvgs[-5:]
    bearish_fvgs = bearish_fvgs[-5:]

    # Find nearest FVG to current price
    nearest_bull = None
    if bullish_fvgs:
        nearest_bull = min(bullish_fvgs, key=lambda g: abs(current_price - g["top"]))
    nearest_bear = None
    if bearish_fvgs:
        nearest_bear = min(bearish_fvgs, key=lambda g: abs(g["bottom"] - current_price))

    # Check if price is at/near an FVG (within 0.3%)
    at_fvg = False
    threshold = current_price * 0.003
    if nearest_bull and abs(current_price - nearest_bull["top"]) < threshold:
        at_fvg = True
    if nearest_bear and abs(nearest_bear["bottom"] - current_price) < threshold:
        at_fvg = True

    return {
        "bullish": bullish_fvgs,
        "bearish": bearish_fvgs,
        "nearest_bull": nearest_bull,
        "nearest_bear": nearest_bear,
        "at_fvg": at_fvg,
    }


def detect_extreme_price(sym):
    """Check if price is at extreme high/low using H4 data.

    Returns: (status, detail_string)
    - status: 'EXTREME_HIGH', 'EXTREME_LOW', or 'NORMAL'
    """
    rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H4, 0, 200)
    if rates is None or len(rates) < 52:
        return "NORMAL", ""

    df = pd.DataFrame(rates)
    df["rsi"] = ta.rsi(df["close"], length=14)

    closes = df["close"].values
    current = float(closes[-1])
    highs = df["high"].values
    lows = df["low"].values

    # Percentile position in recent range (last 200 bars)
    price_min = float(lows.min())
    price_max = float(highs.max())
    if price_max <= price_min:
        return "NORMAL", ""

    percentile = (current - price_min) / (price_max - price_min) * 100

    # Bollinger Band position
    bb_df = ta.bbands(df["close"], length=20, std=2)
    bb_pos = 50.0
    if bb_df is not None:
        bbl_cols = [c for c in bb_df.columns if c.startswith("BBL")]
        bbu_cols = [c for c in bb_df.columns if c.startswith("BBU")]
        if bbl_cols and bbu_cols:
            bb_lo = float(bb_df[bbl_cols[0]].iloc[-1])
            bb_hi = float(bb_df[bbu_cols[0]].iloc[-1])
            if bb_hi > bb_lo:
                bb_pos = (current - bb_lo) / (bb_hi - bb_lo) * 100

    rsi_val = float(df["rsi"].iloc[-1]) if pd.notna(df["rsi"].iloc[-1]) else 50

    # 52-period high/low proximity
    high_52 = float(highs[-52:].max())
    low_52 = float(lows[-52:].min())

    # EXTREME HIGH: percentile > 95 OR (RSI > 80 on H4 AND BB > 95%) OR at 52-period high
    if percentile > 95 or (rsi_val > 80 and bb_pos > 95) or (current >= high_52 * 0.999):
        detail = f"H4 percentile:{percentile:.0f}% RSI:{rsi_val:.0f} BB:{bb_pos:.0f}% near52H:{current >= high_52 * 0.999}"
        return "EXTREME_HIGH", detail

    # EXTREME LOW: percentile < 5 OR (RSI < 20 on H4 AND BB < 5%) OR at 52-period low
    if percentile < 5 or (rsi_val < 20 and bb_pos < 5) or (current <= low_52 * 1.001):
        detail = f"H4 percentile:{percentile:.0f}% RSI:{rsi_val:.0f} BB:{bb_pos:.0f}% near52L:{current <= low_52 * 1.001}"
        return "EXTREME_LOW", detail

    return "NORMAL", ""


def rate_indicators(r, direction, fvg_data, session_name, event_risk):
    """Rate each indicator 1-10 for the given direction.

    Returns dict with per-indicator ratings, overall score, grade, and labels.
    """
    ratings = {}
    labels = {}
    is_buy = direction == "BUY"

    # 1. Trend (EMA alignment)
    ema9, ema21, ema50, sma200 = r["ema9"], r["ema21"], r["ema50"], r["sma200"]
    close = r["close"]
    if is_buy:
        if ema9 > ema21 > ema50 and sma200 > 0 and close > sma200:
            ratings["trend"] = 10; labels["trend"] = "EMA 9>21>50, above SMA200"
        elif ema9 > ema21 > ema50:
            ratings["trend"] = 8; labels["trend"] = "EMA 9>21>50"
        elif ema9 > ema21:
            ratings["trend"] = 6; labels["trend"] = "EMA9>21 only"
        elif ema9 < ema21 < ema50:
            ratings["trend"] = 1; labels["trend"] = "EMA 9<21<50 — counter-trend"
        else:
            ratings["trend"] = 4; labels["trend"] = "EMAs mixed"
    else:
        if ema9 < ema21 < ema50 and sma200 > 0 and close < sma200:
            ratings["trend"] = 10; labels["trend"] = "EMA 9<21<50, below SMA200"
        elif ema9 < ema21 < ema50:
            ratings["trend"] = 8; labels["trend"] = "EMA 9<21<50"
        elif ema9 < ema21:
            ratings["trend"] = 6; labels["trend"] = "EMA9<21 only"
        elif ema9 > ema21 > ema50:
            ratings["trend"] = 1; labels["trend"] = "EMA 9>21>50 — counter-trend"
        else:
            ratings["trend"] = 4; labels["trend"] = "EMAs mixed"

    # 2. Momentum (MACD)
    mh, mhp = r["macd_h"], r["macd_h_prev"]
    if is_buy:
        if mh > 0 and mh > mhp:
            ratings["momentum"] = 10; labels["momentum"] = "MACD bullish, histogram rising"
        elif mh > 0:
            ratings["momentum"] = 7; labels["momentum"] = "MACD bullish, fading"
        elif mh < 0 and mh > mhp:
            ratings["momentum"] = 5; labels["momentum"] = "MACD bearish but recovering"
        elif mh < 0 and mh < mhp:
            ratings["momentum"] = 1; labels["momentum"] = "MACD bearish, falling"
        else:
            ratings["momentum"] = 5; labels["momentum"] = "MACD flat"
    else:
        if mh < 0 and mh < mhp:
            ratings["momentum"] = 10; labels["momentum"] = "MACD bearish, histogram falling"
        elif mh < 0:
            ratings["momentum"] = 7; labels["momentum"] = "MACD bearish, recovering"
        elif mh > 0 and mh < mhp:
            ratings["momentum"] = 5; labels["momentum"] = "MACD bullish but fading"
        elif mh > 0 and mh > mhp:
            ratings["momentum"] = 1; labels["momentum"] = "MACD bullish, rising"
        else:
            ratings["momentum"] = 5; labels["momentum"] = "MACD flat"

    # 3. RSI
    rsi = r["rsi"]
    if is_buy:
        if 40 <= rsi <= 60:
            ratings["rsi"] = 10; labels["rsi"] = f"{rsi:.0f} — healthy, room to run"
        elif 30 <= rsi < 40:
            ratings["rsi"] = 7; labels["rsi"] = f"{rsi:.0f} — oversold, risky entry"
        elif rsi < 30:
            ratings["rsi"] = 5; labels["rsi"] = f"{rsi:.0f} — deep OS, reversal play"
        elif 60 < rsi <= 70:
            ratings["rsi"] = 5; labels["rsi"] = f"{rsi:.0f} — getting stretched"
        else:
            ratings["rsi"] = 1; labels["rsi"] = f"{rsi:.0f} — overbought, bad BUY"
    else:
        if 40 <= rsi <= 60:
            ratings["rsi"] = 10; labels["rsi"] = f"{rsi:.0f} — healthy, room to fall"
        elif 60 < rsi <= 70:
            ratings["rsi"] = 7; labels["rsi"] = f"{rsi:.0f} — overbought, risky entry"
        elif rsi > 70:
            ratings["rsi"] = 5; labels["rsi"] = f"{rsi:.0f} — deep OB, reversal play"
        elif 30 <= rsi < 40:
            ratings["rsi"] = 5; labels["rsi"] = f"{rsi:.0f} — getting oversold"
        else:
            ratings["rsi"] = 1; labels["rsi"] = f"{rsi:.0f} — oversold, bad SELL"

    # 4. Bollinger Bands
    bb_pos = r.get("bb_pos", 0.5)
    if is_buy:
        if bb_pos < 0.15:
            ratings["bollinger"] = 10; labels["bollinger"] = "Near lower band — value entry"
        elif bb_pos < 0.35:
            ratings["bollinger"] = 8; labels["bollinger"] = "Lower half — decent entry"
        elif 0.35 <= bb_pos <= 0.65:
            ratings["bollinger"] = 5; labels["bollinger"] = "Mid-band, neutral"
        elif bb_pos > 0.92:
            ratings["bollinger"] = 1; labels["bollinger"] = "At upper extreme — bad BUY"
        else:
            ratings["bollinger"] = 3; labels["bollinger"] = "Upper half — stretched"
    else:
        if bb_pos > 0.85:
            ratings["bollinger"] = 10; labels["bollinger"] = "Near upper band — value entry"
        elif bb_pos > 0.65:
            ratings["bollinger"] = 8; labels["bollinger"] = "Upper half — decent entry"
        elif 0.35 <= bb_pos <= 0.65:
            ratings["bollinger"] = 5; labels["bollinger"] = "Mid-band, neutral"
        elif bb_pos < 0.08:
            ratings["bollinger"] = 1; labels["bollinger"] = "At lower extreme — bad SELL"
        else:
            ratings["bollinger"] = 3; labels["bollinger"] = "Lower half — stretched"

    # 5. StochRSI
    stk = r["stk"]
    if is_buy:
        if stk < 20:
            ratings["stochrsi"] = 10; labels["stochrsi"] = f"{stk:.0f} — oversold, ideal entry"
        elif stk < 40:
            ratings["stochrsi"] = 7; labels["stochrsi"] = f"{stk:.0f} — turning up"
        elif 40 <= stk <= 60:
            ratings["stochrsi"] = 5; labels["stochrsi"] = f"{stk:.0f} — neutral"
        elif stk > 80:
            ratings["stochrsi"] = 1; labels["stochrsi"] = f"{stk:.0f} — overbought"
        else:
            ratings["stochrsi"] = 3; labels["stochrsi"] = f"{stk:.0f} — upper range"
    else:
        if stk > 80:
            ratings["stochrsi"] = 10; labels["stochrsi"] = f"{stk:.0f} — overbought, ideal entry"
        elif stk > 60:
            ratings["stochrsi"] = 7; labels["stochrsi"] = f"{stk:.0f} — turning down"
        elif 40 <= stk <= 60:
            ratings["stochrsi"] = 5; labels["stochrsi"] = f"{stk:.0f} — neutral"
        elif stk < 20:
            ratings["stochrsi"] = 1; labels["stochrsi"] = f"{stk:.0f} — oversold"
        else:
            ratings["stochrsi"] = 3; labels["stochrsi"] = f"{stk:.0f} — lower range"

    # 6. Volume
    vol, vol_avg = r["vol"], r["vol_avg"]
    candle_green = r["close"] > r["open"]
    if vol_avg > 0:
        vol_ratio = vol / vol_avg
        if vol_ratio > 1.5 and ((is_buy and candle_green) or (not is_buy and not candle_green)):
            ratings["volume"] = 10; labels["volume"] = f"{vol_ratio:.1f}x avg, confirming"
        elif vol_ratio > 1.5:
            ratings["volume"] = 4; labels["volume"] = f"{vol_ratio:.1f}x avg, opposing candle"
        elif vol_ratio > 1.0:
            ratings["volume"] = 6; labels["volume"] = f"{vol_ratio:.1f}x avg, moderate"
        elif vol_ratio > 0.5:
            ratings["volume"] = 4; labels["volume"] = f"{vol_ratio:.1f}x avg, below average"
        else:
            ratings["volume"] = 2; labels["volume"] = f"{vol_ratio:.1f}x avg, very low"
    else:
        ratings["volume"] = 5; labels["volume"] = "No volume data"

    # 7. Candle pattern
    candle = r.get("candle", "")
    if is_buy:
        if candle in ("Hammer", "Marubozu(B)"):
            ratings["candle"] = 9; labels["candle"] = f"{candle} — bullish reversal"
        elif candle == "Doji":
            ratings["candle"] = 5; labels["candle"] = "Doji — indecision"
        elif candle in ("ShootStar", "Marubozu(S)"):
            ratings["candle"] = 1; labels["candle"] = f"{candle} — bearish pattern"
        else:
            body = abs(r["close"] - r["open"])
            rng = r["high"] - r["low"]
            if rng > 0 and body / rng > 0.6 and candle_green:
                ratings["candle"] = 7; labels["candle"] = "Strong bullish body"
            elif candle_green:
                ratings["candle"] = 6; labels["candle"] = "Bullish body, no pattern"
            else:
                ratings["candle"] = 4; labels["candle"] = "Bearish body"
    else:
        if candle in ("ShootStar", "Marubozu(S)"):
            ratings["candle"] = 9; labels["candle"] = f"{candle} — bearish reversal"
        elif candle == "Doji":
            ratings["candle"] = 5; labels["candle"] = "Doji — indecision"
        elif candle in ("Hammer", "Marubozu(B)"):
            ratings["candle"] = 1; labels["candle"] = f"{candle} — bullish pattern"
        else:
            body = abs(r["close"] - r["open"])
            rng = r["high"] - r["low"]
            if rng > 0 and body / rng > 0.6 and not candle_green:
                ratings["candle"] = 7; labels["candle"] = "Strong bearish body"
            elif not candle_green:
                ratings["candle"] = 6; labels["candle"] = "Bearish body, no pattern"
            else:
                ratings["candle"] = 4; labels["candle"] = "Bullish body"

    # 8. Fair Value Gap
    if fvg_data.get("at_fvg"):
        ratings["fvg"] = 10; labels["fvg"] = "Price at FVG — institutional entry"
    elif (is_buy and fvg_data.get("nearest_bull")) or (not is_buy and fvg_data.get("nearest_bear")):
        gap = fvg_data["nearest_bull"] if is_buy else fvg_data["nearest_bear"]
        d = digits_for("")  # default
        ratings["fvg"] = 6; labels["fvg"] = f"FVG nearby ({gap['bottom']:.2f}-{gap['top']:.2f})"
    else:
        ratings["fvg"] = 2; labels["fvg"] = "No FVG detected"

    # 9. Session
    session_scores = {
        "LDN_NY_OVERLAP": (10, "London-NY overlap — best session"),
        "LONDON_OPEN": (8, "London open — high volatility"),
        "LONDON": (7, "London session"),
        "NEW_YORK": (6, "New York session"),
        "ASIAN": (3, "Asian session — low volatility"),
        "OFF_HOURS": (2, "Off-hours — avoid"),
    }
    s_score, s_label = session_scores.get(session_name, (5, session_name))
    ratings["session"] = s_score; labels["session"] = s_label

    # 10. News/Macro
    if event_risk == "CLEAR":
        ratings["news"] = 8; labels["news"] = "Clear, no imminent events"
    elif event_risk == "MEDIUM_RISK":
        ratings["news"] = 4; labels["news"] = "Medium risk — upcoming event"
    elif event_risk == "HIGH_RISK":
        ratings["news"] = 1; labels["news"] = "HIGH risk — event imminent!"
    else:
        ratings["news"] = 6; labels["news"] = "Unknown risk level"

    # Overall
    overall = sum(ratings.values())  # out of 100
    if overall >= 75:
        grade = "A"
    elif overall >= 55:
        grade = "B"
    else:
        grade = "C"

    return {
        "ratings": ratings,
        "overall": overall,
        "grade": grade,
        "labels": labels,
    }


def compute_lot_size(sym, entry_price, sl_price, max_risk=MAX_RISK_DOLLARS):
    """Calculate lot size for max $50-60 risk per trade.

    Uses MT5's order_calc_profit() for accuracy (from position_sizer.py pattern).
    Rounds DOWN to volume_step so risk never exceeds limit.

    Returns: (lot_size, actual_risk_dollars, warning_msg_or_empty)
    """
    info = mt5.symbol_info(sym)
    if info is None:
        return 0.01, 0.0, "Symbol info unavailable"

    vol_min = info.volume_min
    vol_max = info.volume_max
    vol_step = info.volume_step
    if vol_step <= 0:
        vol_step = 0.01

    price_risk = abs(entry_price - sl_price)
    if price_risk == 0:
        return vol_min, 0.0, "SL equals entry"

    # Use MT5 to calculate actual loss for a reference lot (0.01)
    ref_lot = 0.01
    ref_loss = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, sym, ref_lot, entry_price, sl_price)

    if ref_loss is None or ref_loss == 0:
        # Fallback: manual calculation using contract size
        contract_size = info.trade_contract_size
        loss_per_ref = price_risk * contract_size * ref_lot
        if loss_per_ref <= 0:
            return vol_min, 0.0, "Cannot calculate risk"
    else:
        loss_per_ref = abs(ref_loss)

    if loss_per_ref <= 0:
        return vol_min, 0.0, "Zero reference loss"

    # Scale from reference lot
    raw_lot = (max_risk / loss_per_ref) * ref_lot

    # Round DOWN to volume_step (never round up — risk must stay under limit)
    lot = int(raw_lot / vol_step) * vol_step

    # Clamp to [volume_min, volume_max]
    lot = max(vol_min, min(lot, vol_max))
    lot = round(lot, 2)

    # Verify actual risk at final lot
    warning = ""
    verify_loss = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, sym, lot, entry_price, sl_price)
    if verify_loss is not None:
        actual_risk = abs(verify_loss)
    else:
        actual_risk = loss_per_ref * (lot / ref_lot)

    if lot <= vol_min and actual_risk > max_risk:
        warning = f"!! MIN LOT — risk ${actual_risk:.0f} exceeds ${max_risk:.0f} target !!"

    return lot, actual_risk, warning


def estimate_trade_duration(h1_atr, sl_dist, tp1_dist, tp2_dist, tp3_dist):
    """Estimate how long to hold based on H1 ATR velocity.

    If H1 ATR = X, price moves ~X per hour on average.
    TP distance / ATR = approximate hours to target.

    Returns: dict with tp1_hours, tp2_hours, tp3_hours, hold_label
    """
    if h1_atr <= 0:
        return {"tp1_hours": 0, "tp2_hours": 0, "tp3_hours": 0, "hold_label": "Unknown"}

    tp1_hours = max(1.0, min(48.0, tp1_dist / h1_atr))
    tp2_hours = max(2.0, min(48.0, tp2_dist / h1_atr))
    tp3_hours = max(4.0, min(72.0, tp3_dist / h1_atr))

    def fmt_hours(h):
        if h < 2:
            return f"~{h:.0f}-{h+1:.0f} hrs"
        elif h < 12:
            lo = max(1, int(h * 0.7))
            hi = int(h * 1.3)
            return f"~{lo}-{hi} hrs"
        elif h < 48:
            lo_d = h / 24
            hi_d = min(lo_d * 1.5, 3.0)
            return f"~{lo_d:.0f}-{hi_d:.0f} days"
        else:
            return "~2-3 days"

    return {
        "tp1_hours": tp1_hours,
        "tp2_hours": tp2_hours,
        "tp3_hours": tp3_hours,
        "tp1_label": fmt_hours(tp1_hours),
        "tp2_label": fmt_hours(tp2_hours),
        "tp3_label": fmt_hours(tp3_hours),
        "hold_label": fmt_hours(tp2_hours),
    }


PREV_DIR = os.path.join(os.path.dirname(__file__), "_signal_state")
os.makedirs(PREV_DIR, exist_ok=True)

# ══════════════════════════════════════════════════════════════════════════════
# SIGNAL INTELLIGENCE STATE — per-symbol tracking for exhaustion / whipsaw / persistence
# ══════════════════════════════════════════════════════════════════════════════
_signal_intel = {}

EXHAUSTION_COOLDOWN_MIN = 30      # block trades for 30 min after exhaustion
POST_EXHAUSTION_BIAS_MIN = 30     # favor opposite direction for 30 min after cooldown
WHIPSAW_WINDOW_MIN = 18           # look-back for direction flips
WHIPSAW_FLIP_THRESHOLD = 2        # >2 flips = choppy
PERSISTENCE_SCANS_REQUIRED = 3    # need 3 consecutive same-direction scans


def _get_intel(sym):
    """Get or create per-symbol signal intelligence state."""
    if sym not in _signal_intel:
        _signal_intel[sym] = {
            "exhaustion_type": None,        # "BEAR_EXHAUSTED" or "BULL_EXHAUSTED"
            "exhaustion_time": None,        # datetime when exhaustion was first detected
            "direction_history": [],        # list of (datetime, "LONG"/"SHORT"/"FLAT")
            "consecutive_count": 0,         # scans with same direction in a row
            "last_direction": None,         # last recorded direction
            "post_exhaustion_bias": None,   # "FAVOR_BUY" or "FAVOR_SELL"
            "post_exhaustion_until": None,  # datetime when bias expires
            "is_choppy": False,             # whipsaw flag
        }
    return _signal_intel[sym]


# ══════════════════════════════════════════════════════════════════════════════
# MACRO / NEWS AWARENESS MODULE
# ══════════════════════════════════════════════════════════════════════════════

# What moves each symbol -- a pro trader's knowledge base
MACRO_DRIVERS = {
    "XAUUSD": {
        "name": "Gold",
        "bullish_drivers": [
            "Fed dovish / rate cuts / pause",
            "High CPI / rising inflation",
            "Geopolitical tensions (war, sanctions)",
            "USD weakness (DXY falling)",
            "Treasury yields falling",
            "Central bank gold buying (China, India, Turkey)",
            "Risk-off sentiment / stock selloff",
            "Banking crisis / financial stress",
            "De-dollarization flows",
        ],
        "bearish_drivers": [
            "Fed hawkish / rate hikes",
            "Strong USD (DXY rising)",
            "Rising real yields (10Y - inflation)",
            "Risk-on sentiment / equity rally",
            "Deflationary data / low CPI",
            "Strong NFP / employment data",
            "Crypto rally pulling safe-haven flows",
        ],
        "key_events": ["FOMC", "Federal Funds Rate", "CPI", "Non-Farm", "NFP",
                       "PPI", "GDP", "PCE", "Core PCE", "Unemployment",
                       "Initial Jobless", "Treasury", "10-Year"],
        "correlations": {"DXY": "inverse", "XAGUSD": "positive", "US10Y": "inverse"},
    },
    "XAGUSD": {
        "name": "Silver",
        "bullish_drivers": [
            "Same as Gold + industrial demand expansion",
            "Solar/EV industry growth",
            "Gold/Silver ratio > 85 (silver undervalued)",
            "ISM Manufacturing expansion",
            "Infrastructure spending",
        ],
        "bearish_drivers": [
            "Same as Gold + industrial slowdown",
            "Gold/Silver ratio < 70 (silver overvalued)",
            "ISM Manufacturing contraction",
            "China PMI weak (demand destruction)",
        ],
        "key_events": ["FOMC", "CPI", "Non-Farm", "NFP", "ISM Manufacturing",
                       "PMI", "GDP", "PPI", "Industrial Production"],
        "correlations": {"XAUUSD": "positive (leader)", "DXY": "inverse"},
    },
    "BTCUSD": {
        "name": "Bitcoin",
        "bullish_drivers": [
            "Fed dovish / liquidity expansion",
            "ETF inflows (BlackRock, Fidelity)",
            "USD weakness",
            "Crypto regulation clarity (positive)",
            "NASDAQ rally (risk-on correlation)",
            "Halving cycle (supply reduction)",
            "Institutional adoption news",
            "Stablecoin inflows to exchanges",
        ],
        "bearish_drivers": [
            "Fed hawkish / liquidity tightening",
            "ETF outflows",
            "Crypto regulation crackdown (SEC lawsuits)",
            "Exchange hacks / insolvency (FTX-type)",
            "Strong USD / DXY rising",
            "NASDAQ selloff",
            "Large BTC transfers to exchanges (whale selling)",
            "Mt. Gox / government BTC distributions",
        ],
        "key_events": ["FOMC", "Federal Funds Rate", "CPI", "Non-Farm", "NFP",
                       "GDP", "SEC", "ETF"],
        "correlations": {"ETHUSD": "positive (leader)", "NASDAQ": "positive", "DXY": "inverse"},
    },
    "ETHUSD": {
        "name": "Ethereum",
        "bullish_drivers": [
            "Same as BTC + ETH-specific catalysts",
            "ETH ETF approval/inflows",
            "DeFi TVL growth",
            "Network upgrades (Dencun, sharding)",
            "Staking yield attractive",
            "Layer-2 adoption (Arbitrum, Base, Optimism)",
            "NFT/gaming revival",
        ],
        "bearish_drivers": [
            "Same as BTC + ETH-specific risks",
            "Solana/competitor chain gains market share",
            "High gas fees driving users away",
            "SEC ETH securities classification risk",
            "Large validator unstaking",
        ],
        "key_events": ["FOMC", "CPI", "Non-Farm", "NFP", "GDP", "SEC", "ETF"],
        "correlations": {"BTCUSD": "positive (follows leader)", "NASDAQ": "positive"},
    },
    "UKOIL": {
        "name": "Brent Crude",
        "bullish_drivers": [
            "OPEC+ production cuts",
            "Middle East tensions (Iran, Houthis, Strait of Hormuz)",
            "Russia/Ukraine conflict (supply disruption)",
            "China PMI expansion (demand growth)",
            "Low US crude inventories (EIA draw)",
            "Hurricane season (Gulf production risk)",
            "Weaker USD",
            "Cold winter forecasts (heating demand)",
        ],
        "bearish_drivers": [
            "OPEC+ production increase / quota cheating",
            "US shale production surge",
            "China PMI contraction (demand destruction)",
            "High US crude inventories (EIA build)",
            "SPR releases",
            "Global recession fears",
            "Strong USD",
            "EV adoption reducing long-term demand",
            "Iran/Venezuela sanctions relief (supply increase)",
        ],
        "key_events": ["Crude Oil Inventories", "EIA", "API", "OPEC",
                       "China PMI", "Manufacturing PMI", "GDP",
                       "Baker Hughes", "Rig Count"],
        "correlations": {"USOIL": "positive (WTI)", "DXY": "inverse"},
    },
    "USOIL": {
        "name": "WTI Crude",
        "bullish_drivers": [
            "Same as Brent + US-specific factors",
            "Cushing storage drawdown",
            "US driving season (summer demand)",
            "Cold snap (heating oil demand)",
            "Pipeline disruptions",
        ],
        "bearish_drivers": [
            "Same as Brent + US-specific factors",
            "Cushing storage build",
            "US production hitting new highs",
            "Permian Basin output surge",
        ],
        "key_events": ["Crude Oil Inventories", "EIA", "API", "OPEC",
                       "Baker Hughes", "Rig Count", "GDP", "Cushing"],
        "correlations": {"UKOIL": "positive (Brent)", "DXY": "inverse"},
    },
}

# Cache for calendar data (refresh every 30 min)
_calendar_cache = {"data": None, "fetched_at": 0}
CALENDAR_CACHE_TTL = 1800  # 30 minutes


def fetch_economic_calendar():
    """Fetch this week's economic calendar from Forex Factory (free JSON feed)."""
    global _calendar_cache
    now = time.time()

    # Return cached if fresh
    if _calendar_cache["data"] is not None and (now - _calendar_cache["fetched_at"]) < CALENDAR_CACHE_TTL:
        return _calendar_cache["data"]

    try:
        url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        _calendar_cache["data"] = data
        _calendar_cache["fetched_at"] = now
        return data
    except Exception:
        # Fallback: try next week too
        try:
            url2 = "https://nfs.faireconomy.media/ff_calendar_nextweek.json"
            req2 = urllib.request.Request(url2, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req2, timeout=10) as resp2:
                data2 = json.loads(resp2.read().decode("utf-8"))
            _calendar_cache["data"] = data2
            _calendar_cache["fetched_at"] = now
            return data2
        except Exception:
            return []


def get_upcoming_events(hours_ahead=12):
    """Get high-impact events in the next N hours."""
    cal = fetch_economic_calendar()
    if not cal:
        return []

    now_utc = datetime.now(timezone.utc)
    upcoming = []

    for event in cal:
        try:
            # Forex Factory format: "2026-03-19T13:30:00-04:00" or similar
            date_str = event.get("date", "")
            if not date_str:
                continue

            # Parse the event time
            # Handle various formats
            if "T" in date_str:
                # ISO format
                evt_time = datetime.fromisoformat(date_str)
                if evt_time.tzinfo is None:
                    evt_time = evt_time.replace(tzinfo=timezone.utc)
            else:
                continue

            # Convert to UTC
            evt_utc = evt_time.astimezone(timezone.utc)

            # Check if it's in our window
            diff = (evt_utc - now_utc).total_seconds()
            if -1800 < diff < hours_ahead * 3600:  # from 30min ago to N hours ahead
                impact = event.get("impact", "").lower()
                title = event.get("title", "Unknown")
                country = event.get("country", "")
                forecast = event.get("forecast", "")
                previous = event.get("previous", "")

                # Only care about Medium and High impact
                if impact in ("high", "medium", "holiday"):
                    hours_until = diff / 3600
                    upcoming.append({
                        "title": title,
                        "country": country,
                        "impact": impact.upper(),
                        "time": evt_utc.strftime("%H:%M UTC"),
                        "hours_until": hours_until,
                        "forecast": forecast,
                        "previous": previous,
                    })
        except (ValueError, TypeError, KeyError):
            continue

    # Sort by time
    upcoming.sort(key=lambda x: x["hours_until"])
    return upcoming


def event_affects_symbol(event_title, symbol):
    """Check if an economic event is relevant to a specific symbol."""
    drivers = MACRO_DRIVERS.get(symbol, {})
    key_events = drivers.get("key_events", [])

    title_upper = event_title.upper()
    for kw in key_events:
        if kw.upper() in title_upper:
            return True

    # Universal events that affect everything
    universal = ["FOMC", "FEDERAL FUNDS", "FED CHAIR", "POWELL",
                 "GDP", "INTEREST RATE DECISION"]
    for kw in universal:
        if kw in title_upper:
            return True

    # Oil specific
    if symbol in ("UKOIL", "USOIL"):
        oil_kw = ["CRUDE", "OIL", "OPEC", "EIA", "API WEEKLY", "BAKER HUGHES",
                   "RIG COUNT", "GASOLINE", "HEATING OIL", "PETROLEUM"]
        for kw in oil_kw:
            if kw in title_upper:
                return True

    # USD events affect gold/crypto (inverse)
    if symbol in ("XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD"):
        usd_kw = ["CPI", "NON-FARM", "NFP", "UNEMPLOYMENT", "PPI",
                   "RETAIL SALES", "PCE", "CORE PCE", "TREASURY",
                   "INITIAL JOBLESS", "ADP", "ISM"]
        for kw in usd_kw:
            if kw in title_upper:
                return True

    return False


def get_macro_context_for_scan():
    """Build macro context: upcoming events, proximity warnings, per-symbol relevance."""
    events = get_upcoming_events(hours_ahead=12)

    # Build per-symbol event relevance
    symbol_events = {sym: [] for sym in SYMBOLS}
    imminent_events = []  # events within 60 min

    for evt in events:
        for sym in SYMBOLS:
            if event_affects_symbol(evt["title"], sym):
                symbol_events[sym].append(evt)

        if -0.5 < evt["hours_until"] < 1.0 and evt["impact"] == "HIGH":
            imminent_events.append(evt)

    # Global macro warnings
    warnings = []
    if imminent_events:
        for evt in imminent_events[:3]:
            if evt["hours_until"] < 0:
                time_str = f"{abs(evt['hours_until']*60):.0f}min AGO"
            elif evt["hours_until"] < 1/60:
                time_str = "NOW!"
            else:
                time_str = f"in {evt['hours_until']*60:.0f}min"
            fc = f" (Fcst:{evt['forecast']})" if evt['forecast'] else ""
            warnings.append(f"!! {evt['impact']}: {evt['title']} ({evt['country']}) {time_str}{fc} -- WIDEN SL or REDUCE SIZE !!")

    return {
        "events": events,
        "symbol_events": symbol_events,
        "imminent_events": imminent_events,
        "warnings": warnings,
    }


def get_event_risk_for_symbol(symbol, macro_ctx):
    """Return risk level for a symbol based on upcoming events.
    Returns: 'HIGH_RISK', 'MEDIUM_RISK', or 'CLEAR'
    Also returns a note string.
    """
    sym_events = macro_ctx.get("symbol_events", {}).get(symbol, [])
    if not sym_events:
        return "CLEAR", ""

    # Check for imminent high-impact events
    for evt in sym_events:
        if evt["impact"] == "HIGH" and -0.5 < evt["hours_until"] < 0.5:
            return "HIGH_RISK", f"[NEWS] {evt['title']} ({evt['country']}) at {evt['time']} -- AVOID ENTRY or REDUCE SIZE"
        if evt["impact"] == "HIGH" and evt["hours_until"] < 2.0:
            return "MEDIUM_RISK", f"[NEWS] {evt['title']} ({evt['country']}) at {evt['time']} -- CAUTION, event in {evt['hours_until']*60:.0f}min"

    # Medium impact events
    for evt in sym_events:
        if evt["impact"] == "MEDIUM" and evt["hours_until"] < 1.0:
            return "MEDIUM_RISK", f"[NEWS] {evt['title']} ({evt['country']}) at {evt['time']}"

    return "CLEAR", ""


# ══════════════════════════════════════════════════════════════════════════════
# TRENDING NEWS — RSS feeds for market-moving headlines
# ══════════════════════════════════════════════════════════════════════════════

_news_cache = {"data": None, "fetched_at": 0}
NEWS_CACHE_TTL = 300  # 5 minutes


def get_trending_news():
    """Fetch latest market-moving headlines from financial RSS feeds.

    Sources: MarketWatch, ForexLive.
    Returns: list of {'title': str, 'source': str, 'sentiment': str, 'symbols': [str]}
    """
    global _news_cache
    now = time.time()

    if _news_cache["data"] is not None and (now - _news_cache["fetched_at"]) < NEWS_CACHE_TTL:
        return _news_cache["data"]

    feeds = [
        ("https://feeds.content.dowjones.com/public/rss/mw_topstories", "MarketWatch"),
        ("https://www.forexlive.com/feed", "ForexLive"),
    ]

    headlines = []
    for url, source in feeds:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                xml_data = resp.read()
            root = ET.fromstring(xml_data)

            # Parse RSS <item> or Atom <entry>
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for item in items[:10]:
                title_el = item.find("title") or item.find("{http://www.w3.org/2005/Atom}title")
                if title_el is None or not title_el.text:
                    continue
                title = title_el.text.strip()
                headlines.append({"title": title, "source": source})
        except Exception:
            continue

    # Match headlines against symbol drivers
    results = []
    for h in headlines:
        title_upper = h["title"].upper()
        affected = []
        sentiment = "NEUTRAL"

        for sym, drivers in MACRO_DRIVERS.items():
            # Check key_events
            matched = False
            for kw in drivers.get("key_events", []):
                if kw.upper() in title_upper:
                    affected.append(sym)
                    matched = True
                    break
            if not matched:
                # Check bullish/bearish drivers
                for drv in drivers.get("bullish_drivers", []):
                    # Use significant keywords from the driver text
                    words = [w for w in drv.upper().split() if len(w) > 4]
                    if any(w in title_upper for w in words[:3]):
                        affected.append(sym)
                        sentiment = f"BULLISH {drivers['name'].upper()}"
                        break
                for drv in drivers.get("bearish_drivers", []):
                    words = [w for w in drv.upper().split() if len(w) > 4]
                    if any(w in title_upper for w in words[:3]):
                        if sym not in affected:
                            affected.append(sym)
                        sentiment = f"BEARISH {drivers['name'].upper()}"
                        break

        if affected:
            results.append({
                "title": h["title"],
                "source": h["source"],
                "sentiment": sentiment,
                "symbols": affected,
            })

    _news_cache["data"] = results[:8]  # Keep top 8
    _news_cache["fetched_at"] = now
    return _news_cache["data"]


# ══════════════════════════════════════════════════════════════════════════════
# HTF (Higher Timeframe) TREND FILTER
# ══════════════════════════════════════════════════════════════════════════════
# H1 + H4 determine the MACRO TREND. Lower TFs (M1-M30) only decide entry timing.
# Rule: If HTF = bearish, only SELL entries allowed. If HTF = bullish, only BUY.
# This prevents "buying a falling knife" -- oversold in a downtrend stays oversold.

def get_htf_bias(sym):
    """Analyze H1 and H4 to determine macro trend direction.
    Returns: (bias, score, detail_lines, h1_atr, h1_fvg, extreme_status)

    v7: Also returns H1 FVG data and extreme price status.

    EXHAUSTION DETECTION (v6):
    If H1/H4 is BEARISH but RSI < 30, the downtrend is EXHAUSTED -- selling at the
    bottom is suicide. Block BOTH directions, wait for reversal confirmation.
    Same logic for BULLISH + RSI > 70: uptrend exhausted, don't buy the top.
    """
    htf_tfs = {
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
    }

    htf_score = 0
    details = []
    htf_rsi_values = []  # track RSI per HTF for exhaustion check
    h1_atr = 0.0  # captured from H1 timeframe

    for tf_name, tf_val in htf_tfs.items():
        rates = mt5.copy_rates_from_pos(sym, tf_val, 0, 200)
        if rates is None or len(rates) == 0:
            continue

        df = pd.DataFrame(rates)
        df["ema9"] = ta.ema(df["close"], length=9)
        df["ema21"] = ta.ema(df["close"], length=21)
        df["ema50"] = ta.ema(df["close"], length=50)
        df["sma200"] = ta.sma(df["close"], length=200)
        df["rsi"] = ta.rsi(df["close"], length=14)
        df["atr"] = ta.atr(df["high"], df["low"], df["close"], length=14)

        # Capture H1 ATR for SL/TP calculations
        if tf_name == "H1":
            last_atr = df["atr"].iloc[-1]
            if pd.notna(last_atr):
                h1_atr = float(last_atr)

        macd_df = ta.macd(df["close"], fast=12, slow=26, signal=9)
        if macd_df is not None:
            cols = [c for c in macd_df.columns if c.startswith("MACDh")]
            if cols:
                df["macd_hist"] = macd_df[cols[0]]

        last = df.iloc[-1]
        prev = df.iloc[-2]

        close = float(last["close"])
        ema9 = float(last.get("ema9", close))
        ema21 = float(last.get("ema21", close))
        ema50 = float(last.get("ema50", close))
        sma200 = float(last.get("sma200", 0)) if pd.notna(last.get("sma200")) else 0
        rsi = float(last.get("rsi", 50)) if pd.notna(last.get("rsi")) else 50
        mh = float(last.get("macd_hist", 0)) if pd.notna(last.get("macd_hist")) else 0
        mhp = float(prev.get("macd_hist", 0)) if pd.notna(prev.get("macd_hist")) else 0

        htf_rsi_values.append((tf_name, rsi))

        sc = 0
        notes = []

        # EMA stack (strongest trend signal)
        if ema9 > ema21 > ema50:
            sc += 3; notes.append("EMA 9>21>50")
        elif ema9 < ema21 < ema50:
            sc -= 3; notes.append("EMA 9<21<50")
        elif ema9 > ema21:
            sc += 1; notes.append("EMA9>21")
        elif ema9 < ema21:
            sc -= 1; notes.append("EMA9<21")

        # Price vs EMAs
        if close > ema9 and close > ema21:
            sc += 2; notes.append("Price>EMAs")
        elif close < ema9 and close < ema21:
            sc -= 2; notes.append("Price<EMAs")

        # SMA200 (long-term trend)
        if sma200 > 0:
            if close > sma200:
                sc += 1; notes.append("Above SMA200")
            else:
                sc -= 1; notes.append("Below SMA200")

        # MACD direction
        if mh > 0 and mh > mhp:
            sc += 2; notes.append("MACD bull+rise")
        elif mh > 0:
            sc += 1; notes.append("MACD bull,fade")
        elif mh < 0 and mh < mhp:
            sc -= 2; notes.append("MACD bear+fall")
        elif mh < 0:
            sc -= 1; notes.append("MACD bear,recov")

        # RSI trend
        if rsi > 60:
            sc += 1; notes.append(f"RSI bullish({rsi:.0f})")
        elif rsi < 40:
            sc -= 1; notes.append(f"RSI bearish({rsi:.0f})")

        # RSI extreme tag for visibility
        if rsi < 30:
            notes.append(f"RSI OVERSOLD({rsi:.0f})!!")
        elif rsi > 70:
            notes.append(f"RSI OVERBOUGHT({rsi:.0f})!!")

        htf_score += sc
        bias_str = "BULL" if sc >= 3 else ("BEAR" if sc <= -3 else "FLAT")
        details.append(f"[{tf_name}] {bias_str}({sc:+d}) {' | '.join(notes)}")

    # ── v7: FVG and extreme price detection ──
    h1_fvg = detect_fvg(sym, mt5.TIMEFRAME_H1)
    extreme_status, extreme_detail = detect_extreme_price(sym)
    if extreme_detail:
        details.append(f"[EXTREME] {extreme_status}: {extreme_detail}")

    # ── HTF EXHAUSTION DETECTION (v6) ──
    # If we have RSI data, check for trend exhaustion
    # A bearish trend with RSI < 30 on ANY HTF = trend is exhausted at bottom
    # A bullish trend with RSI > 70 on ANY HTF = trend is exhausted at top
    htf_os_count = sum(1 for _, rsi in htf_rsi_values if rsi < 30)
    htf_ob_count = sum(1 for _, rsi in htf_rsi_values if rsi > 70)
    htf_deep_os = sum(1 for _, rsi in htf_rsi_values if rsi < 25)
    htf_deep_ob = sum(1 for _, rsi in htf_rsi_values if rsi > 75)
    avg_htf_rsi = sum(rsi for _, rsi in htf_rsi_values) / len(htf_rsi_values) if htf_rsi_values else 50

    # Overall HTF bias (with exhaustion override)
    if htf_score >= 5:
        # Bullish trend -- but check if RSI is extreme overbought (top exhaustion)
        if htf_ob_count >= 1 or avg_htf_rsi > 72:
            rsi_detail = ", ".join(f"{n}={r:.0f}" for n, r in htf_rsi_values)
            details.append(f"[EXHAUSTION] BULL trend but RSI extreme OB ({rsi_detail}) -- TOP REACHED, wait for pullback")
            return "BULL_EXHAUSTED", htf_score, details, h1_atr, h1_fvg, extreme_status
        return "BULLISH", htf_score, details, h1_atr, h1_fvg, extreme_status
    elif htf_score <= -5:
        # Bearish trend -- but check if RSI is extreme oversold (bottom exhaustion)
        if htf_os_count >= 1 or avg_htf_rsi < 28:
            rsi_detail = ", ".join(f"{n}={r:.0f}" for n, r in htf_rsi_values)
            details.append(f"[EXHAUSTION] BEAR trend but RSI extreme OS ({rsi_detail}) -- BOTTOM REACHED, wait for reversal")
            return "BEAR_EXHAUSTED", htf_score, details, h1_atr, h1_fvg, extreme_status
        return "BEARISH", htf_score, details, h1_atr, h1_fvg, extreme_status
    elif htf_score >= 2:
        # Lean bull -- check exhaustion with looser threshold
        if htf_deep_ob >= 1 or avg_htf_rsi > 75:
            rsi_detail = ", ".join(f"{n}={r:.0f}" for n, r in htf_rsi_values)
            details.append(f"[EXHAUSTION] Lean bull but RSI OB ({rsi_detail}) -- top forming")
            return "BULL_EXHAUSTED", htf_score, details, h1_atr, h1_fvg, extreme_status
        return "LEAN_BULL", htf_score, details, h1_atr, h1_fvg, extreme_status
    elif htf_score <= -2:
        # Lean bear -- check exhaustion
        if htf_deep_os >= 1 or avg_htf_rsi < 25:
            rsi_detail = ", ".join(f"{n}={r:.0f}" for n, r in htf_rsi_values)
            details.append(f"[EXHAUSTION] Lean bear but RSI OS ({rsi_detail}) -- bottom forming")
            return "BEAR_EXHAUSTED", htf_score, details, h1_atr, h1_fvg, extreme_status
        return "LEAN_BEAR", htf_score, details, h1_atr, h1_fvg, extreme_status
    else:
        return "NEUTRAL", htf_score, details, h1_atr, h1_fvg, extreme_status


def digits_for(sym):
    if "XAG" in sym:
        return 5
    return 2


def fmt(val, d):
    return f"{val:.{d}f}"


def get_session():
    """Detect current trading session (UTC)."""
    now = datetime.now(timezone.utc)
    h = now.hour
    if 7 <= h < 9:
        return "LONDON_OPEN", 1.2     # high vol metals/oil
    elif 13 <= h < 16:
        return "LDN_NY_OVERLAP", 1.3  # BEST session
    elif 9 <= h < 13:
        return "LONDON", 1.1
    elif 16 <= h < 22:
        return "NEW_YORK", 1.0
    elif 0 <= h < 7:
        return "ASIAN", 0.7           # low vol, reduce confidence
    else:
        return "OFF_HOURS", 0.5


def compute_sl_tp(sym, close, h1_atr, direction, is_reversal=False, trend_grade="C"):
    """Compute SL/TP levels using H1 ATR and per-symbol profiles.

    v7: Enforces MIN_PROFIT_DOLLARS on TP1, extends TP3 for A-grade trends,
    includes lot sizing via compute_lot_size() and trade duration estimates.

    Args:
        sym: Symbol name (e.g. "XAGUSD")
        close: Current price
        h1_atr: H1 ATR value
        direction: "BUY" or "SELL"
        is_reversal: True for reversal entries (tighter SL)
        trend_grade: "A", "B", or "C" — extends TP3 for strong trends

    Returns dict with sl, tp1-3, dollar P&L, R:R ratios, lot, risk, duration.
    """
    profile = SYMBOL_PROFILES.get(sym, _DEFAULT_PROFILE)
    pv = get_pip_value(sym)

    if is_reversal:
        sl_mult = profile["rev_sl_mult"]
        tp1_mult, tp2_mult, tp3_mult = profile["rev_tp_mults"]
    else:
        sl_mult = profile["sl_atr_mult"]
        tp1_mult = profile["tp1_atr_mult"]
        tp2_mult = profile["tp2_atr_mult"]
        tp3_mult = profile["tp3_atr_mult"]

    # Raw distances from H1 ATR
    sl_dist = h1_atr * sl_mult
    tp1_dist = h1_atr * tp1_mult
    tp2_dist = h1_atr * tp2_mult
    tp3_dist = h1_atr * tp3_mult

    # Enforce per-symbol minimums
    sl_dist = max(sl_dist, profile["min_sl_distance"])
    tp1_dist = max(tp1_dist, profile["min_tp1_distance"])
    tp2_dist = max(tp2_dist, tp1_dist * 1.3)  # TP2 at least 30% beyond TP1
    tp3_dist = max(tp3_dist, tp2_dist * 1.3)  # TP3 at least 30% beyond TP2

    # v7: Extend TP3 by 50% for strong A-grade trends
    if trend_grade == "A":
        tp3_dist *= 1.5

    if direction == "BUY":
        sl = close - sl_dist
        tp1 = close + tp1_dist
        tp2 = close + tp2_dist
        tp3 = close + tp3_dist
    else:  # SELL
        sl = close + sl_dist
        tp1 = close - tp1_dist
        tp2 = close - tp2_dist
        tp3 = close - tp3_dist

    # v7: Lot sizing — risk-based instead of fixed 0.01
    lot, actual_risk, lot_warning = compute_lot_size(sym, close, sl, MAX_RISK_DOLLARS)

    # v7: Enforce MIN_PROFIT_DOLLARS on TP1 using ACTUAL lot size (not 0.01 base)
    # Must come AFTER lot sizing so we know the real $/pt
    lot_mult = lot / 0.01 if lot > 0 else 1.0
    effective_pv = pv * lot_mult  # actual $/pt at computed lot
    if effective_pv > 0:
        min_tp1_dist = MIN_PROFIT_DOLLARS / effective_pv
        if tp1_dist < min_tp1_dist:
            tp1_dist = min_tp1_dist
            tp2_dist = max(tp2_dist, tp1_dist * 1.3)
            tp3_dist = max(tp3_dist, tp2_dist * 1.3)
            if trend_grade == "A":
                tp3_dist = max(tp3_dist, tp2_dist * 1.3) * 1.5
            # Recalculate TP levels with new distances
            if direction == "BUY":
                tp1 = close + tp1_dist
                tp2 = close + tp2_dist
                tp3 = close + tp3_dist
            else:
                tp1 = close - tp1_dist
                tp2 = close - tp2_dist
                tp3 = close - tp3_dist

    # Dollar P&L at computed lot size (scale from 0.01 lot base)
    lot_mult = lot / 0.01 if lot > 0 else 1.0
    risk_dollars = sl_dist * pv * lot_mult
    tp1_dollars = tp1_dist * pv * lot_mult
    tp2_dollars = tp2_dist * pv * lot_mult
    tp3_dollars = tp3_dist * pv * lot_mult

    # Risk:Reward ratios
    rr1 = tp1_dist / sl_dist if sl_dist > 0 else 0
    rr2 = tp2_dist / sl_dist if sl_dist > 0 else 0
    rr3 = tp3_dist / sl_dist if sl_dist > 0 else 0

    # v7: Trade duration estimate
    duration = estimate_trade_duration(h1_atr, sl_dist, tp1_dist, tp2_dist, tp3_dist)

    return {
        "sl": sl, "tp1": tp1, "tp2": tp2, "tp3": tp3,
        "sl_dist": sl_dist, "tp1_dist": tp1_dist, "tp2_dist": tp2_dist, "tp3_dist": tp3_dist,
        "risk_dollars": risk_dollars,
        "tp1_dollars": tp1_dollars, "tp2_dollars": tp2_dollars, "tp3_dollars": tp3_dollars,
        "rr1": rr1, "rr2": rr2, "rr3": rr3,
        "pip_value": pv,
        "lot": lot, "actual_risk": actual_risk, "lot_warning": lot_warning,
        "duration": duration,
    }


# ── Single TF analysis ──
def analyze_tf(sym, tf_name, tf_val, d):
    rates = mt5.copy_rates_from_pos(sym, tf_val, 0, CANDLE_COUNT)
    if rates is None or len(rates) == 0:
        return None

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")

    df["ema9"] = ta.ema(df["close"], length=9)
    df["ema21"] = ta.ema(df["close"], length=21)
    df["ema50"] = ta.ema(df["close"], length=50)
    df["sma200"] = ta.sma(df["close"], length=200)
    df["rsi"] = ta.rsi(df["close"], length=14)
    df["atr"] = ta.atr(df["high"], df["low"], df["close"], length=14)

    macd_df = ta.macd(df["close"], fast=12, slow=26, signal=9)
    if macd_df is not None:
        for pfx, col in [("MACDh", "macd_hist"), ("MACD_", "macd_line"), ("MACDs", "macd_sig")]:
            cols = [c for c in macd_df.columns if c.startswith(pfx)]
            if not cols and pfx == "MACD_":
                cols = [c for c in macd_df.columns if c == "MACD"]
            if cols:
                df[col] = macd_df[cols[0]]

    bb_df = ta.bbands(df["close"], length=20, std=2)
    if bb_df is not None:
        for pfx, col in [("BBL", "bb_lo"), ("BBU", "bb_hi"), ("BBM", "bb_mid")]:
            cols = [c for c in bb_df.columns if c.startswith(pfx)]
            if cols:
                df[col] = bb_df[cols[0]]

    stoch = ta.stochrsi(df["close"], length=14, rsi_length=14, k=3, d=3)
    if stoch is not None:
        k_cols = [c for c in stoch.columns if "K" in c.upper()]
        d_cols = [c for c in stoch.columns if "D" in c.upper()]
        if k_cols:
            df["stk"] = stoch[k_cols[0]]
        if d_cols:
            df["std_col"] = stoch[d_cols[0]]

    df["vol_sma"] = ta.sma(df["tick_volume"].astype(float), length=20)

    # BB width for chop detection
    if "bb_hi" in df.columns and "bb_lo" in df.columns and "bb_mid" in df.columns:
        df["bb_width"] = (df["bb_hi"] - df["bb_lo"]) / df["bb_mid"]
        df["bb_width_sma"] = ta.sma(df["bb_width"], length=20)

    last = df.iloc[-1]
    prev = df.iloc[-2]

    def s(series, col, default=0):
        v = series.get(col)
        return float(v) if v is not None and pd.notna(v) else default

    r = {
        "close": s(last, "close"), "open": s(last, "open"),
        "high": s(last, "high"), "low": s(last, "low"),
        "ema9": s(last, "ema9"), "ema21": s(last, "ema21"),
        "ema50": s(last, "ema50"), "sma200": s(last, "sma200"),
        "rsi": s(last, "rsi", 50), "atr": s(last, "atr"),
        "macd_h": s(last, "macd_hist"), "macd_h_prev": s(prev, "macd_hist"),
        "macd_line": s(last, "macd_line"), "macd_sig": s(last, "macd_sig"),
        "bb_lo": s(last, "bb_lo"), "bb_hi": s(last, "bb_hi"), "bb_mid": s(last, "bb_mid"),
        "stk": s(last, "stk", 50), "std_v": s(last, "std_col", 50),
        "vol": s(last, "tick_volume"), "vol_avg": s(last, "vol_sma"),
        "bb_width": s(last, "bb_width"), "bb_width_avg": s(last, "bb_width_sma"),
    }

    close, ema9, ema21, ema50, sma200 = r["close"], r["ema9"], r["ema21"], r["ema50"], r["sma200"]
    rsi, mh, mhp = r["rsi"], r["macd_h"], r["macd_h_prev"]
    bb_lo, bb_hi = r["bb_lo"], r["bb_hi"]
    stk, std_v = r["stk"], r["std_v"]
    vol, vol_avg = r["vol"], r["vol_avg"]
    opn = r["open"]

    # ── Exhaustion detection ──
    deeply_oversold = rsi < 28
    deeply_overbought = rsi > 72
    bb_pos = 0.5
    if bb_hi > bb_lo and (bb_hi - bb_lo) > 0:
        bb_pos = (close - bb_lo) / (bb_hi - bb_lo)
    sell_exhausted = deeply_oversold and bb_pos < 0.20
    buy_exhausted = deeply_overbought and bb_pos > 0.80

    # ── Chop detection ──
    bb_w = r["bb_width"]
    bb_w_avg = r["bb_width_avg"]
    is_chopping = False
    if bb_w_avg > 0 and bb_w < bb_w_avg * 0.7 and 42 < rsi < 58:
        is_chopping = True

    # ── Momentum confirmation ──
    # MACD histogram turning = momentum shift
    macd_turning_bull = mh > mhp and mhp < 0  # histogram recovering from below
    macd_turning_bear = mh < mhp and mhp > 0  # histogram declining from above
    # Price reclaiming EMA9
    price_above_ema9 = close > ema9
    price_below_ema9 = close < ema9
    # Confirmed momentum
    bull_momentum = macd_turning_bull or (mh > 0 and mh > mhp)
    bear_momentum = macd_turning_bear or (mh < 0 and mh < mhp)

    # ── SCORING ──
    sc = 0
    bulls = []
    bears = []

    # 1. EMA alignment (dampened when exhausted)
    if ema9 > ema21 > ema50:
        pts = 1 if buy_exhausted else 2
        sc += pts; bulls.append("EMA 9>21>50")
    elif ema9 < ema21 < ema50:
        pts = -1 if sell_exhausted else -2
        sc += pts; bears.append("EMA 9<21<50")
    elif ema9 > ema21:
        sc += 1; bulls.append("EMA9>21")
    elif ema9 < ema21:
        sc -= 1; bears.append("EMA9<21")

    # 2. Price vs EMAs (dampened when exhausted)
    if close > ema9 > ema21:
        sc += (0 if buy_exhausted else 1); bulls.append("Price>EMAs")
    elif close < ema9 < ema21:
        sc += (0 if sell_exhausted else -1); bears.append("Price<EMAs")

    # 3. SMA200
    if sma200 > 0:
        if close > sma200:
            sc += (0 if buy_exhausted else 1); bulls.append("Above SMA200")
        else:
            sc += (0 if sell_exhausted else -1); bears.append("Below SMA200")

    # 4. RSI — strong reversal weighting
    if rsi < 22:
        sc += 4; bulls.append(f"RSI EXTREME OS({rsi:.0f})!!")
    elif rsi < 28:
        sc += 3; bulls.append(f"RSI OS({rsi:.0f})!")
    elif rsi < 35:
        sc += 1; bulls.append(f"RSI low({rsi:.0f})")
    elif rsi > 78:
        sc -= 4; bears.append(f"RSI EXTREME OB({rsi:.0f})!!")
    elif rsi > 72:
        sc -= 3; bears.append(f"RSI OB({rsi:.0f})!")
    elif rsi > 65:
        sc -= 1; bears.append(f"RSI hi({rsi:.0f})")

    # 5. MACD histogram + momentum
    if mh > 0 and mh > mhp:
        pts = 1 if buy_exhausted else 2
        sc += pts; bulls.append("MACD bull+rise")
    elif mh > 0:
        sc += 1; bulls.append("MACD bull,fade")
    elif mh < 0 and mh < mhp:
        pts = -1 if sell_exhausted else -2
        sc += pts; bears.append("MACD bear+fall")
    elif mh < 0:
        sc -= 1; bears.append("MACD bear,recov")

    # 6. MACD crossover (high value signal)
    if mh > 0 and mhp <= 0:
        sc += 3; bulls.append("MACD CROSS UP!")
    elif mh < 0 and mhp >= 0:
        sc -= 3; bears.append("MACD CROSS DN!")

    # 7. MACD turning (early momentum shift)
    if macd_turning_bull and not (mh > 0):
        sc += 1; bulls.append("MACD turning up")
    elif macd_turning_bear and not (mh < 0):
        sc -= 1; bears.append("MACD turning down")

    # 8. BB position — reversal zones
    if bb_hi > bb_lo and (bb_hi - bb_lo) > 0:
        if bb_pos < 0.08:
            sc += 3; bulls.append("BB EXTREME lower!")
        elif bb_pos < 0.18:
            sc += 1; bulls.append("BB lower")
        elif bb_pos > 0.92:
            sc -= 3; bears.append("BB EXTREME upper!")
        elif bb_pos > 0.82:
            sc -= 1; bears.append("BB upper")

    # 9. StochRSI
    if stk < 8:
        sc += 2; bulls.append(f"StK floor({stk:.0f})")
    elif stk < 20:
        sc += 1; bulls.append(f"StK OS({stk:.0f})")
    elif stk > 92:
        sc -= 2; bears.append(f"StK ceiling({stk:.0f})")
    elif stk > 80:
        sc -= 1; bears.append(f"StK OB({stk:.0f})")
    if stk > std_v and stk < 30:
        sc += 1; bulls.append("StK cross up")
    elif stk < std_v and stk > 70:
        sc -= 1; bears.append("StK cross dn")

    # 10. Volume
    if vol_avg > 0 and vol > vol_avg * 1.5:
        if close > opn:
            sc += 1; bulls.append("Vol GREEN")
        elif close < opn:
            sc -= 1; bears.append("Vol RED")

    # 11. Candle patterns with context
    body = abs(close - opn)
    cr = r["high"] - r["low"]
    candle = ""
    if cr > 0:
        bp2 = body / cr
        wu = r["high"] - max(close, opn)
        wd = min(close, opn) - r["low"]
        if bp2 < 0.05:
            candle = "Doji"
        elif wd > body * 2 and wu < body * 0.5:
            candle = "Hammer"
            if sell_exhausted:
                sc += 2; bulls.append("HAMMER in OS!")
            else:
                sc += 1
        elif wu > body * 2 and wd < body * 0.5:
            candle = "ShootStar"
            if buy_exhausted:
                sc -= 2; bears.append("SHOOTSTAR in OB!")
            else:
                sc -= 1
        elif bp2 > 0.7 and close > opn:
            candle = "Marubozu(B)"
            if sell_exhausted:
                sc += 2; bulls.append("BULL engulf in OS!")
        elif bp2 > 0.7 and close < opn:
            candle = "Marubozu(S)"
            if buy_exhausted:
                sc -= 2; bears.append("BEAR engulf in OB!")

    # 12. Chop penalty
    if is_chopping:
        sc = int(sc * 0.5)  # halve score in chop
        bears.append("CHOP(BB tight+RSI flat)")

    # Tags
    if sell_exhausted:
        bulls.append("SELL-EXHAUSTED")
    if buy_exhausted:
        bears.append("BUY-EXHAUSTED")

    # Bias
    if sc >= 5:
        bias = "STRONG BUY"
    elif sc >= 2:
        bias = "BUY"
    elif sc <= -5:
        bias = "STRONG SELL"
    elif sc <= -2:
        bias = "SELL"
    else:
        bias = "NEUTRAL"

    r.update({
        "score": sc, "bias": bias, "bulls": bulls, "bears": bears,
        "candle": candle, "tf": tf_name,
        "deeply_oversold": deeply_oversold, "deeply_overbought": deeply_overbought,
        "sell_exhausted": sell_exhausted, "buy_exhausted": buy_exhausted,
        "is_chopping": is_chopping, "bb_pos": bb_pos,
        "bull_momentum": bull_momentum, "bear_momentum": bear_momentum,
        "price_above_ema9": price_above_ema9, "price_below_ema9": price_below_ema9,
    })
    return r


# ── Full symbol analysis ──
def analyze_symbol(sym, corr_context=None, macro_ctx=None):
    d = digits_for(sym)
    tfs = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
    }

    # ── STEP 0: Get HTF (H1/H4) trend bias FIRST (v7: now returns FVG + extreme) ──
    htf_bias, htf_score, htf_details, h1_atr, h1_fvg, extreme_status = get_htf_bias(sym)

    # ── Record exhaustion events for signal intelligence ──
    intel = _get_intel(sym)
    now_dt = datetime.now()
    if htf_bias in ("BEAR_EXHAUSTED", "BULL_EXHAUSTED"):
        if intel["exhaustion_type"] != htf_bias:
            intel["exhaustion_type"] = htf_bias
            intel["exhaustion_time"] = now_dt
            intel["post_exhaustion_bias"] = None
            intel["post_exhaustion_until"] = None
    elif intel["exhaustion_type"] is not None:
        # Exhaustion cleared by HTF — but cooldown may still be active (handled later)
        pass

    results = {}
    lines = []
    lines.append(f"  {sym}  [HTF: {htf_bias} ({htf_score:+d})]")
    lines.append(f"  {'-' * 55}")
    for hd in htf_details:
        lines.append(f"  {hd}")

    for tf_name, tf_val in tfs.items():
        r = analyze_tf(sym, tf_name, tf_val, d)
        if r is None:
            lines.append(f"  [{tf_name}] No data")
            continue
        results[tf_name] = r

        sc = r["score"]
        bias = r["bias"]
        close = r["close"]
        rsi = r["rsi"]
        stk = r["stk"]
        mh = r["macd_h"]
        mhp = r["macd_h_prev"]

        if close > r["ema9"]:
            pos = "Above EMA9"
        elif close > r["ema21"]:
            pos = "EMA9-21"
        elif close > r["ema50"]:
            pos = "EMA21-50"
        else:
            pos = "Below EMA50"

        if mh > 0 and mh > mhp:
            ml = "B+Rise"
        elif mh > 0:
            ml = "B,Fade"
        elif mh < 0 and mh < mhp:
            ml = "S+Fall"
        elif mh < 0:
            ml = "S,Recov"
        else:
            ml = "Flat"

        chop_tag = " [CHOP]" if r.get("is_chopping") else ""
        exh_tag = ""
        if r.get("sell_exhausted"):
            exh_tag = " [SELL-EXHAUSTED]"
        elif r.get("buy_exhausted"):
            exh_tag = " [BUY-EXHAUSTED]"

        lines.append(f"  [{tf_name}] {bias:12s} ({sc:+d})  {fmt(close,d)}  RSI:{rsi:.0f}  StK:{stk:.0f}  MACD:{ml}  {pos}{chop_tag}{exh_tag}")
        if r["bulls"]:
            lines.append(f"       + {' | '.join(r['bulls'])}")
        if r["bears"]:
            lines.append(f"       - {' | '.join(r['bears'])}")

    # ── TF Consensus summary ──
    if results:
        tf_dirs = {}
        for tf_name, r in results.items():
            sc = r["score"]
            if sc >= 2:
                tf_dirs[tf_name] = "BUY"
            elif sc <= -2:
                tf_dirs[tf_name] = "SELL"
            else:
                tf_dirs[tf_name] = "NEUTRAL"

        dir_labels = " ".join(f"{tf}:{d}" for tf, d in tf_dirs.items())
        bull_count = sum(1 for d in tf_dirs.values() if d == "BUY")
        bear_count = sum(1 for d in tf_dirs.values() if d == "SELL")
        neut_count = sum(1 for d in tf_dirs.values() if d == "NEUTRAL")
        total = len(tf_dirs)
        parts = []
        if bull_count:
            parts.append(f"{bull_count}/{total} Bullish")
        if bear_count:
            parts.append(f"{bear_count}/{total} Bearish")
        if neut_count:
            parts.append(f"{neut_count}/{total} Neutral")
        consensus_str = "  ".join(parts)

        # Detect LTF vs HTF divergence
        ltf_names = [n for n in ("M1", "M5") if n in tf_dirs]
        htf_names = [n for n in ("M15", "M30") if n in tf_dirs]
        ltf_bull = any(tf_dirs[n] == "BUY" for n in ltf_names) if ltf_names else False
        ltf_bear = any(tf_dirs[n] == "SELL" for n in ltf_names) if ltf_names else False
        htf_bull = any(tf_dirs[n] == "BUY" for n in htf_names) if htf_names else False
        htf_bear = any(tf_dirs[n] == "SELL" for n in htf_names) if htf_names else False
        div_tag = ""
        if ltf_bull and htf_bear:
            div_tag = "  |  DIVERGENT: LTF bull vs HTF bear"
        elif ltf_bear and htf_bull:
            div_tag = "  |  DIVERGENT: LTF bear vs HTF bull"

        lines.append(f"  [CONSENSUS] {dir_labels}  |  {consensus_str}{div_tag}")

        # Strongest / weakest TF
        sorted_tfs = sorted(results.items(), key=lambda x: x[1]["score"])
        weakest_tf, weakest_r = sorted_tfs[0]
        strongest_tf, strongest_r = sorted_tfs[-1]
        s_bias = strongest_r["bias"]
        w_bias = weakest_r["bias"]
        lines.append(f"  [STRONGEST] {strongest_tf} ({strongest_r['score']:+d} {s_bias})  |  [WEAKEST] {weakest_tf} ({weakest_r['score']:+d} {w_bias})")

    # ── Weighted score (higher TFs matter more) ──
    weighted_sum = 0
    weight_total = 0
    for tf_name, r in results.items():
        w = TF_WEIGHTS.get(tf_name, 1.0)
        weighted_sum += r["score"] * w
        weight_total += w

    raw_total = sum(r["score"] for r in results.values())
    weighted_score = weighted_sum / weight_total if weight_total > 0 else 0

    # ── Cross-TF exhaustion counts ──
    os_count = sum(1 for r in results.values() if r.get("deeply_oversold"))
    ob_count = sum(1 for r in results.values() if r.get("deeply_overbought"))
    exh_sell = sum(1 for r in results.values() if r.get("sell_exhausted"))
    exh_buy = sum(1 for r in results.values() if r.get("buy_exhausted"))
    chop_count = sum(1 for r in results.values() if r.get("is_chopping"))
    total_tfs = len(results)

    # ── Momentum confirmation across TFs ──
    bull_mom_count = sum(1 for r in results.values() if r.get("bull_momentum"))
    bear_mom_count = sum(1 for r in results.values() if r.get("bear_momentum"))
    above_ema9_count = sum(1 for r in results.values() if r.get("price_above_ema9"))
    below_ema9_count = sum(1 for r in results.values() if r.get("price_below_ema9"))

    # ── Alignment ──
    vals = [r["score"] for r in results.values()]
    all_bull = all(v >= 1 for v in vals) if vals else False
    all_bear = all(v <= -1 for v in vals) if vals else False
    aligned = "ALIGNED" if (all_bull or all_bear) else "MIXED"

    # ── Session awareness ──
    session_name, session_mult = get_session()
    adj_score = weighted_score * session_mult

    # ── Verdict (using weighted + session adjusted score) ──
    if adj_score >= 4.0:
        verdict = "STRONG BUY"
    elif adj_score >= 1.5:
        verdict = "BUY"
    elif adj_score <= -4.0:
        verdict = "STRONG SELL"
    elif adj_score <= -1.5:
        verdict = "SELL"
    else:
        verdict = "NO TRADE"

    # ══════════════════════════════════════════════════════════════════════
    # HTF TREND FILTER -- THE #1 RULE: NEVER TRADE AGAINST H1/H4 TREND
    # ══════════════════════════════════════════════════════════════════════
    htf_msg = ""
    if htf_bias == "BEAR_EXHAUSTED":
        htf_msg = f"  !! HTF EXHAUSTION: H1/H4 BEARISH ({htf_score:+d}) but RSI OVERSOLD -- BOTTOM REACHED !!\n"
        htf_msg += f"  !! ALL ENTRIES BLOCKED. Selling here = selling the bottom. Wait for reversal confirmation. !!"
        verdict = "NO TRADE"
    elif htf_bias == "BULL_EXHAUSTED":
        htf_msg = f"  !! HTF EXHAUSTION: H1/H4 BULLISH ({htf_score:+d}) but RSI OVERBOUGHT -- TOP REACHED !!\n"
        htf_msg += f"  !! ALL ENTRIES BLOCKED. Buying here = buying the top. Wait for pullback confirmation. !!"
        verdict = "NO TRADE"
    elif htf_bias == "BEARISH":
        if "BUY" in verdict:
            htf_msg = f"  !! HTF OVERRIDE: H1/H4 BEARISH ({htf_score:+d}) -- BUY BLOCKED. Don't buy a falling knife. !!"
            verdict = "NO TRADE"
        elif "SELL" in verdict:
            htf_msg = f"  [HTF] H1/H4 BEARISH ({htf_score:+d}) confirms SELL -- high conviction"
    elif htf_bias == "LEAN_BEAR":
        if verdict == "STRONG BUY":
            htf_msg = f"  !! HTF CAUTION: H1/H4 lean bearish ({htf_score:+d}) -- STRONG BUY downgraded !!"
            verdict = "NO TRADE"
        elif verdict == "BUY":
            htf_msg = f"  !! HTF CAUTION: H1/H4 lean bearish ({htf_score:+d}) -- BUY blocked, counter-trend !!"
            verdict = "NO TRADE"
        elif "SELL" in verdict:
            htf_msg = f"  [HTF] H1/H4 lean bearish ({htf_score:+d}) supports SELL"
    elif htf_bias == "BULLISH":
        if "SELL" in verdict:
            htf_msg = f"  !! HTF OVERRIDE: H1/H4 BULLISH ({htf_score:+d}) -- SELL BLOCKED. Don't short a rocket. !!"
            verdict = "NO TRADE"
        elif "BUY" in verdict:
            htf_msg = f"  [HTF] H1/H4 BULLISH ({htf_score:+d}) confirms BUY -- high conviction"
    elif htf_bias == "LEAN_BULL":
        if verdict == "STRONG SELL":
            htf_msg = f"  !! HTF CAUTION: H1/H4 lean bullish ({htf_score:+d}) -- STRONG SELL downgraded !!"
            verdict = "NO TRADE"
        elif verdict == "SELL":
            htf_msg = f"  !! HTF CAUTION: H1/H4 lean bullish ({htf_score:+d}) -- SELL blocked, counter-trend !!"
            verdict = "NO TRADE"
        elif "BUY" in verdict:
            htf_msg = f"  [HTF] H1/H4 lean bullish ({htf_score:+d}) supports BUY"

    # ── v7: Extreme price filter ──
    extreme_msg = ""
    if extreme_status == "EXTREME_HIGH" and "BUY" in verdict:
        extreme_msg = "  !! EXTREME HIGH: Price at top of range -- BUY BLOCKED !!"
        verdict = "NO TRADE"
    elif extreme_status == "EXTREME_LOW" and "SELL" in verdict:
        extreme_msg = "  !! EXTREME LOW: Price at bottom of range -- SELL BLOCKED !!"
        verdict = "NO TRADE"

    # ── v7: FVG filter (warn, don't block) ──
    fvg_msg = ""
    if verdict != "NO TRADE":
        direction = "BUY" if "BUY" in verdict else "SELL"
        if direction == "BUY" and not h1_fvg.get("nearest_bull"):
            fvg_msg = "  !! NO BULLISH FVG -- wait for pullback to FVG for entry !!"
        elif direction == "SELL" and not h1_fvg.get("nearest_bear"):
            fvg_msg = "  !! NO BEARISH FVG -- wait for rally to FVG for entry !!"

    # ── VETO: Exhaustion protection ──
    veto_msg = ""
    if "SELL" in verdict and os_count >= 2:
        if exh_sell >= 2:
            verdict = "REVERSAL BUY"
            veto_msg = f"  !! REVERSAL: {os_count} TFs oversold + {exh_sell} exhausted -> BUY bounce !!"
        else:
            verdict = "NO TRADE"
            veto_msg = f"  !! VETO: SELL blocked -- {os_count} TFs deeply oversold. Bounce likely. !!"

    if "BUY" in verdict and ob_count >= 2:
        if exh_buy >= 2:
            verdict = "REVERSAL SELL"
            veto_msg = f"  !! REVERSAL: {ob_count} TFs overbought + {exh_buy} exhausted -> SELL pullback !!"
        else:
            verdict = "NO TRADE"
            veto_msg = f"  !! VETO: BUY blocked -- {ob_count} TFs deeply overbought. Pullback likely. !!"

    # ── VETO: Chop filter ──
    if chop_count >= 3 and verdict != "NO TRADE":
        veto_msg += f"\n  !! CHOP: {chop_count}/{total_tfs} TFs chopping. Avoid. !!"
        verdict = "NO TRADE"

    # ── Momentum confirmation gate ──
    mom_msg = ""
    if "BUY" in verdict and verdict != "REVERSAL BUY":
        if bull_mom_count < 2:
            mom_msg = f"  !! WEAK MOMENTUM: Only {bull_mom_count}/{total_tfs} TFs have bull momentum. Wait for MACD confirm. !!"
            if verdict == "STRONG BUY":
                verdict = "BUY"
        if above_ema9_count < 2:
            mom_msg += f"\n  !! PRICE STRUCTURE: Only {above_ema9_count}/{total_tfs} TFs above EMA9. Not confirmed. !!"
            if verdict != "NO TRADE":
                verdict = "BUY" if verdict == "STRONG BUY" else verdict

    if "SELL" in verdict and verdict != "REVERSAL SELL":
        if bear_mom_count < 2:
            mom_msg = f"  !! WEAK MOMENTUM: Only {bear_mom_count}/{total_tfs} TFs have bear momentum. Wait for MACD confirm. !!"
            if verdict == "STRONG SELL":
                verdict = "SELL"
        if below_ema9_count < 2:
            mom_msg += f"\n  !! PRICE STRUCTURE: Only {below_ema9_count}/{total_tfs} TFs below EMA9. Not confirmed. !!"

    # ── Macro / News risk ──
    event_risk = "CLEAR"
    event_note = ""
    if macro_ctx:
        event_risk, event_note = get_event_risk_for_symbol(sym, macro_ctx)
        if event_risk == "HIGH_RISK":
            if "STRONG" in verdict:
                verdict = verdict.replace("STRONG ", "")
            mom_msg += f"\n  !! HIGH-IMPACT NEWS EVENT -- REDUCE SIZE or WAIT !!"
        elif event_risk == "MEDIUM_RISK":
            mom_msg += f"\n  !! UPCOMING NEWS -- consider tighter SL !!"

    # ── Correlation context ──
    corr_msg = ""
    if corr_context:
        corr_msg = corr_context

    # ── Entry quality grade ──
    grade = "C"
    if aligned == "ALIGNED" and (bull_mom_count >= 3 or bear_mom_count >= 3):
        grade = "A"
    elif aligned == "ALIGNED" or (bull_mom_count >= 2 or bear_mom_count >= 2):
        grade = "B"

    if verdict in ("REVERSAL BUY", "REVERSAL SELL"):
        if exh_sell >= 3 or exh_buy >= 3:
            grade = "A"
        else:
            grade = "B"

    # ══════════════════════════════════════════════════════════════════════
    # SIGNAL INTELLIGENCE FILTERS — exhaustion cooldown, bias, whipsaw, persistence
    # ══════════════════════════════════════════════════════════════════════
    intel_msgs = []

    # ── Filter 1: Exhaustion Cooldown (30-min block after exhaustion detected) ──
    if intel["exhaustion_time"] is not None:
        elapsed = (now_dt - intel["exhaustion_time"]).total_seconds() / 60.0
        if elapsed < EXHAUSTION_COOLDOWN_MIN:
            remaining = EXHAUSTION_COOLDOWN_MIN - elapsed
            exh_type = intel["exhaustion_type"]
            if exh_type == "BEAR_EXHAUSTED" and ("SELL" in verdict or verdict == "REVERSAL SELL"):
                intel_msgs.append(
                    f"  !! EXHAUSTION COOLDOWN: BEAR_EXHAUSTED {elapsed:.0f}min ago. "
                    f"SELL blocked for {remaining:.0f}min more. !!"
                )
                verdict = "NO TRADE"
            elif exh_type == "BULL_EXHAUSTED" and ("BUY" in verdict or verdict == "REVERSAL BUY"):
                intel_msgs.append(
                    f"  !! EXHAUSTION COOLDOWN: BULL_EXHAUSTED {elapsed:.0f}min ago. "
                    f"BUY blocked for {remaining:.0f}min more. !!"
                )
                verdict = "NO TRADE"
        else:
            # Cooldown expired — activate post-exhaustion bias if not already set
            if intel["post_exhaustion_bias"] is None and intel["exhaustion_type"] is not None:
                if intel["exhaustion_type"] == "BEAR_EXHAUSTED":
                    intel["post_exhaustion_bias"] = "FAVOR_BUY"
                else:
                    intel["post_exhaustion_bias"] = "FAVOR_SELL"
                intel["post_exhaustion_until"] = now_dt + timedelta(minutes=POST_EXHAUSTION_BIAS_MIN)
            # Clear exhaustion state
            intel["exhaustion_type"] = None
            intel["exhaustion_time"] = None

    # ── Filter 2: Post-Exhaustion Direction Bias (30-min window after cooldown) ──
    if intel["post_exhaustion_bias"] is not None:
        if now_dt < intel["post_exhaustion_until"]:
            bias = intel["post_exhaustion_bias"]
            remaining_bias = (intel["post_exhaustion_until"] - now_dt).total_seconds() / 60.0
            if bias == "FAVOR_BUY" and verdict in ("SELL", "REVERSAL SELL"):
                # Regular SELL blocked — need STRONG SELL to pass
                intel_msgs.append(
                    f"  !! POST-EXHAUSTION BIAS: Recent bottom ({remaining_bias:.0f}min left). "
                    f"Regular SELL blocked — need STRONG SELL. !!"
                )
                verdict = "NO TRADE"
            elif bias == "FAVOR_SELL" and verdict in ("BUY", "REVERSAL BUY"):
                # Regular BUY blocked — need STRONG BUY to pass
                intel_msgs.append(
                    f"  !! POST-EXHAUSTION BIAS: Recent top ({remaining_bias:.0f}min left). "
                    f"Regular BUY blocked — need STRONG BUY. !!"
                )
                verdict = "NO TRADE"
        else:
            # Bias expired — clear
            intel["post_exhaustion_bias"] = None
            intel["post_exhaustion_until"] = None

    # ── Filter 3: Whipsaw Detection (direction flips in rolling window) ──
    # Determine current direction for tracking
    if "BUY" in verdict or verdict == "REVERSAL BUY":
        current_direction = "LONG"
    elif "SELL" in verdict or verdict == "REVERSAL SELL":
        current_direction = "SHORT"
    else:
        current_direction = "FLAT"

    intel["direction_history"].append((now_dt, current_direction))
    # Prune to window
    cutoff = now_dt - timedelta(minutes=WHIPSAW_WINDOW_MIN)
    intel["direction_history"] = [
        (t, d) for t, d in intel["direction_history"] if t >= cutoff
    ]

    # Count LONG<->SHORT flips (ignoring FLAT transitions)
    non_flat = [(t, d) for t, d in intel["direction_history"] if d != "FLAT"]
    flip_count = 0
    for i in range(1, len(non_flat)):
        if non_flat[i][1] != non_flat[i - 1][1]:
            flip_count += 1

    if flip_count > WHIPSAW_FLIP_THRESHOLD:
        intel["is_choppy"] = True
        if verdict != "NO TRADE":
            intel_msgs.append(
                f"  !! WHIPSAW: {flip_count} direction flips in last {WHIPSAW_WINDOW_MIN}min. "
                f"Market is CHOPPY — all entries blocked. !!"
            )
            verdict = "NO TRADE"
    else:
        intel["is_choppy"] = False

    # ── Filter 4: Signal Persistence (require 3 consecutive same-direction scans) ──
    if current_direction == intel["last_direction"]:
        intel["consecutive_count"] += 1
    else:
        intel["consecutive_count"] = 1
        intel["last_direction"] = current_direction

    signal_confirmed = (
        intel["consecutive_count"] >= PERSISTENCE_SCANS_REQUIRED
        or current_direction == "FLAT"
    )

    if not signal_confirmed and verdict != "NO TRADE":
        intel_msgs.append(
            f"  ~~ FORMING ({intel['consecutive_count']}/{PERSISTENCE_SCANS_REQUIRED} scans) "
            f"— signal not yet confirmed ~~"
        )

    # ── Signal change detection ──
    pf = os.path.join(PREV_DIR, f"{sym}.txt")
    prev_verdict = ""
    try:
        with open(pf) as f:
            prev_verdict = f.read().strip()
    except FileNotFoundError:
        pass
    try:
        with open(pf, "w") as f:
            f.write(verdict)
    except Exception:
        pass
    change_str = ""
    if prev_verdict and prev_verdict != verdict:
        change_str = f"  ** SIGNAL CHANGED: {prev_verdict} -> {verdict} **"

    # ── v7: Indicator ratings (use M15 as reference TF) ──
    ref_tf = results.get("M15") or results.get("M5") or {}
    ind_ratings = None
    if ref_tf and verdict != "NO TRADE":
        direction = "BUY" if "BUY" in verdict else "SELL"
        ind_ratings = rate_indicators(ref_tf, direction, h1_fvg, session_name, event_risk)
        lines.append("")
        lines.append(f"  INDICATOR RATINGS:")
        for name, score in ind_ratings["ratings"].items():
            bar = "\u2588" * score + "\u2591" * (10 - score)
            lbl = ind_ratings["labels"].get(name, "")
            lines.append(f"    {name:<14s} {bar} {score:>2}/10  {lbl}")
        lines.append(f"    {'OVERALL':<14s} {'─'*10} {ind_ratings['overall']:>3}/100  [{ind_ratings['grade']}]")

    # ── Entry levels (using H1 ATR + symbol profiles + v7 lot sizing) ──
    ref = results.get("M5") or results.get("M15") or results.get("M1") or {}
    close = ref.get("close", 0)
    profile = SYMBOL_PROFILES.get(sym, _DEFAULT_PROFILE)
    pv = get_pip_value(sym)

    lines.append("")
    lines.append(f"  >>> {verdict}  (weighted:{adj_score:+.1f}  raw:{raw_total:+d})  [{aligned}]  Grade:{grade}  Session:{session_name}")
    if os_count >= 2:
        lines.append(f"      OS:{os_count}/{total_tfs}  Exhausted:{exh_sell}/{total_tfs}  BullMom:{bull_mom_count}/{total_tfs}")
    if ob_count >= 2:
        lines.append(f"      OB:{ob_count}/{total_tfs}  Exhausted:{exh_buy}/{total_tfs}  BearMom:{bear_mom_count}/{total_tfs}")
    if htf_msg:
        lines.append(htf_msg)
    if extreme_msg:
        lines.append(extreme_msg)
    if fvg_msg:
        lines.append(fvg_msg)
    if veto_msg:
        lines.append(veto_msg)
    if mom_msg:
        lines.append(mom_msg)
    if corr_msg:
        lines.append(corr_msg)
    if event_note:
        lines.append(f"  {event_note}")
    if change_str:
        lines.append(change_str)
    for im in intel_msgs:
        lines.append(im)

    entry_levels = None
    if verdict == "REVERSAL BUY" and close and h1_atr:
        entry_levels = compute_sl_tp(sym, close, h1_atr, "BUY", is_reversal=True, trend_grade=grade)
        lv = entry_levels
        dur = lv["duration"]
        lines.append(f"      REV BUY @ {fmt(close,d)}   SL:{fmt(lv['sl'],d)}   TP1:{fmt(lv['tp1'],d)}   TP2:{fmt(lv['tp2'],d)}   TP3:{fmt(lv['tp3'],d)}")
        lines.append(f"      LOT: {lv['lot']:.2f}  (Risk: ${lv['actual_risk']:.2f} at SL)  {lv['lot_warning']}")
        lines.append(f"      RISK: -${lv['risk_dollars']:.2f} ({fmt(lv['sl_dist'],d)} pts)  |  TP1: +${lv['tp1_dollars']:.0f}  TP2: +${lv['tp2_dollars']:.0f}  TP3: +${lv['tp3_dollars']:.0f}  |  R:R 1:{lv['rr1']:.1f}/{lv['rr2']:.1f}/{lv['rr3']:.1f}")
        lines.append(f"      HOLD: {dur['tp1_label']} (TP1)  {dur['tp2_label']} (TP2)  {dur['tp3_label']} (TP3)")
        lines.append(f"      (H1 ATR: {fmt(h1_atr,d)}  |  ${pv:.2f}/pt  |  {lv['lot']:.2f} lot)")
    elif verdict == "REVERSAL SELL" and close and h1_atr:
        entry_levels = compute_sl_tp(sym, close, h1_atr, "SELL", is_reversal=True, trend_grade=grade)
        lv = entry_levels
        dur = lv["duration"]
        lines.append(f"      REV SELL @ {fmt(close,d)}   SL:{fmt(lv['sl'],d)}   TP1:{fmt(lv['tp1'],d)}   TP2:{fmt(lv['tp2'],d)}   TP3:{fmt(lv['tp3'],d)}")
        lines.append(f"      LOT: {lv['lot']:.2f}  (Risk: ${lv['actual_risk']:.2f} at SL)  {lv['lot_warning']}")
        lines.append(f"      RISK: -${lv['risk_dollars']:.2f} ({fmt(lv['sl_dist'],d)} pts)  |  TP1: +${lv['tp1_dollars']:.0f}  TP2: +${lv['tp2_dollars']:.0f}  TP3: +${lv['tp3_dollars']:.0f}  |  R:R 1:{lv['rr1']:.1f}/{lv['rr2']:.1f}/{lv['rr3']:.1f}")
        lines.append(f"      HOLD: {dur['tp1_label']} (TP1)  {dur['tp2_label']} (TP2)  {dur['tp3_label']} (TP3)")
        lines.append(f"      (H1 ATR: {fmt(h1_atr,d)}  |  ${pv:.2f}/pt  |  {lv['lot']:.2f} lot)")
    elif "BUY" in verdict and close and h1_atr:
        entry_levels = compute_sl_tp(sym, close, h1_atr, "BUY", trend_grade=grade)
        lv = entry_levels
        dur = lv["duration"]
        lines.append(f"      BUY  @ {fmt(close,d)}   SL:{fmt(lv['sl'],d)}   TP1:{fmt(lv['tp1'],d)}   TP2:{fmt(lv['tp2'],d)}   TP3:{fmt(lv['tp3'],d)}")
        lines.append(f"      LOT: {lv['lot']:.2f}  (Risk: ${lv['actual_risk']:.2f} at SL)  {lv['lot_warning']}")
        lines.append(f"      RISK: -${lv['risk_dollars']:.2f} ({fmt(lv['sl_dist'],d)} pts)  |  TP1: +${lv['tp1_dollars']:.0f}  TP2: +${lv['tp2_dollars']:.0f}  TP3: +${lv['tp3_dollars']:.0f}  |  R:R 1:{lv['rr1']:.1f}/{lv['rr2']:.1f}/{lv['rr3']:.1f}")
        lines.append(f"      HOLD: {dur['tp1_label']} (TP1)  {dur['tp2_label']} (TP2)  {dur['tp3_label']} (TP3)")
        lines.append(f"      (H1 ATR: {fmt(h1_atr,d)}  |  ${pv:.2f}/pt  |  {lv['lot']:.2f} lot)")
    elif "SELL" in verdict and close and h1_atr:
        entry_levels = compute_sl_tp(sym, close, h1_atr, "SELL", trend_grade=grade)
        lv = entry_levels
        dur = lv["duration"]
        lines.append(f"      SELL @ {fmt(close,d)}   SL:{fmt(lv['sl'],d)}   TP1:{fmt(lv['tp1'],d)}   TP2:{fmt(lv['tp2'],d)}   TP3:{fmt(lv['tp3'],d)}")
        lines.append(f"      LOT: {lv['lot']:.2f}  (Risk: ${lv['actual_risk']:.2f} at SL)  {lv['lot_warning']}")
        lines.append(f"      RISK: -${lv['risk_dollars']:.2f} ({fmt(lv['sl_dist'],d)} pts)  |  TP1: +${lv['tp1_dollars']:.0f}  TP2: +${lv['tp2_dollars']:.0f}  TP3: +${lv['tp3_dollars']:.0f}  |  R:R 1:{lv['rr1']:.1f}/{lv['rr2']:.1f}/{lv['rr3']:.1f}")
        lines.append(f"      HOLD: {dur['tp1_label']} (TP1)  {dur['tp2_label']} (TP2)  {dur['tp3_label']} (TP3)")
        lines.append(f"      (H1 ATR: {fmt(h1_atr,d)}  |  ${pv:.2f}/pt  |  {lv['lot']:.2f} lot)")
    else:
        lines.append(f"      -- No entry --")

    # ── v7: Trade management section ──
    if entry_levels and close and h1_atr:
        lv = entry_levels
        lines.append(f"  {'─' * 50}")
        lines.append(f"  TRADE MANAGEMENT:")
        if "BUY" in verdict or verdict == "REVERSAL BUY":
            tight_sl = close - lv["sl_dist"] * 0.5
            lines.append(f"    EXIT if M15 close below {fmt(lv['sl'],d)}")
            lines.append(f"    TIGHTEN SL to {fmt(tight_sl,d)} if price stalls")
            lines.append(f"    MOVE SL to breakeven ({fmt(close,d)}) at +${lv['tp1_dollars']*0.33:.0f}")
            lines.append(f"    TAKE 33% at TP1 ({fmt(lv['tp1'],d)}), 33% at TP2 ({fmt(lv['tp2'],d)}), let rest ride to TP3 ({fmt(lv['tp3'],d)})")
        elif "SELL" in verdict or verdict == "REVERSAL SELL":
            tight_sl = close + lv["sl_dist"] * 0.5
            lines.append(f"    EXIT if M15 close above {fmt(lv['sl'],d)}")
            lines.append(f"    TIGHTEN SL to {fmt(tight_sl,d)} if price stalls")
            lines.append(f"    MOVE SL to breakeven ({fmt(close,d)}) at +${lv['tp1_dollars']*0.33:.0f}")
            lines.append(f"    TAKE 33% at TP1 ({fmt(lv['tp1'],d)}), 33% at TP2 ({fmt(lv['tp2'],d)}), let rest ride to TP3 ({fmt(lv['tp3'],d)})")

    # ── v7: FVG entry zone ──
    if entry_levels and close:
        lv = entry_levels
        lines.append(f"  {'─' * 50}")
        if "BUY" in verdict or verdict == "REVERSAL BUY":
            nb = h1_fvg.get("nearest_bull")
            if nb:
                lines.append(f"  FVG ENTRY: Bullish FVG at {fmt(nb['bottom'],d)}-{fmt(nb['top'],d)} (ideal buy zone)")
            else:
                lines.append(f"  FVG ENTRY: No bullish FVG — enter at current price with caution")
        elif "SELL" in verdict or verdict == "REVERSAL SELL":
            nb = h1_fvg.get("nearest_bear")
            if nb:
                lines.append(f"  FVG ENTRY: Bearish FVG at {fmt(nb['bottom'],d)}-{fmt(nb['top'],d)} (ideal sell zone)")
            else:
                lines.append(f"  FVG ENTRY: No bearish FVG — enter at current price with caution")

    # ── Scenario analysis (for active signals only) ──
    if entry_levels and close and h1_atr:
        lv = entry_levels
        sr_lo, sr_hi = profile["typical_session_range"]
        lines.append(f"  SCENARIOS ({lv['lot']:.2f} lot, 100x leverage, ${pv:.2f}/pt)")
        if "BUY" in verdict or verdict == "REVERSAL BUY":
            lines.append(f"  BULL: holds above {fmt(lv['sl'],d)} -> {fmt(lv['tp1'],d)}/{fmt(lv['tp2'],d)}/{fmt(lv['tp3'],d)}  (+${lv['tp1_dollars']:.0f}/+${lv['tp2_dollars']:.0f}/+${lv['tp3_dollars']:.0f})")
            lines.append(f"  BEAR: breaks below {fmt(lv['sl'],d)} -> exit, max loss ${lv['actual_risk']:.0f}")
        elif "SELL" in verdict or verdict == "REVERSAL SELL":
            lines.append(f"  BEAR: holds below {fmt(lv['sl'],d)} -> {fmt(lv['tp1'],d)}/{fmt(lv['tp2'],d)}/{fmt(lv['tp3'],d)}  (+${lv['tp1_dollars']:.0f}/+${lv['tp2_dollars']:.0f}/+${lv['tp3_dollars']:.0f})")
            lines.append(f"  BULL: breaks above {fmt(lv['sl'],d)} -> exit, max loss ${lv['actual_risk']:.0f}")
        lines.append(f"  SESSION: ${sr_lo:.0f}-${sr_hi:.0f} move from {fmt(close,d)} -> up {fmt(close+sr_lo,d)}-{fmt(close+sr_hi,d)} / dn {fmt(close-sr_hi,d)}-{fmt(close-sr_lo,d)}")

    return {
        "verdict": verdict, "raw_total": raw_total, "weighted": adj_score,
        "aligned": aligned, "grade": grade, "lines": lines,
        "os_count": os_count, "ob_count": ob_count,
        "results": results, "event_risk": event_risk,
        "htf_bias": htf_bias, "htf_score": htf_score,
        "h1_atr": h1_atr, "entry_levels": entry_levels,
        "h1_fvg": h1_fvg, "extreme_status": extreme_status,
        "ind_ratings": ind_ratings,
        "signal_confirmed": signal_confirmed,
        "consecutive_count": intel["consecutive_count"],
        "is_choppy": intel["is_choppy"],
    }


# ── Correlation engine ──
def apply_correlation(sym_results):
    """Cross-check correlated pairs. If leader and follower disagree, downgrade both."""
    notes = {}
    for group_name, group in CORR_GROUPS.items():
        leader = group["leader"]
        follower = group["follower"]
        lr = sym_results.get(leader, {})
        fr = sym_results.get(follower, {})
        lv = lr.get("verdict", "NO TRADE")
        fv = fr.get("verdict", "NO TRADE")

        # Direction extraction
        def direction(v):
            if "BUY" in v:
                return "LONG"
            elif "SELL" in v:
                return "SHORT"
            return "FLAT"

        ld = direction(lv)
        fd = direction(fv)

        if ld != "FLAT" and fd != "FLAT" and ld == fd:
            # Confirmed — both agree
            msg = f"  [CORR] {group_name}: {leader}={ld} + {follower}={fd} -> CONFIRMED (both agree)"
            notes[leader] = msg
            notes[follower] = msg
        elif ld != "FLAT" and fd == "FLAT":
            # Leader has signal, follower neutral — leader leads
            msg = f"  [CORR] {group_name}: {leader}={ld}, {follower}=FLAT -> Leader signal, follower may follow"
            notes[leader] = msg
            notes[follower] = f"  [CORR] {group_name}: {leader} is {ld} -> watch for follower to align"
        elif ld == "FLAT" and fd != "FLAT":
            msg = f"  [CORR] {group_name}: {leader}=FLAT but {follower}={fd} -> Follower signal without leader. CAUTION."
            notes[follower] = msg
            notes[leader] = f"  [CORR] {group_name}: {follower} is {fd} but leader FLAT -> divergence"
        elif ld != "FLAT" and fd != "FLAT" and ld != fd:
            # DIVERGENCE — they disagree. Big warning.
            msg = f"  [CORR] !! {group_name} DIVERGENCE: {leader}={ld} vs {follower}={fd} !! REDUCE SIZE or SKIP !!"
            notes[leader] = msg
            notes[follower] = msg
            # Downgrade both to weaker signals
            if "STRONG" in lv:
                sym_results[leader]["verdict"] = lv.replace("STRONG ", "")
                sym_results[leader]["grade"] = "C"
            if "STRONG" in fv:
                sym_results[follower]["verdict"] = fv.replace("STRONG ", "")
                sym_results[follower]["grade"] = "C"

    return notes


# ── Dashboard ──
def run_scan(scan_num):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    session_name, session_mult = get_session()
    out = []
    out.append("")
    out.append("=" * 95)
    out.append(f"  PRO AGENT v7  |  Scan #{scan_num}  |  {now}  |  Session: {session_name} (x{session_mult})")
    out.append("=" * 95)

    # Phase 0: Fetch macro/news context
    macro_ctx = get_macro_context_for_scan()

    # Phase 1: Analyze all symbols independently (with macro awareness)
    sym_results = {}
    for sym in SYMBOLS:
        sym_results[sym] = analyze_symbol(sym, macro_ctx=macro_ctx)

    # Phase 2: Apply correlation checks
    corr_notes = apply_correlation(sym_results)

    # Phase 3: Output with correlation context
    dashboard = []
    for sym in SYMBOLS:
        sr = sym_results[sym]
        out.append("")
        # Inject correlation note into output
        if sym in corr_notes:
            sr["lines"].append(corr_notes[sym])
        out.extend(sr["lines"])
        dashboard.append((sym, sr["verdict"], sr["weighted"], sr["aligned"], sr["grade"],
                          sr.get("htf_bias", "?"), sr.get("entry_levels"), sr.get("h1_fvg", {}),
                          sr.get("signal_confirmed", True), sr.get("consecutive_count", 0),
                          sr.get("is_choppy", False)))

    # ── SUMMARY DASHBOARD (v7: lot + FVG columns + signal status) ──
    out.append("")
    out.append("=" * 95)
    out.append(f"  DASHBOARD  |  {now}  |  {session_name}")
    out.append("=" * 95)
    out.append(f"  {'Symbol':<10} {'Signal':<18} {'WScore':>7} {'Grade':>5}  {'HTF':<15} {'Lot':>5} {'Status':<10} {'Align':<8}  Action")
    out.append(f"  {'-'*10} {'-'*18} {'-'*7} {'-'*5}  {'-'*15} {'-'*5} {'-'*10} {'-'*8}  {'-'*28}")

    best_buy = None
    best_sell = None

    for sym, verdict, wscore, aligned, grade, htf_bias, entry_lv, fvg_data, sig_confirmed, consec, choppy in dashboard:
        if choppy and verdict != "NO TRADE":
            action = "!! CHOPPY -- avoid"
            status_str = "CHOPPY"
        elif not sig_confirmed and verdict != "NO TRADE":
            action = f"~~ FORMING ({consec}/{PERSISTENCE_SCANS_REQUIRED} scans)"
            status_str = f"FORM {consec}/{PERSISTENCE_SCANS_REQUIRED}"
        elif verdict == "REVERSAL BUY":
            action = ">> REV LONG (OS bounce)"
            status_str = "OK"
        elif verdict == "REVERSAL SELL":
            action = ">> REV SHORT (OB reject)"
            status_str = "OK"
        elif "BUY" in verdict:
            action = ">> ENTER LONG"
            status_str = "OK"
        elif "SELL" in verdict:
            action = ">> ENTER SHORT"
            status_str = "OK"
        else:
            action = "   Wait"
            status_str = "--"

        # Lot size from entry_levels
        lot_str = f"{entry_lv['lot']:.2f}" if entry_lv else " --- "

        # Track best — only confirmed + non-choppy signals qualify for TOP PICKS
        is_actionable = sig_confirmed and not choppy
        if is_actionable and ("BUY" in verdict or verdict == "REVERSAL BUY"):
            if best_buy is None or wscore > best_buy[2]:
                best_buy = (sym, verdict, wscore, grade)
        if is_actionable and ("SELL" in verdict or verdict == "REVERSAL SELL"):
            if best_sell is None or wscore < best_sell[2]:
                best_sell = (sym, verdict, wscore, grade)

        grade_str = f"[{grade}]" if grade == "A" else f" {grade} "
        out.append(f"  {sym:<10} {verdict:<18} {wscore:>+7.1f} {grade_str:>5}  {htf_bias:<15} {lot_str:>5} {status_str:<10} {aligned:<8}  {action}")

    out.append("")
    out.append("-" * 95)
    if best_buy or best_sell:
        picks = []
        if best_buy:
            picks.append(f"BUY {best_buy[0]} ({best_buy[3]}-grade, {best_buy[2]:+.1f})")
        if best_sell:
            picks.append(f"SELL {best_sell[0]} ({best_sell[3]}-grade, {best_sell[2]:+.1f})")
        out.append(f"  TOP PICKS: {' | '.join(picks)}")
    else:
        out.append(f"  NO CLEAR TRADES -- PATIENCE IS A POSITION")
    out.append("-" * 95)

    # Correlation summary
    for group_name, group in CORR_GROUPS.items():
        l, f = group["leader"], group["follower"]
        lv = sym_results.get(l, {}).get("verdict", "?")
        fv = sym_results.get(f, {}).get("verdict", "?")
        status = "AGREE" if lv == fv else ("DIVERGE" if lv != "NO TRADE" and fv != "NO TRADE" and lv != fv else "PARTIAL")
        out.append(f"  {group_name}: {l}={lv}  {f}={fv}  [{status}]")

    # ── MACRO / NEWS SECTION ──
    out.append("")
    out.append(f"  --- MACRO / NEWS ({datetime.now(timezone.utc).strftime('%H:%M UTC')}) ---")

    # Global imminent warnings
    if macro_ctx.get("warnings"):
        for w in macro_ctx["warnings"]:
            out.append(f"  {w}")
    else:
        out.append(f"  No imminent high-impact events.")

    # Upcoming events in next 12 hours
    events = macro_ctx.get("events", [])
    if events:
        shown = 0
        for evt in events:
            if evt["hours_until"] > 0 and shown < 6:
                impact_tag = "*" if evt["impact"] == "HIGH" else " "
                fc = f" (Fcst:{evt['forecast']} Prev:{evt['previous']})" if evt.get("forecast") else ""
                hrs = evt["hours_until"]
                if hrs < 1:
                    time_lbl = f"{hrs*60:.0f}min"
                else:
                    time_lbl = f"{hrs:.1f}hr"
                affected = [s for s in SYMBOLS if event_affects_symbol(evt["title"], s)]
                sym_tag = f" [{','.join(affected)}]" if affected else ""
                out.append(f"  {impact_tag} {evt['time']}  {evt['country']:3s}  {evt['title'][:45]:<45s}  {evt['impact']:<6s}  ~{time_lbl}{fc}{sym_tag}")
                shown += 1
        if shown == 0:
            out.append(f"  No upcoming events in next 12 hours.")
    else:
        out.append(f"  Calendar unavailable (offline or weekend).")

    # Per-symbol event risk summary
    risk_syms = []
    for sym in SYMBOLS:
        er = sym_results[sym].get("event_risk", "CLEAR")
        if er != "CLEAR":
            risk_syms.append(f"{sym}={er}")
    if risk_syms:
        out.append(f"  EVENT RISK: {', '.join(risk_syms)}")

    # ── v7: TRENDING NEWS from RSS ──
    out.append("")
    out.append(f"  --- LATEST NEWS ---")
    try:
        news = get_trending_news()
        if news:
            for item in news[:5]:
                sym_tag = f" [{','.join(item['symbols'])}]" if item.get("symbols") else ""
                sentiment = item.get("sentiment", "NEUTRAL")
                out.append(f"    [{sentiment}] \"{item['title'][:60]}\" -- {item['source']}{sym_tag}")
        else:
            out.append(f"    No relevant market news at this time.")
    except Exception:
        out.append(f"    News feeds unavailable.")

    next_time = datetime.fromtimestamp(time.time() + INTERVAL).strftime("%H:%M:%S")
    out.append(f"  Next scan at {next_time} (every {INTERVAL}s)")
    out.append("=" * 95)

    return "\n".join(out)


# ── Main ──
def main():
    print("")
    print("  +===========================================================+")
    print("  |  PRO TRADING AGENT v7 -- $50M Strategist Upgrade          |")
    print("  |  + HTF TREND FILTER: H1/H4 sets direction, LTF = timing  |")
    print("  |  + FVG ENTRIES: Fair Value Gap detection for precision     |")
    print("  |  + RISK-BASED LOT SIZING: $50-60 max risk per trade       |")
    print("  |  + INDICATOR RATINGS: 10 factors rated 1-10 each          |")
    print("  |  + TRADE MANAGEMENT: SL trail, partial TP, duration est   |")
    print("  |  + EXTREME PRICE FILTER: Block buys at highs/sells lows   |")
    print("  |  + MACRO/NEWS: Calendar + RSS feeds + driver matching     |")
    print("  |  + Correlation Groups | Session Awareness | Chop Filter   |")
    print("  |  + SIGNAL INTEL: Exhaustion cooldown, whipsaw, persistence|")
    print("  |  Symbols: XAUUSD XAGUSD BTCUSD ETHUSD UKOIL USOIL       |")
    print("  |  Refresh: Every 1 minute  |  Ctrl+C to stop              |")
    print("  +===========================================================+")
    print("")

    if not mt5.initialize():
        print("  FAILED to connect to MT5.")
        sys.exit(1)

    # Show contract sizes + lot sizing info from MT5
    print(f"  RISK CONFIG: Max ${MAX_RISK_DOLLARS:.0f}/trade | Min ${MIN_PROFIT_DOLLARS:.0f} TP1 target | {INTERVAL}s scan")
    print("  CONTRACT SIZES & LOT SIZING (from MT5):")
    for sym in SYMBOLS:
        info = mt5.symbol_info(sym)
        if info is not None:
            cs = info.trade_contract_size
            pv = cs * 0.01
            vs = info.volume_step
            print(f"    {sym:<10} contract={cs:>10.2f}  0.01lot=${pv:.2f}/pt  vol_step={vs}  vol_min={info.volume_min}")
        else:
            print(f"    {sym:<10} NOT FOUND in MT5")
    print("")

    scan_num = 0
    try:
        while True:
            scan_num += 1
            output = run_scan(scan_num)
            print(output)
            sys.stdout.flush()

            for remaining in range(INTERVAL, 0, -1):
                m, s = divmod(remaining, 180)
                print(f"\r  Next scan in {m:02d}:{s:02d}  ", end="", flush=True)
                time.sleep(1)
            print("")

    except KeyboardInterrupt:
        print("\n\n  Agent stopped.")
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
