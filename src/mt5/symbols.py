"""Symbol information and filling mode detection."""

import MetaTrader5 as mt5

from src.utils.constants import SYMBOL_ALIASES, SUPPORTED_SYMBOLS
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def resolve_symbol(name: str) -> str:
    """Resolve a symbol alias to the actual MT5 symbol name.

    E.g., 'SILVER' -> 'XAGUSD', 'GOLD' -> 'XAUUSD'
    """
    upper = name.upper().strip()
    return SYMBOL_ALIASES.get(upper, upper)


def get_symbol_info(symbol: str) -> dict | None:
    """Get detailed symbol information from MT5."""
    symbol = resolve_symbol(symbol)
    info = mt5.symbol_info(symbol)
    if info is None:
        logger.error("Symbol %s not found", symbol)
        return None

    # Ensure symbol is visible in Market Watch
    if not info.visible:
        if not mt5.symbol_select(symbol, True):
            logger.error("Failed to select symbol %s", symbol)
            return None

    return {
        "name": info.name,
        "description": info.description,
        "point": info.point,
        "digits": info.digits,
        "spread": info.spread,
        "trade_contract_size": info.trade_contract_size,
        "volume_min": info.volume_min,
        "volume_max": info.volume_max,
        "volume_step": info.volume_step,
        "trade_tick_size": info.trade_tick_size,
        "trade_tick_value": info.trade_tick_value,
        "bid": info.bid,
        "ask": info.ask,
        "filling_mode": info.filling_mode,
    }


def get_filling_mode(symbol: str) -> int:
    """Detect the correct filling mode for a symbol.

    Different brokers/symbols support different filling modes.
    Returns the appropriate filling type constant.
    Filling mode bitmask: 1=FOK, 2=IOC, 4=RETURN (or broker-specific).
    """
    symbol = resolve_symbol(symbol)
    info = mt5.symbol_info(symbol)
    if info is None:
        logger.warning("Cannot detect filling mode for %s, defaulting to IOC", symbol)
        return mt5.ORDER_FILLING_IOC

    filling = info.filling_mode

    # Use integer bitmask values — constants like SYMBOL_FILLING_FOK
    # don't exist in all MetaTrader5 package versions
    FILL_FOK = 1
    FILL_IOC = 2

    if filling & FILL_FOK:
        return mt5.ORDER_FILLING_FOK
    elif filling & FILL_IOC:
        return mt5.ORDER_FILLING_IOC
    else:
        return mt5.ORDER_FILLING_RETURN


def get_current_price(symbol: str) -> dict | None:
    """Get current bid/ask prices for a symbol."""
    symbol = resolve_symbol(symbol)
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        logger.error("Failed to get tick for %s", symbol)
        return None

    return {
        "bid": tick.bid,
        "ask": tick.ask,
        "last": tick.last,
        "time": tick.time,
        "spread": tick.ask - tick.bid,
    }


def get_spread_points(symbol: str) -> float:
    """Get current spread in points."""
    info = get_symbol_info(symbol)
    if info is None:
        return 0.0
    return info["spread"] * info["point"]


def validate_symbol(symbol: str) -> bool:
    """Check if a symbol is valid and available."""
    symbol = resolve_symbol(symbol)
    info = mt5.symbol_info(symbol)
    return info is not None
