"""Place, close, and modify orders on MT5 with slippage buffer."""

from dataclasses import dataclass

import MetaTrader5 as mt5

from src.mt5.symbols import resolve_symbol, get_filling_mode, get_symbol_info
from src.utils.constants import MAGIC_NUMBER, SLIPPAGE_BUFFER
from src.utils.logger import setup_logger, get_trade_logger

logger = setup_logger(__name__)
trade_logger = get_trade_logger()


@dataclass
class TradeRequest:
    symbol: str
    order_type: str  # "BUY" or "SELL"
    volume: float
    price: float
    sl: float
    tp: float
    comment: str = ""
    slippage_points: int = 20


@dataclass
class TradeResult:
    success: bool
    order_ticket: int | None = None
    price: float = 0.0
    volume: float = 0.0
    message: str = ""
    retcode: int = 0


def place_order(request: TradeRequest) -> TradeResult:
    """Place a market order with SL/TP via MT5.

    Validates with order_check() before sending.
    Applies slippage buffer to SL for safety.
    """
    symbol = resolve_symbol(request.symbol)
    filling = get_filling_mode(symbol)
    sym_info = get_symbol_info(symbol)

    if sym_info is None:
        return TradeResult(success=False, message=f"Symbol {symbol} not found")

    # Determine order type
    if request.order_type == "BUY":
        mt5_type = mt5.ORDER_TYPE_BUY
        price = sym_info["ask"]
    else:
        mt5_type = mt5.ORDER_TYPE_SELL
        price = sym_info["bid"]

    # Apply slippage buffer to SL — widen SL slightly for execution safety
    point = sym_info["point"]
    buffer_points = int(SLIPPAGE_BUFFER / sym_info["trade_tick_value"]) if sym_info["trade_tick_value"] > 0 else 0

    if request.order_type == "BUY":
        adjusted_sl = request.sl - (buffer_points * point)
    else:
        adjusted_sl = request.sl + (buffer_points * point)

    mt5_request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": request.volume,
        "type": mt5_type,
        "price": price,
        "sl": adjusted_sl,
        "tp": request.tp,
        "deviation": request.slippage_points,
        "magic": MAGIC_NUMBER,
        "comment": request.comment or "FA-Agent",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": filling,
    }

    # Validate first
    check = mt5.order_check(mt5_request)
    if check is None:
        error = mt5.last_error()
        msg = f"Order check failed for {symbol}: {error}"
        logger.error(msg)
        trade_logger.info("ORDER_CHECK_FAIL | %s | %s", symbol, error)
        return TradeResult(success=False, message=msg)

    if check.retcode != 0:
        msg = f"Order check rejected: {check.comment} (code: {check.retcode})"
        logger.error(msg)
        trade_logger.info("ORDER_CHECK_REJECT | %s | %s | retcode=%d", symbol, check.comment, check.retcode)
        return TradeResult(success=False, message=msg, retcode=check.retcode)

    # Send order
    result = mt5.order_send(mt5_request)
    if result is None:
        error = mt5.last_error()
        msg = f"Order send failed: {error}"
        logger.error(msg)
        trade_logger.info("ORDER_SEND_FAIL | %s | %s", symbol, error)
        return TradeResult(success=False, message=msg)

    if result.retcode != mt5.TRADE_RETCODE_DONE:
        msg = f"Order rejected: {result.comment} (code: {result.retcode})"
        logger.error(msg)
        trade_logger.info(
            "ORDER_REJECTED | %s | %s %s %.2f @ %.5f | SL=%.5f TP=%.5f | %s",
            symbol, request.order_type, float(request.volume), float(price),
            float(adjusted_sl), float(request.tp), result.comment,
        )
        return TradeResult(success=False, message=msg, retcode=result.retcode)

    trade_logger.info(
        "ORDER_FILLED | ticket=%d | %s %s %.2f @ %.5f | SL=%.5f TP=%.5f",
        result.order, symbol, request.order_type, result.volume,
        result.price, adjusted_sl, request.tp,
    )
    logger.info("Order placed: %s %s %.2f @ %.5f", symbol, request.order_type, result.volume, result.price)

    return TradeResult(
        success=True,
        order_ticket=result.order,
        price=result.price,
        volume=result.volume,
        message="Order filled successfully",
    )


def close_position(ticket: int) -> TradeResult:
    """Close a specific open position by ticket number."""
    position = mt5.positions_get(ticket=ticket)
    if not position:
        return TradeResult(success=False, message=f"Position {ticket} not found")

    pos = position[0]
    symbol = pos.symbol
    filling = get_filling_mode(symbol)

    # Reverse the position direction
    if pos.type == mt5.ORDER_TYPE_BUY:
        close_type = mt5.ORDER_TYPE_SELL
        price = mt5.symbol_info_tick(symbol).bid
    else:
        close_type = mt5.ORDER_TYPE_BUY
        price = mt5.symbol_info_tick(symbol).ask

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": pos.volume,
        "type": close_type,
        "position": ticket,
        "price": price,
        "deviation": 20,
        "magic": MAGIC_NUMBER,
        "comment": "FA-Close",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": filling,
    }

    result = mt5.order_send(request)
    if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
        msg = f"Failed to close position {ticket}: {result.comment if result else mt5.last_error()}"
        logger.error(msg)
        trade_logger.info("CLOSE_FAIL | ticket=%d | %s", ticket, msg)
        return TradeResult(success=False, message=msg)

    trade_logger.info("CLOSE_FILLED | ticket=%d | %s %.2f @ %.5f | P&L=%.2f",
                      ticket, symbol, pos.volume, result.price, pos.profit)
    return TradeResult(
        success=True,
        order_ticket=result.order,
        price=result.price,
        volume=pos.volume,
        message=f"Position {ticket} closed",
    )


def close_all_positions() -> list[TradeResult]:
    """Emergency close all open positions."""
    positions = mt5.positions_get()
    if not positions:
        logger.info("No open positions to close")
        return []

    trade_logger.info("EMERGENCY_CLOSE_ALL | %d positions", len(positions))
    results = []
    for pos in positions:
        result = close_position(pos.ticket)
        results.append(result)

    closed = sum(1 for r in results if r.success)
    failed = len(results) - closed
    logger.info("Closed %d/%d positions (%d failed)", closed, len(results), failed)

    return results


def modify_position(ticket: int, sl: float | None = None, tp: float | None = None) -> TradeResult:
    """Modify SL/TP of an existing position."""
    position = mt5.positions_get(ticket=ticket)
    if not position:
        return TradeResult(success=False, message=f"Position {ticket} not found")

    pos = position[0]

    request = {
        "action": mt5.TRADE_ACTION_SLTP,
        "symbol": pos.symbol,
        "position": ticket,
        "sl": sl if sl is not None else pos.sl,
        "tp": tp if tp is not None else pos.tp,
        "magic": MAGIC_NUMBER,
    }

    result = mt5.order_send(request)
    if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
        msg = f"Failed to modify position {ticket}: {result.comment if result else mt5.last_error()}"
        logger.error(msg)
        return TradeResult(success=False, message=msg)

    trade_logger.info("MODIFY | ticket=%d | SL=%.5f TP=%.5f", ticket,
                      request["sl"], request["tp"])
    return TradeResult(success=True, order_ticket=ticket, message="Position modified")
