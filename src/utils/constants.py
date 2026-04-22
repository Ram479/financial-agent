"""Constants used across the financial agent."""

import MetaTrader5 as mt5

# --- Timeframe Mapping ---
TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
    "D1": mt5.TIMEFRAME_D1,
}

# Timeframe weights for multi-timeframe analysis
TIMEFRAME_WEIGHTS = {
    "D1": 0.30,
    "H4": 0.25,
    "H1": 0.20,
    "M15": 0.15,
    "M5": 0.07,
    "M1": 0.03,
}

# Number of candles to fetch per timeframe
TIMEFRAME_CANDLE_COUNT = {
    "M1": 200,
    "M5": 200,
    "M15": 200,
    "H1": 200,
    "H4": 200,
    "D1": 100,
}

# --- Symbol Aliases ---
SYMBOL_ALIASES = {
    "SILVER": "XAGUSD",
    "GOLD": "XAUUSD",
    "BTC": "BTCUSD",
    "ETH": "ETHUSD",
    "XAG": "XAGUSD",
    "XAU": "XAUUSD",
}

# Supported symbols
SUPPORTED_SYMBOLS = ["XAGUSD", "XAUUSD", "BTCUSD", "ETHUSD"]

# --- Risk Defaults ---
ACCOUNT_BALANCE = 5000.0
DAILY_LOSS_LIMIT = 200.0
MAX_DRAWDOWN = 500.0
SLIPPAGE_BUFFER = 15.0
MAX_SIMULTANEOUS_POSITIONS = 1
MIN_RISK_REWARD_RATIO = 2.0
MAX_RISK_PER_TRADE = 100.0  # HARD CAP — single trade cannot lose more than this

# --- Magic Number (identifies our orders in MT5) ---
MAGIC_NUMBER = 234100

# --- Trading Modes ---
MODE_ALERT = "alert"
MODE_AUTO = "auto"

# --- Signal Types ---
SIGNAL_BUY = "BUY"
SIGNAL_SELL = "SELL"
SIGNAL_NONE = "NONE"

# --- Bias Types ---
BIAS_BULLISH = "BULLISH"
BIAS_BEARISH = "BEARISH"
BIAS_NEUTRAL = "NEUTRAL"

# --- Indicator Defaults ---
EMA_FAST = 9
EMA_SLOW = 21
EMA_TREND = 50
SMA_200 = 200
RSI_PERIOD = 14
RSI_OVERBOUGHT = 70
RSI_OVERSOLD = 30
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
BB_PERIOD = 20
BB_STD = 2
ATR_PERIOD = 14

# --- Confluence Thresholds ---
MIN_CONFLUENCE_SCORE = 0.50
STRONG_CONFLUENCE_SCORE = 0.75

# --- Fibonacci Levels ---
FIB_LEVELS = [0.236, 0.382, 0.5, 0.618, 0.786]
FIB_EXTENSIONS = [1.0, 1.272, 1.618, 2.618]
FIB_GOLDEN_POCKET = (0.618, 0.786)  # Best reversal zone

# --- Session Times (UTC hours) ---
SESSION_ASIAN_START = 0
SESSION_ASIAN_END = 9
SESSION_LONDON_START = 7
SESSION_LONDON_END = 16
SESSION_NEWYORK_START = 13
SESSION_NEWYORK_END = 22
SESSION_OVERLAP_START = 13  # London-NY overlap
SESSION_OVERLAP_END = 16

# --- Anti-Revenge Trading ---
MAX_CONSECUTIVE_LOSSES = 3
COOLDOWN_MINUTES = 30
MAX_TRADES_PER_DAY = 8
LOSS_SIZE_REDUCTION = 0.5  # Halve lot after each consecutive loss

# --- Candlestick Pattern Thresholds ---
PIN_BAR_WICK_RATIO = 2.0  # Wick must be 2x body size
DOJI_BODY_RATIO = 0.05  # Body < 5% of range = doji
ENGULFING_MIN_BODY = 0.6  # Engulfing body must be > 60% of range

# --- Market Structure ---
SWING_LOOKBACK = 5  # Candles on each side for swing detection

# --- VWAP ---
VWAP_BAND_MULTIPLIER = [1.0, 2.0, 3.0]  # Standard deviation bands

# --- Trailing Stop ---
ATR_TRAILING_MULTIPLIER = 2.0  # Trail at 2x ATR
BREAKEVEN_TRIGGER_R = 1.0  # Move to breakeven after 1R profit
PARTIAL_TP_LEVELS = [1.0, 2.0]  # Take partial at 1R and 2R
PARTIAL_TP_PERCENTS = [0.33, 0.33]  # 33% at each level, 34% trails

# --- Near-TP Close ---
NEAR_TP_THRESHOLD_PCT = 0.90  # Near-TP zone: price within 90% of entry→TP distance

# --- Profit Protection (peak P&L tracking) ---
PEAK_PROFIT_TIER1_THRESHOLD = 15.0   # If peak > $15, close when current drops to 50% of peak
PEAK_PROFIT_TIER1_CLOSE_PCT = 0.50
PEAK_PROFIT_TIER2_THRESHOLD = 8.0    # If peak > $8, close when pullback exceeds $10
PEAK_PROFIT_TIER2_PULLBACK = 10.0

# --- Watch Loop ---
WATCH_INTERVAL_SECONDS = 30
