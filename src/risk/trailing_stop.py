"""Trailing stop management — ATR trailing, break-even, and partial take-profit.

Three-tier approach:
1. Break-even after 1R (make trade risk-free)
2. Partial take-profit at 1R (33%) and 2R (33%)
3. ATR trailing stop for remaining 34% (let winners run)
"""

from dataclasses import dataclass

from src.mt5.orders import modify_position
from src.mt5.symbols import get_symbol_info, resolve_symbol
from src.utils.constants import (
    ATR_TRAILING_MULTIPLIER, BREAKEVEN_TRIGGER_R,
    NEAR_TP_THRESHOLD_PCT,
    PARTIAL_TP_LEVELS, PARTIAL_TP_PERCENTS,
    PEAK_PROFIT_TIER1_THRESHOLD, PEAK_PROFIT_TIER1_CLOSE_PCT,
    PEAK_PROFIT_TIER2_THRESHOLD, PEAK_PROFIT_TIER2_PULLBACK,
)
from src.utils.logger import setup_logger, get_trade_logger

logger = setup_logger(__name__)
trade_logger = get_trade_logger()


@dataclass
class TrailedPosition:
    """Tracks a position's trailing stop state."""
    ticket: int
    symbol: str
    direction: str  # BUY or SELL
    entry_price: float
    original_sl: float
    original_tp: float
    original_volume: float
    initial_risk: float  # Dollar distance from entry to SL (1R)
    current_sl: float
    breakeven_hit: bool = False
    partial_1r_hit: bool = False
    partial_2r_hit: bool = False
    peak_pnl: float = 0.0
    near_tp_reached: bool = False
    near_tp_best_price: float = 0.0


def calculate_initial_risk(entry: float, sl: float) -> float:
    """Calculate 1R — the initial risk distance."""
    return abs(entry - sl)


def should_move_to_breakeven(position: TrailedPosition, current_price: float) -> bool:
    """Check if price has moved 1R in profit — time to move SL to entry."""
    if position.breakeven_hit:
        return False

    r = position.initial_risk

    if position.direction == "BUY":
        return current_price >= position.entry_price + (r * BREAKEVEN_TRIGGER_R)
    else:
        return current_price <= position.entry_price - (r * BREAKEVEN_TRIGGER_R)


def move_to_breakeven(position: TrailedPosition) -> bool:
    """Move stop loss to entry price (break-even).

    Adds a small buffer (2 points) above entry for BUY, below for SELL.
    """
    sym_info = get_symbol_info(position.symbol)
    if sym_info is None:
        return False

    buffer = sym_info["point"] * 2

    if position.direction == "BUY":
        new_sl = position.entry_price + buffer
    else:
        new_sl = position.entry_price - buffer

    result = modify_position(position.ticket, sl=new_sl)
    if result.success:
        position.current_sl = new_sl
        position.breakeven_hit = True
        trade_logger.info(
            "BREAKEVEN | ticket=%d | SL moved to %.5f (entry=%.5f)",
            position.ticket, new_sl, position.entry_price,
        )
        logger.info("Position %d moved to breakeven", position.ticket)
        return True

    logger.warning("Failed to move position %d to breakeven: %s",
                    position.ticket, result.message)
    return False


def calculate_atr_trailing_sl(position: TrailedPosition, current_price: float,
                               atr: float) -> float | None:
    """Calculate ATR-based trailing stop level.

    The stop trails at ATR * multiplier behind the current price.
    It only moves in the profitable direction — never backwards.

    Returns new SL price or None if no update needed.
    """
    trail_distance = atr * ATR_TRAILING_MULTIPLIER

    if position.direction == "BUY":
        new_sl = current_price - trail_distance
        if new_sl > position.current_sl:
            return new_sl
    else:
        new_sl = current_price + trail_distance
        if new_sl < position.current_sl:
            return new_sl

    return None  # No improvement


def update_trailing_stop(position: TrailedPosition, current_price: float,
                          atr: float) -> bool:
    """Update trailing stop for a position.

    Sequence:
    1. Check if should move to breakeven (1R)
    2. Apply ATR trailing stop if past breakeven

    Returns True if SL was updated.
    """
    # Step 1: Breakeven check
    if not position.breakeven_hit and should_move_to_breakeven(position, current_price):
        return move_to_breakeven(position)

    # Step 2: ATR trailing (only after breakeven is hit)
    if position.breakeven_hit:
        new_sl = calculate_atr_trailing_sl(position, current_price, atr)
        if new_sl is not None:
            result = modify_position(position.ticket, sl=new_sl)
            if result.success:
                position.current_sl = new_sl
                trade_logger.info(
                    "ATR_TRAIL | ticket=%d | SL trailed to %.5f (price=%.5f, ATR=%.5f)",
                    position.ticket, new_sl, current_price, atr,
                )
                return True

    return False


def check_partial_tp(position: TrailedPosition, current_price: float) -> dict | None:
    """Check if price has hit a partial take-profit level.

    Returns {'level': '1R'/'2R', 'close_pct': float} or None.
    """
    r = position.initial_risk

    if position.direction == "BUY":
        profit_distance = current_price - position.entry_price
    else:
        profit_distance = position.entry_price - current_price

    profit_r = profit_distance / r if r > 0 else 0

    # Check 2R first (higher level)
    if not position.partial_2r_hit and profit_r >= PARTIAL_TP_LEVELS[1]:
        position.partial_2r_hit = True
        return {"level": "2R", "close_pct": PARTIAL_TP_PERCENTS[1]}

    # Check 1R
    if not position.partial_1r_hit and profit_r >= PARTIAL_TP_LEVELS[0]:
        position.partial_1r_hit = True
        return {"level": "1R", "close_pct": PARTIAL_TP_PERCENTS[0]}

    return None


def check_profit_protection(position: TrailedPosition, current_pnl: float) -> bool:
    """Check if position should be closed to protect profits.

    Updates peak_pnl tracking, then checks two tiers:
    - Tier 1 (peak > $15): close if current drops to 50% of peak
    - Tier 2 (peak > $8): close if pullback from peak exceeds $10

    Returns True if position should be closed. Never triggers at a loss.
    """
    # Update peak — only ratchet upward
    if current_pnl > position.peak_pnl:
        position.peak_pnl = current_pnl

    # Never close at a loss via profit protection
    if current_pnl <= 0:
        return False

    peak = position.peak_pnl

    # Tier 1: peak > $15, close if current drops to 50% of peak
    if peak >= PEAK_PROFIT_TIER1_THRESHOLD:
        threshold = peak * PEAK_PROFIT_TIER1_CLOSE_PCT
        if current_pnl <= threshold:
            trade_logger.info(
                "PROFIT_PROTECT_T1 | ticket=%d | peak=$%.2f, current=$%.2f, "
                "threshold=$%.2f (50%% of peak)",
                position.ticket, peak, current_pnl, threshold,
            )
            return True

    # Tier 2: peak > $8, close if pullback exceeds $10
    if peak >= PEAK_PROFIT_TIER2_THRESHOLD:
        pullback = peak - current_pnl
        if pullback >= PEAK_PROFIT_TIER2_PULLBACK:
            trade_logger.info(
                "PROFIT_PROTECT_T2 | ticket=%d | peak=$%.2f, current=$%.2f, "
                "pullback=$%.2f (limit=$%.2f)",
                position.ticket, peak, current_pnl, pullback,
                PEAK_PROFIT_TIER2_PULLBACK,
            )
            return True

    return False


def check_near_tp_close(position: TrailedPosition, current_price: float) -> bool:
    """Check if price reached near-TP zone and is now pulling back.

    When price gets within 90% of the entry→TP distance and then reverses,
    close with partial profit rather than risking a full pullback.

    Returns True if position should be closed.
    """
    if position.original_tp <= 0:
        return False

    target_distance = abs(position.original_tp - position.entry_price)
    if target_distance <= 0:
        return False

    # Calculate progress toward TP (0.0 = at entry, 1.0 = at TP)
    if position.direction == "BUY":
        progress = (current_price - position.entry_price) / target_distance
    else:
        progress = (position.entry_price - current_price) / target_distance

    # Not in profit territory — skip
    if progress <= 0:
        return False

    # Check if we've entered the near-TP zone
    if progress >= NEAR_TP_THRESHOLD_PCT:
        position.near_tp_reached = True
        # Ratchet best price (highest for BUY, lowest for SELL)
        if position.direction == "BUY":
            if current_price > position.near_tp_best_price:
                position.near_tp_best_price = current_price
        else:
            if position.near_tp_best_price == 0.0 or current_price < position.near_tp_best_price:
                position.near_tp_best_price = current_price

    # Check for pullback from best price in near-TP zone
    if position.near_tp_reached and position.near_tp_best_price > 0:
        if position.direction == "BUY" and current_price < position.near_tp_best_price:
            trade_logger.info(
                "NEAR_TP_CLOSE | ticket=%d | best=%.5f, current=%.5f, "
                "entry=%.5f, tp=%.5f (%.1f%% of target)",
                position.ticket, position.near_tp_best_price, current_price,
                position.entry_price, position.original_tp, progress * 100,
            )
            return True
        if position.direction == "SELL" and current_price > position.near_tp_best_price:
            trade_logger.info(
                "NEAR_TP_CLOSE | ticket=%d | best=%.5f, current=%.5f, "
                "entry=%.5f, tp=%.5f (%.1f%% of target)",
                position.ticket, position.near_tp_best_price, current_price,
                position.entry_price, position.original_tp, progress * 100,
            )
            return True

    return False
