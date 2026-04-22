"""Tests for technical indicators."""

import pytest
import pandas as pd
import numpy as np

from src.analysis.indicators import (
    add_ema, add_sma, add_rsi, add_macd,
    add_bollinger_bands, add_atr, compute_all_indicators,
    get_latest_indicators,
)


def _make_sample_df(n: int = 250) -> pd.DataFrame:
    """Create a sample OHLCV DataFrame for testing."""
    np.random.seed(42)

    # Generate realistic price data with a slight uptrend
    close = 30.0 + np.cumsum(np.random.randn(n) * 0.1)
    high = close + np.abs(np.random.randn(n) * 0.2)
    low = close - np.abs(np.random.randn(n) * 0.2)
    open_ = close + np.random.randn(n) * 0.05

    df = pd.DataFrame({
        "time": pd.date_range("2024-01-01", periods=n, freq="h"),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": np.random.randint(100, 10000, n),
    })
    return df


class TestEMA:
    def test_ema_length(self):
        df = _make_sample_df()
        result = add_ema(df, period=9)
        assert len(result) == len(df)

    def test_ema_not_all_nan(self):
        df = _make_sample_df()
        result = add_ema(df, period=9)
        assert result.notna().sum() > 0

    def test_ema_first_values_nan(self):
        df = _make_sample_df()
        result = add_ema(df, period=21)
        # First few values should be NaN
        assert pd.isna(result.iloc[0])


class TestSMA:
    def test_sma_length(self):
        df = _make_sample_df()
        result = add_sma(df, period=200)
        assert len(result) == len(df)

    def test_sma_first_199_nan(self):
        df = _make_sample_df()
        result = add_sma(df, period=200)
        assert pd.isna(result.iloc[198])
        assert pd.notna(result.iloc[199])


class TestRSI:
    def test_rsi_range(self):
        df = _make_sample_df()
        result = add_rsi(df)
        valid = result.dropna()
        assert (valid >= 0).all()
        assert (valid <= 100).all()

    def test_rsi_not_all_nan(self):
        df = _make_sample_df()
        result = add_rsi(df)
        assert result.notna().sum() > 0


class TestMACD:
    def test_macd_returns_dataframe(self):
        df = _make_sample_df()
        result = add_macd(df)
        assert isinstance(result, pd.DataFrame)
        assert len(result.columns) >= 3

    def test_macd_values_exist(self):
        df = _make_sample_df()
        result = add_macd(df)
        # At least some non-NaN values
        assert result.notna().any().any()


class TestBollingerBands:
    def test_bb_returns_dataframe(self):
        df = _make_sample_df()
        result = add_bollinger_bands(df)
        assert isinstance(result, pd.DataFrame)

    def test_bb_upper_greater_than_lower(self):
        df = _make_sample_df()
        result = add_bollinger_bands(df)
        cols = result.columns
        upper_col = [c for c in cols if "BBU" in c][0]
        lower_col = [c for c in cols if "BBL" in c][0]
        valid_mask = result[upper_col].notna() & result[lower_col].notna()
        assert (result[upper_col][valid_mask] >= result[lower_col][valid_mask]).all()


class TestATR:
    def test_atr_positive(self):
        df = _make_sample_df()
        result = add_atr(df)
        valid = result.dropna()
        assert (valid >= 0).all()


class TestComputeAll:
    def test_compute_all_adds_columns(self):
        df = _make_sample_df()
        result = compute_all_indicators(df)
        expected_cols = ["ema_fast", "ema_slow", "rsi", "macd_line", "atr", "bb_lower"]
        for col in expected_cols:
            assert col in result.columns, f"Missing column: {col}"

    def test_get_latest_indicators(self):
        df = _make_sample_df()
        df = compute_all_indicators(df)
        latest = get_latest_indicators(df)
        assert "close" in latest
        assert "rsi" in latest
        assert isinstance(latest["close"], float)
