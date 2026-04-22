"""VWAP (Volume Weighted Average Price) and Volume Profile analysis.

VWAP is the institutional benchmark — large funds buy below VWAP and sell above.
Volume Profile identifies the Point of Control (most traded price) and
Value Area (70% of volume range).
"""

import pandas as pd
import numpy as np

from src.utils.constants import VWAP_BAND_MULTIPLIER
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def calculate_vwap(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate VWAP and standard deviation bands.

    VWAP = cumulative(typical_price * volume) / cumulative(volume)

    Adds columns: vwap, vwap_upper_1, vwap_lower_1, vwap_upper_2, vwap_lower_2
    """
    if df is None or df.empty or "volume" not in df.columns:
        return df

    typical_price = (df["high"] + df["low"] + df["close"]) / 3.0
    vol = df["volume"].astype(float)

    cum_vol = vol.cumsum()
    cum_tp_vol = (typical_price * vol).cumsum()

    # Avoid division by zero
    cum_vol_safe = cum_vol.replace(0, np.nan)
    vwap = cum_tp_vol / cum_vol_safe

    df["vwap"] = vwap

    # Standard deviation bands
    squared_diff = ((typical_price - vwap) ** 2 * vol).cumsum()
    variance = squared_diff / cum_vol_safe
    std = np.sqrt(variance)

    for mult in VWAP_BAND_MULTIPLIER:
        df[f"vwap_upper_{int(mult)}"] = vwap + (std * mult)
        df[f"vwap_lower_{int(mult)}"] = vwap - (std * mult)

    return df


def calculate_volume_profile(df: pd.DataFrame, num_bins: int = 50) -> dict:
    """Calculate Volume Profile — volume at each price level.

    Returns:
        {
            'poc': float,           # Point of Control (highest volume price)
            'vah': float,           # Value Area High
            'val': float,           # Value Area Low
            'profile': list,        # (price, volume) bins
        }
    """
    if df is None or df.empty or "volume" not in df.columns:
        return {"poc": 0.0, "vah": 0.0, "val": 0.0, "profile": []}

    price_min = df["low"].min()
    price_max = df["high"].max()

    if price_min == price_max:
        return {"poc": float(price_min), "vah": float(price_max),
                "val": float(price_min), "profile": []}

    # Create price bins
    bin_edges = np.linspace(price_min, price_max, num_bins + 1)
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2

    # Distribute volume across bins
    volumes = np.zeros(num_bins)
    for _, row in df.iterrows():
        low_idx = max(0, np.searchsorted(bin_edges, row["low"]) - 1)
        high_idx = min(num_bins - 1, np.searchsorted(bin_edges, row["high"]) - 1)
        if low_idx <= high_idx:
            share = row["volume"] / (high_idx - low_idx + 1) if (high_idx - low_idx + 1) > 0 else 0
            volumes[low_idx:high_idx + 1] += share

    # Point of Control = price level with most volume
    poc_idx = np.argmax(volumes)
    poc = float(bin_centers[poc_idx])

    # Value Area = expand from POC until 70% of total volume
    total_vol = volumes.sum()
    target_vol = total_vol * 0.70

    accumulated = volumes[poc_idx]
    va_low_idx = poc_idx
    va_high_idx = poc_idx

    while accumulated < target_vol and (va_low_idx > 0 or va_high_idx < num_bins - 1):
        expand_up = volumes[va_high_idx + 1] if va_high_idx < num_bins - 1 else 0
        expand_down = volumes[va_low_idx - 1] if va_low_idx > 0 else 0

        if expand_up >= expand_down and va_high_idx < num_bins - 1:
            va_high_idx += 1
            accumulated += expand_up
        elif va_low_idx > 0:
            va_low_idx -= 1
            accumulated += expand_down
        else:
            break

    vah = float(bin_centers[va_high_idx])
    val = float(bin_centers[va_low_idx])

    profile = [(float(bin_centers[i]), float(volumes[i])) for i in range(num_bins)]

    logger.debug("Volume Profile: POC=%.5f, VAH=%.5f, VAL=%.5f", poc, vah, val)

    return {
        "poc": poc,
        "vah": vah,
        "val": val,
        "profile": profile,
    }


def get_vwap_bias(df: pd.DataFrame) -> dict:
    """Determine bias relative to VWAP.

    Returns:
        {
            'vwap': float,
            'above_vwap': bool,
            'distance_pct': float,  # % distance from VWAP
            'score': float,         # -1 to 1 bias score
        }
    """
    if df is None or df.empty:
        return {"vwap": 0.0, "above_vwap": False, "distance_pct": 0.0, "score": 0.0}

    df = calculate_vwap(df)

    if "vwap" not in df.columns or pd.isna(df["vwap"].iloc[-1]):
        return {"vwap": 0.0, "above_vwap": False, "distance_pct": 0.0, "score": 0.0}

    current_price = float(df["close"].iloc[-1])
    vwap = float(df["vwap"].iloc[-1])

    if vwap == 0:
        return {"vwap": 0.0, "above_vwap": False, "distance_pct": 0.0, "score": 0.0}

    above = current_price > vwap
    distance_pct = (current_price - vwap) / vwap * 100

    # Score: positive = bullish (above VWAP), negative = bearish
    # Stronger score if closer to VWAP (better entry) or well above (strong trend)
    if abs(distance_pct) < 0.1:
        score = 0.5 if above else -0.5  # At VWAP — potential bounce
    elif abs(distance_pct) < 0.5:
        score = 0.7 if above else -0.7  # Near VWAP
    else:
        score = 0.3 if above else -0.3  # Far from VWAP

    return {
        "vwap": vwap,
        "above_vwap": above,
        "distance_pct": round(distance_pct, 3),
        "score": score,
    }
