"""Pre-trade filters: spread, volatility, time, session, and news filters."""

from datetime import datetime

import pytz

from src.mt5.symbols import get_symbol_info, get_current_price
from src.strategy.session import check_session_filter
from src.utils.logger import setup_logger

logger = setup_logger(__name__)

# Maximum spread in points before rejecting a trade
MAX_SPREAD_MULTIPLIER = 3.0  # Reject if spread > 3x typical


def check_spread_filter(symbol: str) -> tuple[bool, str]:
    """Check if current spread is acceptable for trading.

    Returns (is_acceptable, reason)
    """
    info = get_symbol_info(symbol)
    if info is None:
        return False, f"Cannot get info for {symbol}"

    price_data = get_current_price(symbol)
    if price_data is None:
        return False, f"Cannot get price for {symbol}"

    spread = price_data["spread"]
    point = info["point"]
    spread_points = info["spread"]

    # For metals, typical spread is 20-50 points (gold), 80-120 points (silver)
    # For crypto, it can be wider
    if symbol == "XAGUSD":
        max_spread = 150 * point  # Silver has wider spreads than gold
    elif "XA" in symbol:
        max_spread = 80 * point  # Max 80 points for gold
    elif "BTC" in symbol:
        max_spread = 500 * point
    elif "ETH" in symbol:
        max_spread = 300 * point
    else:
        max_spread = 100 * point

    if spread > max_spread:
        msg = f"Spread too wide: {spread:.5f} > max {max_spread:.5f}"
        logger.warning(msg)
        return False, msg

    return True, f"Spread OK: {spread:.5f}"


def check_volatility_filter(atr: float, close: float, symbol: str) -> tuple[bool, str]:
    """Check if volatility (ATR) is within acceptable range.

    Too low = no opportunity, too high = too risky.
    """
    if atr is None or close is None or close == 0:
        return True, "No ATR data, skipping filter"

    atr_pct = (atr / close) * 100

    # ATR as % of price thresholds
    if "XA" in symbol:
        min_atr_pct = 0.1
        max_atr_pct = 3.0
    elif "BTC" in symbol or "ETH" in symbol:
        min_atr_pct = 0.3
        max_atr_pct = 8.0
    else:
        min_atr_pct = 0.1
        max_atr_pct = 5.0

    if atr_pct < min_atr_pct:
        msg = f"Volatility too low: ATR {atr_pct:.2f}% < {min_atr_pct}%"
        logger.info(msg)
        return False, msg

    if atr_pct > max_atr_pct:
        msg = f"Volatility too high: ATR {atr_pct:.2f}% > {max_atr_pct}%"
        logger.warning(msg)
        return False, msg

    return True, f"Volatility OK: ATR {atr_pct:.2f}%"


def check_time_filter() -> tuple[bool, str]:
    """Check if current time is suitable for trading.

    Avoids:
    - Weekend (Saturday/Sunday)
    - Major session overlaps with extreme volatility (optional)
    - Right before market close
    """
    now = datetime.now(pytz.utc)

    # No trading on weekends
    if now.weekday() >= 5:
        return False, "Weekend — markets closed"

    # Avoid trading in the last 30 min before daily close (risky spreads)
    hour = now.hour
    if hour == 23 and now.minute >= 30:
        return False, "Too close to daily candle close"

    return True, f"Time OK: {now.strftime('%H:%M UTC')} ({['Mon','Tue','Wed','Thu','Fri'][now.weekday()]})"


def run_all_filters(symbol: str, atr: float | None = None,
                    close: float | None = None) -> tuple[bool, list[str]]:
    """Run all pre-trade filters.

    Returns (all_passed, list_of_messages)
    """
    results = []
    all_passed = True

    # Time filter
    passed, msg = check_time_filter()
    results.append(msg)
    if not passed:
        all_passed = False

    # Spread filter
    passed, msg = check_spread_filter(symbol)
    results.append(msg)
    if not passed:
        all_passed = False

    # Volatility filter
    if atr is not None and close is not None:
        passed, msg = check_volatility_filter(atr, close, symbol)
        results.append(msg)
        if not passed:
            all_passed = False

    # Session filter (metals need London/NY, crypto is more flexible)
    passed, msg = check_session_filter(symbol)
    results.append(msg)
    if not passed:
        all_passed = False

    return all_passed, results
