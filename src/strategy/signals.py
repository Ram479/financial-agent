"""Generate buy/sell signals from multi-timeframe confluence analysis."""

from dataclasses import dataclass

from src.analysis.multi_timeframe import analyze_multi_timeframe
from src.analysis.support_resistance import nearest_support, nearest_resistance
from src.strategy.confluence import score_confluence
from src.strategy.filters import run_all_filters
from src.mt5.symbols import get_current_price, get_symbol_info, resolve_symbol
from src.risk.position_sizer import calculate_lot_size
from src.utils.constants import (
    SIGNAL_BUY, SIGNAL_SELL, SIGNAL_NONE,
    BIAS_BULLISH, BIAS_BEARISH,
    MIN_CONFLUENCE_SCORE, MIN_RISK_REWARD_RATIO,
    MAX_RISK_PER_TRADE, SLIPPAGE_BUFFER,
)
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


@dataclass
class TradeSignal:
    symbol: str
    direction: str  # BUY, SELL, or NONE
    entry: float
    stop_loss: float
    take_profit: float
    lot_size: float
    confidence: float
    rr_ratio: float
    reason: str
    filters_passed: bool
    filter_messages: list[str]


def generate_signal(symbol: str, lot_size: float = 0.02) -> TradeSignal:
    """Generate a trade signal for a symbol using multi-timeframe analysis.

    Strategy:
    1. Check higher TF trend (D1 + H4) — only trade in trend direction
    2. Find entry on lower TF (M15/M5) — pullback to EMA
    3. Confirm with S/R levels
    4. Set SL below swing low / above swing high
    5. Only signal if R:R >= 1:2 and confidence >= 60%
    """
    symbol = resolve_symbol(symbol)

    # Step 1: Full multi-timeframe analysis
    analysis = analyze_multi_timeframe(symbol)
    bias = analysis["overall_bias"]
    confidence_raw = analysis["confidence"]

    # Determine direction from bias
    # Also check for pullback entries: if D1 is clearly trending but overall bias
    # is neutral (due to lower TF pullback), use D1 direction for entry
    is_pullback = False
    if bias == BIAS_BULLISH:
        direction = SIGNAL_BUY
    elif bias == BIAS_BEARISH:
        direction = SIGNAL_SELL
    else:
        # Check if higher TF (D1) has a clear trend — pullback entry opportunity
        d1_data = analysis.get("timeframes", {}).get("D1", {})
        d1_bias = d1_data.get("bias", 0.0) if d1_data else 0.0
        h4_data = analysis.get("timeframes", {}).get("H4", {})
        h4_bias = h4_data.get("bias", 0.0) if h4_data else 0.0

        # Check market structure for additional confirmation
        mkt_struct = analysis.get("market_structure", {})
        struct_trend = mkt_struct.get("trend", "NEUTRAL")
        struct_bos = mkt_struct.get("bos", False)

        # D1 bullish (>0.2) OR bullish market structure with BoS
        # = look for pullback buy entries
        d1_bullish = d1_bias > 0.2 or (struct_trend == "BULLISH" and struct_bos)
        d1_bearish = d1_bias < -0.2 or (struct_trend == "BEARISH" and struct_bos)

        if d1_bullish and h4_bias > -0.5:
            direction = SIGNAL_BUY
            is_pullback = True
            logger.info("Neutral overall but D1 bullish (%.2f) struct=%s — checking pullback buy", d1_bias, struct_trend)
        elif d1_bearish and h4_bias < 0.5:
            direction = SIGNAL_SELL
            is_pullback = True
            logger.info("Neutral overall but D1 bearish (%.2f) struct=%s — checking pullback sell", d1_bias, struct_trend)
        else:
            return _no_signal(symbol, "Neutral bias — no clear trend direction")

    # Step 2: Get current price
    price_data = get_current_price(symbol)
    if price_data is None:
        return _no_signal(symbol, "Cannot get current price")

    entry = price_data["ask"] if direction == SIGNAL_BUY else price_data["bid"]

    # Step 3: Score confluence
    confluence = score_confluence(analysis, direction, is_pullback=is_pullback)

    # Allow slightly lower confluence when structural confirmation is strong
    # (market structure trending + Fibonacci golden pocket + BoS)
    mkt_struct = analysis.get("market_structure", {})
    fib_data = analysis.get("fibonacci", {})
    has_structural_edge = (
        mkt_struct.get("bos", False) and
        fib_data.get("in_golden_pocket", False)
    )
    effective_min = MIN_CONFLUENCE_SCORE - 0.08 if has_structural_edge else MIN_CONFLUENCE_SCORE

    if confluence < effective_min:
        return _no_signal(
            symbol,
            f"Confluence too low: {confluence:.1%} < {effective_min:.0%}"
            + (" (structural edge)" if has_structural_edge else ""),
        )

    # Step 4: PRICE POSITION CHECK — buy at lows, sell at highs ONLY
    sr_levels = analysis["sr_levels"]
    support_levels = sr_levels.get("support", [])
    resistance_levels = sr_levels.get("resistance", [])

    # Get Bollinger Band position from M15
    m15_data = analysis.get("timeframes", {}).get("M15", {})
    m15_ind = m15_data.get("indicators", {}) if m15_data else {}
    bb_lower = m15_ind.get("bb_lower")
    bb_upper = m15_ind.get("bb_upper")
    bb_middle = m15_ind.get("bb_middle")

    # Get FVG data from smart money analysis
    smc_data = analysis.get("smart_money_score", 0)

    if direction == SIGNAL_BUY:
        # BUY only at lows: price must be in lower 40% of BB range,
        # OR near a support level (within 0.5%), OR in fibonacci golden pocket
        at_low = False
        reasons_low = []

        if bb_lower and bb_upper and bb_upper > bb_lower:
            bb_position = (entry - bb_lower) / (bb_upper - bb_lower)
            if bb_position < 0.40:
                at_low = True
                reasons_low.append(f"BB position {bb_position:.0%} (lower zone)")

        if support_levels:
            nearest_sup_price = support_levels[0]
            sup_distance_pct = abs(entry - nearest_sup_price) / entry
            if sup_distance_pct < 0.005:  # Within 0.5% of support
                at_low = True
                reasons_low.append(f"Near support ${nearest_sup_price:.2f}")

        fib_data = analysis.get("fibonacci", {})
        if fib_data.get("in_golden_pocket", False):
            at_low = True
            reasons_low.append("In Fibonacci golden pocket")

        if not at_low:
            return _no_signal(symbol, f"BUY rejected — price not at a low (entry ${entry:.2f})")

        logger.info("BUY at low confirmed: %s", ", ".join(reasons_low))

    elif direction == SIGNAL_SELL:
        # SELL only at highs: price in upper 40% of BB range,
        # OR near resistance (within 0.5%)
        at_high = False
        reasons_high = []

        if bb_lower and bb_upper and bb_upper > bb_lower:
            bb_position = (entry - bb_lower) / (bb_upper - bb_lower)
            if bb_position > 0.60:
                at_high = True
                reasons_high.append(f"BB position {bb_position:.0%} (upper zone)")

        if resistance_levels:
            nearest_res_price = resistance_levels[0]
            res_distance_pct = abs(nearest_res_price - entry) / entry
            if res_distance_pct < 0.005:  # Within 0.5% of resistance
                at_high = True
                reasons_high.append(f"Near resistance ${nearest_res_price:.2f}")

        if not at_high:
            return _no_signal(symbol, f"SELL rejected — price not at a high (entry ${entry:.2f})")

        logger.info("SELL at high confirmed: %s", ", ".join(reasons_high))

    # Step 5: Calculate SL and TP using S/R levels and ATR
    sym_info = get_symbol_info(symbol)
    if sym_info is None:
        return _no_signal(symbol, "Cannot get symbol info")

    # Get ATR from H1 for SL/TP calculation
    h1_data = analysis.get("timeframes", {}).get("H1", {})
    atr = h1_data.get("indicators", {}).get("atr")

    if atr is None or atr == 0:
        return _no_signal(symbol, "No ATR data for SL/TP calculation")

    if direction == SIGNAL_BUY:
        # SL below nearest support or 1.5x ATR below entry
        nearest_sup = nearest_support(sr_levels)
        sl_from_sr = nearest_sup - (sym_info["point"] * 50) if nearest_sup else None
        sl_from_atr = entry - (atr * 1.5)
        stop_loss = max(sl_from_sr, sl_from_atr) if sl_from_sr else sl_from_atr

        # TP at nearest resistance or 2x risk distance
        nearest_res = nearest_resistance(sr_levels)
        risk = entry - stop_loss
        tp_from_rr = entry + (risk * MIN_RISK_REWARD_RATIO)
        take_profit = nearest_res if nearest_res and nearest_res > tp_from_rr else tp_from_rr

    else:  # SELL
        # SL above nearest resistance or 1.5x ATR above entry
        nearest_res = nearest_resistance(sr_levels)
        sl_from_sr = nearest_res + (sym_info["point"] * 50) if nearest_res else None
        sl_from_atr = entry + (atr * 1.5)
        stop_loss = min(sl_from_sr, sl_from_atr) if sl_from_sr else sl_from_atr

        # TP at nearest support or 2x risk distance
        nearest_sup = nearest_support(sr_levels)
        risk = stop_loss - entry
        tp_from_rr = entry - (risk * MIN_RISK_REWARD_RATIO)
        take_profit = nearest_sup if nearest_sup and nearest_sup < tp_from_rr else tp_from_rr

    # Step 5: Calculate R:R ratio
    risk = abs(entry - stop_loss)
    reward = abs(take_profit - entry)
    rr_ratio = reward / risk if risk > 0 else 0.0

    if rr_ratio < MIN_RISK_REWARD_RATIO:
        return _no_signal(
            symbol,
            f"R:R ratio too low: 1:{rr_ratio:.1f} < 1:{MIN_RISK_REWARD_RATIO:.0f}",
        )

    # Step 6: DYNAMIC LOT SIZING — calculate based on SL distance
    # Max risk per trade is $100 (hard cap), minus slippage buffer
    safe_lot = calculate_lot_size(
        symbol, entry, stop_loss,
        risk_amount=MAX_RISK_PER_TRADE - SLIPPAGE_BUFFER,
        slippage_buffer=0,  # Already subtracted above
    )
    # Use the smaller of requested lot and safe lot
    actual_lot = min(lot_size, safe_lot) if safe_lot > 0 else lot_size
    if actual_lot <= 0:
        return _no_signal(symbol, "Cannot size position within risk limits")

    # Step 7: Run pre-trade filters
    close = price_data.get("bid", entry)
    filters_passed, filter_messages = run_all_filters(symbol, atr=atr, close=close)

    # Build reason string
    reason_parts = [
        f"Bias: {bias} ({confidence_raw:.0%})",
        f"Confluence: {confluence:.0%}",
        f"ATR: {atr:.5f}",
        f"Lot: {actual_lot} (max safe: {safe_lot})",
    ]

    signal = TradeSignal(
        symbol=symbol,
        direction=direction,
        entry=round(entry, sym_info["digits"]),
        stop_loss=round(stop_loss, sym_info["digits"]),
        take_profit=round(take_profit, sym_info["digits"]),
        lot_size=actual_lot,
        confidence=confluence,
        rr_ratio=round(rr_ratio, 2),
        reason=" | ".join(reason_parts),
        filters_passed=filters_passed,
        filter_messages=filter_messages,
    )

    logger.info(
        "Signal: %s %s @ %.5f | SL=%.5f TP=%.5f | R:R=1:%.1f | Conf=%.0f%%",
        direction, symbol, entry, stop_loss, take_profit, rr_ratio, confluence * 100,
    )

    return signal


def _no_signal(symbol: str, reason: str) -> TradeSignal:
    """Return a NONE signal with the given reason."""
    logger.info("No signal for %s: %s", symbol, reason)
    return TradeSignal(
        symbol=symbol,
        direction=SIGNAL_NONE,
        entry=0.0,
        stop_loss=0.0,
        take_profit=0.0,
        lot_size=0.0,
        confidence=0.0,
        rr_ratio=0.0,
        reason=reason,
        filters_passed=False,
        filter_messages=[],
    )
