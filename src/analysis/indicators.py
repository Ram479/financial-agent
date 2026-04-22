"""Technical indicators: EMA, SMA, RSI, MACD, Bollinger Bands, ATR."""

import pandas as pd
import pandas_ta as ta

from src.utils.constants import (
    EMA_FAST, EMA_SLOW, EMA_TREND, SMA_200,
    RSI_PERIOD, MACD_FAST, MACD_SLOW, MACD_SIGNAL,
    BB_PERIOD, BB_STD, ATR_PERIOD,
)
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def add_ema(df: pd.DataFrame, period: int = EMA_FAST) -> pd.Series:
    """Calculate Exponential Moving Average."""
    return ta.ema(df["close"], length=period)


def add_sma(df: pd.DataFrame, period: int = SMA_200) -> pd.Series:
    """Calculate Simple Moving Average."""
    return ta.sma(df["close"], length=period)


def add_rsi(df: pd.DataFrame, period: int = RSI_PERIOD) -> pd.Series:
    """Calculate Relative Strength Index."""
    return ta.rsi(df["close"], length=period)


def add_macd(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate MACD (line, signal, histogram).

    Returns DataFrame with columns: MACD_12_26_9, MACDs_12_26_9, MACDh_12_26_9
    """
    return ta.macd(df["close"], fast=MACD_FAST, slow=MACD_SLOW, signal=MACD_SIGNAL)


def add_bollinger_bands(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate Bollinger Bands (upper, mid, lower).

    Returns DataFrame with columns: BBL_20_2.0, BBM_20_2.0, BBU_20_2.0
    """
    return ta.bbands(df["close"], length=BB_PERIOD, std=BB_STD)


def add_atr(df: pd.DataFrame, period: int = ATR_PERIOD) -> pd.Series:
    """Calculate Average True Range."""
    return ta.atr(df["high"], df["low"], df["close"], length=period)


def compute_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add all indicators to a candle DataFrame.

    Modifies df in-place and returns it.
    """
    if df is None or df.empty or len(df) < SMA_200:
        logger.debug("Not enough data for all indicators (need %d bars, have %d)",
                      SMA_200, len(df) if df is not None else 0)

    # Moving Averages
    df["ema_fast"] = add_ema(df, EMA_FAST)
    df["ema_slow"] = add_ema(df, EMA_SLOW)
    df["ema_trend"] = add_ema(df, EMA_TREND)
    df["sma_200"] = add_sma(df, SMA_200)

    # RSI
    df["rsi"] = add_rsi(df, RSI_PERIOD)

    # MACD
    macd_df = add_macd(df)
    if macd_df is not None and not macd_df.empty:
        cols = macd_df.columns.tolist()
        macd_cols = [c for c in cols if c.startswith("MACD_") or c == "MACD"]
        signal_cols = [c for c in cols if c.startswith("MACDs")]
        hist_cols = [c for c in cols if c.startswith("MACDh")]
        if macd_cols:
            df["macd_line"] = macd_df[macd_cols[0]]
        if signal_cols:
            df["macd_signal"] = macd_df[signal_cols[0]]
        if hist_cols:
            df["macd_hist"] = macd_df[hist_cols[0]]

    # Bollinger Bands
    bb_df = add_bollinger_bands(df)
    if bb_df is not None and not bb_df.empty:
        cols = bb_df.columns.tolist()
        bbl_cols = [c for c in cols if c.startswith("BBL")]
        bbm_cols = [c for c in cols if c.startswith("BBM")]
        bbu_cols = [c for c in cols if c.startswith("BBU")]
        if bbl_cols:
            df["bb_lower"] = bb_df[bbl_cols[0]]
        if bbm_cols:
            df["bb_middle"] = bb_df[bbm_cols[0]]
        if bbu_cols:
            df["bb_upper"] = bb_df[bbu_cols[0]]

    # ATR
    df["atr"] = add_atr(df, ATR_PERIOD)

    return df


def get_latest_indicators(df: pd.DataFrame) -> dict:
    """Extract the latest indicator values from a computed DataFrame."""
    if df is None or df.empty:
        return {}

    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else last

    result = {}
    for col in ["ema_fast", "ema_slow", "ema_trend", "sma_200",
                 "rsi", "macd_line", "macd_signal", "macd_hist",
                 "bb_lower", "bb_middle", "bb_upper", "atr",
                 "close", "high", "low", "open"]:
        if col in last.index and pd.notna(last[col]):
            result[col] = last[col]
            if col in prev.index and pd.notna(prev[col]):
                result[f"{col}_prev"] = prev[col]

    return result
