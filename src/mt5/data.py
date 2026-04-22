"""Fetch OHLCV candle data from MT5 for all timeframes."""

from datetime import datetime

import MetaTrader5 as mt5
import pandas as pd
import pytz

from src.utils.constants import TIMEFRAMES, TIMEFRAME_CANDLE_COUNT
from src.mt5.symbols import resolve_symbol
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def get_candles(symbol: str, timeframe: str, count: int | None = None) -> pd.DataFrame | None:
    """Fetch OHLCV candles for a symbol and timeframe.

    Args:
        symbol: Symbol name (e.g., 'XAGUSD' or alias like 'SILVER')
        timeframe: Timeframe key (e.g., 'M5', 'H1', 'D1')
        count: Number of candles to fetch (defaults per timeframe)

    Returns:
        DataFrame with columns: time, open, high, low, close, tick_volume, spread
    """
    symbol = resolve_symbol(symbol)
    tf = TIMEFRAMES.get(timeframe)
    if tf is None:
        logger.error("Invalid timeframe: %s", timeframe)
        return None

    if count is None:
        count = TIMEFRAME_CANDLE_COUNT.get(timeframe, 200)

    rates = mt5.copy_rates_from_pos(symbol, tf, 0, count)
    if rates is None or len(rates) == 0:
        logger.error("No data for %s %s: %s", symbol, timeframe, mt5.last_error())
        return None

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.rename(columns={"tick_volume": "volume"})

    logger.debug("Fetched %d candles for %s %s", len(df), symbol, timeframe)
    return df


def get_all_timeframe_candles(symbol: str) -> dict[str, pd.DataFrame]:
    """Fetch candles for all configured timeframes.

    Returns:
        Dict mapping timeframe key -> DataFrame
    """
    symbol = resolve_symbol(symbol)
    result = {}

    for tf_key in TIMEFRAMES:
        df = get_candles(symbol, tf_key)
        if df is not None and not df.empty:
            result[tf_key] = df
        else:
            logger.warning("Missing data for %s %s", symbol, tf_key)

    return result


def get_latest_price(symbol: str) -> dict | None:
    """Get the latest OHLCV bar (M1) for a symbol."""
    df = get_candles(symbol, "M1", count=1)
    if df is None or df.empty:
        return None

    row = df.iloc[-1]
    return {
        "time": row["time"],
        "open": row["open"],
        "high": row["high"],
        "low": row["low"],
        "close": row["close"],
        "volume": row["volume"],
    }
