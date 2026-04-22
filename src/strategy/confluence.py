"""Score indicator alignment (confluence) for trade signals.

Enhanced with Smart Money Concepts, Fibonacci, divergence, candlestick patterns,
market structure, VWAP, and session quality scoring.
"""

from src.utils.constants import (
    RSI_OVERBOUGHT, RSI_OVERSOLD,
    BIAS_BULLISH, BIAS_BEARISH,
)
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def score_confluence(analysis: dict, direction: str, is_pullback: bool = False) -> float:
    """Calculate confluence score (0.0 to 1.0) for a trade direction.

    10-factor weighted confluence system:
    1. Overall bias alignment          (weight: 2.5)
    2. Higher TF trend agreement       (weight: 2.5)
    3. Lower TF entry signal           (weight: 1.5)
    4. RSI confirmation                (weight: 1.5)
    5. MACD confirmation               (weight: 1.5)
    6. S/R level proximity             (weight: 1.5)
    7. Market structure (HH/HL/LH/LL)  (weight: 2.0) NEW
    8. Smart Money Concepts            (weight: 1.5) NEW
    9. Fibonacci golden pocket          (weight: 1.5) NEW
    10. Divergence + candlestick       (weight: 1.5) NEW
    """
    scores = []
    weights = []

    # 1. Overall bias alignment (weight: 2.5)
    bias = analysis.get("overall_bias", "NEUTRAL")
    if direction == "BUY" and bias == BIAS_BULLISH:
        scores.append(1.0)
    elif direction == "SELL" and bias == BIAS_BEARISH:
        scores.append(1.0)
    elif bias == "NEUTRAL" and is_pullback:
        # Valid pullback entry: D1 trend confirmed but lower TFs pulling back
        # Don't penalize — this is actually a good entry pattern
        scores.append(0.7)
    elif bias == "NEUTRAL":
        scores.append(0.3)
    else:
        scores.append(0.0)
    weights.append(2.5)

    # 2. Higher timeframe agreement (D1 + H4) (weight: 2.5)
    htf_score = _check_higher_tf_alignment(analysis, direction)
    scores.append(htf_score)
    weights.append(2.5)

    # 3. Lower timeframe entry signal (M15 + M5) (weight: 1.5)
    ltf_score = _check_lower_tf_entry(analysis, direction)
    scores.append(ltf_score)
    weights.append(1.5)

    # 4. RSI confirmation (weight: 1.5)
    rsi_score = _check_rsi(analysis, direction)
    scores.append(rsi_score)
    weights.append(1.5)

    # 5. MACD confirmation (weight: 1.5)
    macd_score = _check_macd(analysis, direction)
    scores.append(macd_score)
    weights.append(1.5)

    # 6. S/R level proximity (weight: 1.5)
    sr_score = _check_sr_proximity(analysis, direction)
    scores.append(sr_score)
    weights.append(1.5)

    # 7. Market structure — HH/HL/LH/LL + BoS/ChoCH (weight: 2.0)
    structure_score = _check_market_structure(analysis, direction)
    scores.append(structure_score)
    weights.append(2.0)

    # 8. Smart Money Concepts — OBs, FVGs, liquidity sweeps (weight: 1.5)
    smc_score = analysis.get("smart_money_score", 0.0)
    if direction == "SELL":
        smc_score = analysis.get("smart_money_score", 0.0)
    scores.append(smc_score)
    weights.append(1.5)

    # 9. Fibonacci — golden pocket proximity (weight: 1.5)
    fib_score = _check_fibonacci(analysis, direction)
    scores.append(fib_score)
    weights.append(1.5)

    # 10. Divergence + Candlestick patterns (weight: 1.5)
    div_candle_score = _check_divergence_and_candles(analysis, direction)
    scores.append(div_candle_score)
    weights.append(1.5)

    # Weighted average
    total_weight = sum(weights)
    if total_weight == 0:
        return 0.0

    weighted_score = sum(s * w for s, w in zip(scores, weights)) / total_weight

    logger.info(
        "Confluence %s: bias=%.2f htf=%.2f ltf=%.2f rsi=%.2f macd=%.2f "
        "sr=%.2f struct=%.2f smc=%.2f fib=%.2f div=%.2f => %.3f",
        direction, scores[0], scores[1], scores[2], scores[3], scores[4],
        scores[5], scores[6], scores[7], scores[8], scores[9], weighted_score,
    )

    return round(weighted_score, 3)


def _check_higher_tf_alignment(analysis: dict, direction: str) -> float:
    """Check D1 and H4 trend alignment."""
    tf_data = analysis.get("timeframes", {})
    score = 0.0
    count = 0

    for tf in ["D1", "H4"]:
        if tf in tf_data:
            bias = tf_data[tf]["bias"]
            if direction == "BUY" and bias > 0.2:
                score += 1.0
            elif direction == "SELL" and bias < -0.2:
                score += 1.0
            elif abs(bias) <= 0.2:
                score += 0.3  # Neutral is okay
            else:
                score += 0.0  # Against trend
            count += 1

    return score / count if count > 0 else 0.0


def _check_lower_tf_entry(analysis: dict, direction: str) -> float:
    """Check M15 and M5 for entry confirmation."""
    tf_data = analysis.get("timeframes", {})
    score = 0.0
    count = 0

    for tf in ["M15", "M5"]:
        if tf in tf_data:
            indicators = tf_data[tf].get("indicators", {})
            close = indicators.get("close", 0)
            ema_fast = indicators.get("ema_fast")
            ema_slow = indicators.get("ema_slow")

            if ema_fast and ema_slow and close:
                if direction == "BUY":
                    # Pullback to EMA (price near or just above fast EMA)
                    if close <= ema_fast * 1.002 and close >= ema_slow * 0.998:
                        score += 1.0
                    elif close > ema_fast:
                        score += 0.5
                    else:
                        score += 0.2
                else:  # SELL
                    if close >= ema_fast * 0.998 and close <= ema_slow * 1.002:
                        score += 1.0
                    elif close < ema_fast:
                        score += 0.5
                    else:
                        score += 0.2
            count += 1

    return score / count if count > 0 else 0.0


def _check_rsi(analysis: dict, direction: str) -> float:
    """Check RSI for confirmation."""
    # Use H1 RSI primarily
    for tf in ["H1", "M15"]:
        tf_data = analysis.get("timeframes", {}).get(tf, {})
        indicators = tf_data.get("indicators", {})
        rsi = indicators.get("rsi")

        if rsi is not None:
            if direction == "BUY":
                if rsi < RSI_OVERSOLD:
                    return 1.0  # Oversold bounce
                elif rsi < 45:
                    return 0.7  # Approaching oversold
                elif rsi < 60:
                    return 0.5  # Neutral-bullish
                else:
                    return 0.2  # Already overbought
            else:  # SELL
                if rsi > RSI_OVERBOUGHT:
                    return 1.0  # Overbought reversal
                elif rsi > 55:
                    return 0.7
                elif rsi > 40:
                    return 0.5
                else:
                    return 0.2

    return 0.5  # No RSI data, neutral


def _check_macd(analysis: dict, direction: str) -> float:
    """Check MACD histogram for momentum confirmation."""
    for tf in ["H1", "M15"]:
        tf_data = analysis.get("timeframes", {}).get(tf, {})
        indicators = tf_data.get("indicators", {})
        macd_hist = indicators.get("macd_hist")
        macd_hist_prev = indicators.get("macd_hist_prev")

        if macd_hist is not None:
            if direction == "BUY":
                if macd_hist > 0 and macd_hist_prev is not None and macd_hist > macd_hist_prev:
                    return 1.0  # Positive and increasing
                elif macd_hist > 0:
                    return 0.7  # Positive
                elif macd_hist_prev is not None and macd_hist > macd_hist_prev:
                    return 0.5  # Turning bullish
                else:
                    return 0.2
            else:  # SELL
                if macd_hist < 0 and macd_hist_prev is not None and macd_hist < macd_hist_prev:
                    return 1.0
                elif macd_hist < 0:
                    return 0.7
                elif macd_hist_prev is not None and macd_hist < macd_hist_prev:
                    return 0.5
                else:
                    return 0.2

    return 0.5


def _check_sr_proximity(analysis: dict, direction: str) -> float:
    """Check if entry is near a relevant S/R level."""
    sr = analysis.get("sr_levels", {})
    support = sr.get("support", [])
    resistance = sr.get("resistance", [])

    # Get current price from any available timeframe
    current_price = None
    for tf in ["M5", "M15", "H1"]:
        tf_data = analysis.get("timeframes", {}).get(tf, {})
        indicators = tf_data.get("indicators", {})
        if "close" in indicators:
            current_price = indicators["close"]
            break

    if current_price is None:
        return 0.5

    if direction == "BUY" and support:
        nearest_sup = support[0]
        distance_pct = abs(current_price - nearest_sup) / current_price
        if distance_pct < 0.005:
            return 1.0  # Very close to support
        elif distance_pct < 0.01:
            return 0.7
        elif distance_pct < 0.02:
            return 0.4
        return 0.2

    elif direction == "SELL" and resistance:
        nearest_res = resistance[0]
        distance_pct = abs(nearest_res - current_price) / current_price
        if distance_pct < 0.005:
            return 1.0  # Very close to resistance
        elif distance_pct < 0.01:
            return 0.7
        elif distance_pct < 0.02:
            return 0.4
        return 0.2

    return 0.3


def _check_market_structure(analysis: dict, direction: str) -> float:
    """Check market structure — trend alignment, BoS, ChoCH."""
    structure = analysis.get("market_structure", {})
    if not structure:
        return 0.5

    trend = structure.get("trend", "NEUTRAL")
    bos = structure.get("bos", False)
    choch = structure.get("choch", False)

    score = 0.0

    # Trend alignment
    if direction == "BUY" and trend == "BULLISH":
        score += 0.5
    elif direction == "SELL" and trend == "BEARISH":
        score += 0.5
    elif trend == "NEUTRAL":
        score += 0.2
    else:
        return 0.0  # Trading against structure — strong penalty

    # Break of Structure confirms continuation
    if bos:
        score += 0.3

    # Change of Character — confirms reversal
    if choch:
        if (direction == "BUY" and trend == "BULLISH") or \
           (direction == "SELL" and trend == "BEARISH"):
            score += 0.2  # ChoCH in our direction

    return min(score, 1.0)


def _check_fibonacci(analysis: dict, direction: str) -> float:
    """Check if price is at a Fibonacci retracement level."""
    fib = analysis.get("fibonacci", {})
    if not fib:
        return 0.5

    in_golden_pocket = fib.get("in_golden_pocket", False)
    fib_trend = fib.get("trend", "")

    # Golden pocket is the highest-probability reversal zone
    if in_golden_pocket:
        if (direction == "BUY" and fib_trend == "BULLISH") or \
           (direction == "SELL" and fib_trend == "BEARISH"):
            return 1.0  # Price at golden pocket in trend direction
        return 0.6  # At golden pocket but against trend

    # Check proximity to any fib level
    retracements = fib.get("retracements", {})
    current_price = fib.get("current_price", 0)

    if current_price and retracements:
        for level_name, level_price in retracements.items():
            if level_name.startswith("fib_"):
                distance_pct = abs(current_price - level_price) / current_price
                if distance_pct < 0.003:  # Within 0.3%
                    return 0.8

    return 0.3


def _check_divergence_and_candles(analysis: dict, direction: str) -> float:
    """Check divergence and candlestick pattern confirmation."""
    score = 0.0

    # Divergence score
    div_score = analysis.get("divergence_score", 0.0)
    score += div_score * 0.6

    # Candlestick patterns
    candle_data = analysis.get("candlestick_patterns", {})
    candle_score = candle_data.get("score", 0.0)

    if direction == "BUY" and candle_score > 0:
        score += min(candle_score, 1.0) * 0.4
    elif direction == "SELL" and candle_score < 0:
        score += min(abs(candle_score), 1.0) * 0.4

    return min(score, 1.0)
