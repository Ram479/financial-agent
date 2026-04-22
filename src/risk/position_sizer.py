"""Lot size calculator with slippage buffer.

Uses mt5.order_calc_profit() for accurate risk calculation instead of
manual tick_value math, which can be inaccurate for some brokers.
"""

import MetaTrader5 as mt5

from src.mt5.symbols import get_symbol_info, resolve_symbol
from src.utils.constants import SLIPPAGE_BUFFER
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def _calc_profit_mt5(symbol: str, order_type: int, volume: float,
                     price_open: float, price_close: float) -> float | None:
    """Use MT5's order_calc_profit for accurate P&L calculation."""
    result = mt5.order_calc_profit(order_type, symbol, volume, price_open, price_close)
    return result


def calculate_lot_size(
    symbol: str,
    entry_price: float,
    stop_loss: float,
    risk_amount: float,
    slippage_buffer: float = SLIPPAGE_BUFFER,
) -> float:
    """Calculate the appropriate lot size for a trade.

    Uses MT5's order_calc_profit() for accurate risk. Starts from a reference
    lot and scales to fit within risk_amount.
    """
    symbol = resolve_symbol(symbol)
    info = get_symbol_info(symbol)

    if info is None:
        logger.error("Cannot calculate lot size: symbol info unavailable for %s", symbol)
        return 0.0

    price_risk = abs(entry_price - stop_loss)
    if price_risk == 0:
        logger.error("Stop loss equals entry price — cannot size position")
        return 0.0

    effective_risk = max(risk_amount - slippage_buffer, 0)
    if effective_risk <= 0:
        logger.warning("Risk amount ($%.2f) is less than slippage buffer ($%.2f)",
                       risk_amount, slippage_buffer)
        return 0.0

    # Use MT5 to calculate actual loss for a reference lot (0.01)
    ref_lot = 0.01
    order_type = mt5.ORDER_TYPE_BUY  # direction doesn't matter for abs risk
    ref_loss = _calc_profit_mt5(symbol, order_type, ref_lot, entry_price, stop_loss)

    if ref_loss is None or ref_loss == 0:
        # Fallback to manual calculation using contract size
        tick_value = info["trade_tick_value"]
        tick_size = info["trade_tick_size"]
        contract_size = info["trade_contract_size"]
        if tick_size <= 0:
            return 0.0
        risk_per_lot = (price_risk / tick_size) * tick_value * contract_size
        if risk_per_lot <= 0:
            return 0.0
        raw_lot = effective_risk / risk_per_lot
    else:
        # Scale from reference lot
        loss_per_ref = abs(ref_loss)
        if loss_per_ref <= 0:
            return 0.0
        raw_lot = (effective_risk / loss_per_ref) * ref_lot

    # Clamp to symbol constraints
    vol_min = info["volume_min"]
    vol_max = info["volume_max"]
    vol_step = info["volume_step"]

    # Round DOWN to nearest step (never round up — risk must stay under limit)
    if vol_step > 0:
        lot = int(raw_lot / vol_step) * vol_step
    else:
        lot = raw_lot

    lot = max(vol_min, min(lot, vol_max))
    lot = round(lot, 2)

    # Final safety verify — recalculate actual risk at this lot size
    verify_loss = _calc_profit_mt5(symbol, order_type, lot, entry_price, stop_loss)
    if verify_loss is not None:
        actual_risk = abs(verify_loss)
        if actual_risk > risk_amount:
            logger.warning(
                "Lot %.2f exceeds risk $%.2f (actual $%.2f) — reducing to minimum",
                lot, risk_amount, actual_risk,
            )
            lot = vol_min

    logger.info(
        "Position size for %s: max_risk=$%.2f, SL_dist=%.2f, lot=%.2f (verified: $%.2f)",
        symbol, effective_risk, price_risk, lot,
        abs(verify_loss) if verify_loss else 0,
    )

    return lot


def calculate_risk_amount(
    symbol: str,
    entry_price: float,
    stop_loss: float,
    lot_size: float,
) -> float:
    """Calculate the dollar risk for a given lot size.

    Uses MT5's order_calc_profit() for accuracy.
    """
    symbol = resolve_symbol(symbol)

    # Use MT5 for accurate calculation
    result = _calc_profit_mt5(symbol, mt5.ORDER_TYPE_BUY, lot_size, entry_price, stop_loss)
    if result is not None:
        return round(abs(result), 2)

    # Fallback to manual
    info = get_symbol_info(symbol)
    if info is None:
        return 0.0

    price_risk = abs(entry_price - stop_loss)
    tick_value = info["trade_tick_value"]
    tick_size = info["trade_tick_size"]
    contract_size = info["trade_contract_size"]

    if tick_size <= 0:
        return 0.0

    risk = (price_risk / tick_size) * tick_value * contract_size * lot_size
    return round(risk, 2)
