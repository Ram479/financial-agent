"""Aggregate analysis across multiple timeframes (M1 through D1).

Enhanced with Smart Money Concepts, Fibonacci, divergence, candlestick patterns,
market structure, and VWAP analysis for maximum confluence.
"""

import pandas as pd

from src.mt5.data import get_all_timeframe_candles
from src.analysis.indicators import compute_all_indicators, get_latest_indicators
from src.analysis.support_resistance import find_support_resistance
from src.analysis.fibonacci import get_fibonacci_zones
from src.analysis.candlestick_patterns import detect_all_patterns
from src.analysis.divergence import get_divergence_score
from src.analysis.market_structure import analyze_market_structure
from src.analysis.smart_money import get_smart_money_score
from src.analysis.vwap import get_vwap_bias
from src.utils.constants import (
    TIMEFRAME_WEIGHTS, BIAS_BULLISH, BIAS_BEARISH, BIAS_NEUTRAL,
    RSI_OVERBOUGHT, RSI_OVERSOLD,
)
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def analyze_single_timeframe(df: pd.DataFrame) -> dict:
    """Analyze a single timeframe and return bias + indicators.

    Returns:
        Dict with 'bias' (-1 to 1), 'indicators', 'sr_levels',
        'candlestick_patterns', 'divergence', 'vwap_bias'
    """
    df = compute_all_indicators(df)
    indicators = get_latest_indicators(df)
    sr_levels = find_support_resistance(df)
    candle_patterns = detect_all_patterns(df)
    vwap_data = get_vwap_bias(df)

    if not indicators:
        return {
            "bias": 0.0, "indicators": {}, "sr_levels": sr_levels,
            "candlestick_patterns": candle_patterns, "vwap_bias": vwap_data,
        }

    score = 0.0
    signals_counted = 0

    close = indicators.get("close", 0)

    # EMA alignment: fast > slow > trend = bullish
    ema_fast = indicators.get("ema_fast")
    ema_slow = indicators.get("ema_slow")
    ema_trend = indicators.get("ema_trend")

    if ema_fast and ema_slow and ema_trend:
        if ema_fast > ema_slow > ema_trend:
            score += 1.0
        elif ema_fast < ema_slow < ema_trend:
            score -= 1.0
        signals_counted += 1

    # Price vs SMA 200
    sma_200 = indicators.get("sma_200")
    if sma_200 and close:
        if close > sma_200:
            score += 0.5
        else:
            score -= 0.5
        signals_counted += 1

    # RSI
    rsi = indicators.get("rsi")
    if rsi:
        if rsi < RSI_OVERSOLD:
            score += 0.8
        elif rsi > RSI_OVERBOUGHT:
            score -= 0.8
        elif rsi > 50:
            score += 0.3
        else:
            score -= 0.3
        signals_counted += 1

    # MACD
    macd_hist = indicators.get("macd_hist")
    macd_hist_prev = indicators.get("macd_hist_prev")
    if macd_hist is not None:
        if macd_hist > 0:
            score += 0.6
        else:
            score -= 0.6
        if macd_hist_prev is not None:
            if macd_hist > macd_hist_prev:
                score += 0.3
            else:
                score -= 0.3
        signals_counted += 1

    # Bollinger Bands
    bb_lower = indicators.get("bb_lower")
    bb_upper = indicators.get("bb_upper")
    if bb_lower and bb_upper and close:
        bb_range = bb_upper - bb_lower
        if bb_range > 0:
            position = (close - bb_lower) / bb_range
            if position < 0.2:
                score += 0.5
            elif position > 0.8:
                score -= 0.5
        signals_counted += 1

    # VWAP bias
    if vwap_data.get("score", 0) != 0:
        score += vwap_data["score"] * 0.4
        signals_counted += 1

    # Candlestick pattern bias
    if candle_patterns.get("score", 0) != 0:
        score += candle_patterns["score"] * 0.3
        signals_counted += 1

    # Normalize score to -1 to 1 range
    if signals_counted > 0:
        normalized = score / (signals_counted * 0.8)
        normalized = max(-1.0, min(1.0, normalized))
    else:
        normalized = 0.0

    return {
        "bias": normalized,
        "indicators": indicators,
        "sr_levels": sr_levels,
        "candlestick_patterns": candle_patterns,
        "vwap_bias": vwap_data,
    }


def analyze_multi_timeframe(symbol: str) -> dict:
    """Run full multi-timeframe analysis for a symbol.

    Enhanced with Smart Money, Fibonacci, divergence, market structure,
    and VWAP for maximum confluence.

    Returns:
        Dict with:
        - 'overall_bias': BULLISH/BEARISH/NEUTRAL
        - 'confidence': 0.0 to 1.0
        - 'weighted_score': -1.0 to 1.0
        - 'timeframes': per-timeframe analysis results
        - 'sr_levels': combined S/R from H1 and H4
        - 'market_structure': HH/HL/LH/LL, BoS, ChoCH
        - 'fibonacci': retracements, extensions, golden pocket
        - 'smart_money_score': 0.0 to 1.0 for each direction
        - 'divergence_score': 0.0 to 1.0
        - 'candlestick_patterns': detected patterns
        - 'session_info': current trading session
    """
    candles = get_all_timeframe_candles(symbol)

    if not candles:
        logger.error("No candle data available for %s", symbol)
        return {
            "overall_bias": BIAS_NEUTRAL,
            "confidence": 0.0,
            "weighted_score": 0.0,
            "timeframes": {},
            "sr_levels": {"support": [], "resistance": []},
            "market_structure": {},
            "fibonacci": {},
            "smart_money_score": 0.0,
            "divergence_score": 0.0,
            "candlestick_patterns": {"patterns": [], "score": 0.0},
        }

    tf_results = {}
    weighted_sum = 0.0
    weight_total = 0.0

    for tf_key, df in candles.items():
        analysis = analyze_single_timeframe(df)
        tf_results[tf_key] = analysis

        weight = TIMEFRAME_WEIGHTS.get(tf_key, 0.0)
        weighted_sum += analysis["bias"] * weight
        weight_total += weight

    # Calculate weighted score
    if weight_total > 0:
        weighted_score = weighted_sum / weight_total
    else:
        weighted_score = 0.0

    # Determine bias
    if weighted_score > 0.15:
        overall_bias = BIAS_BULLISH
    elif weighted_score < -0.15:
        overall_bias = BIAS_BEARISH
    else:
        overall_bias = BIAS_NEUTRAL

    confidence = min(abs(weighted_score), 1.0)

    # Combine S/R levels from H1, H4, D1
    combined_support = []
    combined_resistance = []
    for tf in ["H4", "H1", "D1"]:
        if tf in tf_results:
            sr = tf_results[tf].get("sr_levels", {})
            combined_support.extend(sr.get("support", []))
            combined_resistance.extend(sr.get("resistance", []))

    combined_support = sorted(set(combined_support), reverse=True)[:5]
    combined_resistance = sorted(set(combined_resistance))[:5]

    # --- Advanced Analysis Layers ---

    # Market Structure (on H4 — best for structure)
    market_structure = {}
    if "H4" in candles:
        market_structure = analyze_market_structure(candles["H4"])
    elif "H1" in candles:
        market_structure = analyze_market_structure(candles["H1"])

    # Fibonacci (on H4 for swing detection)
    fibonacci = {}
    if "H4" in candles:
        fibonacci = get_fibonacci_zones(candles["H4"])
    elif "H1" in candles:
        fibonacci = get_fibonacci_zones(candles["H1"])

    # Smart Money Concepts (on H1 for OBs/FVGs)
    smc_score = 0.0
    direction_for_smc = "BUY" if overall_bias == BIAS_BULLISH else "SELL"
    if "H1" in candles:
        smc_score = get_smart_money_score(candles["H1"], direction_for_smc)

    # Divergence (on H1 — most reliable timeframe for divergence)
    div_score = 0.0
    if "H1" in candles:
        h1_df = candles["H1"].copy()
        h1_df = compute_all_indicators(h1_df)
        div_score = get_divergence_score(h1_df, direction_for_smc)

    # Candlestick patterns (on M15 for entry confirmation)
    candle_patterns = {"patterns": [], "score": 0.0}
    if "M15" in tf_results:
        candle_patterns = tf_results["M15"].get("candlestick_patterns", candle_patterns)

    result = {
        "overall_bias": overall_bias,
        "confidence": confidence,
        "weighted_score": weighted_score,
        "timeframes": tf_results,
        "sr_levels": {
            "support": combined_support,
            "resistance": combined_resistance,
        },
        "market_structure": market_structure,
        "fibonacci": fibonacci,
        "smart_money_score": smc_score,
        "divergence_score": div_score,
        "candlestick_patterns": candle_patterns,
    }

    logger.info(
        "Multi-TF analysis for %s: bias=%s conf=%.0f%% score=%.3f "
        "struct=%s fib_gp=%s smc=%.2f div=%.2f patterns=%s",
        symbol, overall_bias, confidence * 100, weighted_score,
        market_structure.get("trend", "?"),
        fibonacci.get("in_golden_pocket", False),
        smc_score, div_score,
        candle_patterns.get("patterns", []),
    )

    return result
