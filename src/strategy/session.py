"""Session-based trading filters — London, New York, Asian sessions.

Gold moves most during London-NY overlap (13:00-16:00 UTC).
Crypto sees peak volatility during US hours.
Asian session forms ranges that London often sweeps.
"""

from datetime import datetime

import pytz

from src.utils.constants import (
    SESSION_ASIAN_START, SESSION_ASIAN_END,
    SESSION_LONDON_START, SESSION_LONDON_END,
    SESSION_NEWYORK_START, SESSION_NEWYORK_END,
    SESSION_OVERLAP_START, SESSION_OVERLAP_END,
)
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def get_current_session() -> dict:
    """Determine which trading sessions are currently active.

    Returns:
        {
            'asian': bool,
            'london': bool,
            'new_york': bool,
            'overlap': bool,      # London-NY overlap (best for metals)
            'session_name': str,   # Human-readable active session
            'quality': str,        # 'high', 'medium', 'low'
        }
    """
    now = datetime.now(pytz.utc)
    hour = now.hour

    asian = SESSION_ASIAN_START <= hour < SESSION_ASIAN_END
    london = SESSION_LONDON_START <= hour < SESSION_LONDON_END
    new_york = SESSION_NEWYORK_START <= hour < SESSION_NEWYORK_END
    overlap = SESSION_OVERLAP_START <= hour < SESSION_OVERLAP_END

    # Determine primary session name
    if overlap:
        session_name = "London-NY Overlap"
        quality = "high"
    elif london and not new_york:
        session_name = "London"
        quality = "high"
    elif new_york and not london:
        session_name = "New York"
        quality = "medium"
    elif asian:
        session_name = "Asian"
        quality = "low"
    else:
        session_name = "Off-Hours"
        quality = "low"

    return {
        "asian": asian,
        "london": london,
        "new_york": new_york,
        "overlap": overlap,
        "session_name": session_name,
        "quality": quality,
        "hour_utc": hour,
    }


def check_session_filter(symbol: str) -> tuple[bool, str]:
    """Check if the current session is suitable for trading a given symbol.

    Gold/Silver: Best during London and NY. Avoid Asian-only.
    Crypto: Can trade anytime but best during US overlap.

    Returns (is_suitable, reason)
    """
    session = get_current_session()

    if "XA" in symbol or "XAU" in symbol:
        # Metals — strongly prefer London/NY
        if session["overlap"]:
            return True, f"Session: {session['session_name']} (PRIME TIME for metals)"
        elif session["london"] or session["new_york"]:
            return True, f"Session: {session['session_name']} (good for metals)"
        elif session["asian"]:
            return False, f"Session: Asian (metals low volatility — avoid entries)"
        else:
            return False, f"Session: Off-hours (markets may have wide spreads)"

    elif "BTC" in symbol or "ETH" in symbol:
        # Crypto — 24/7 but best during US hours
        if session["new_york"] or session["overlap"]:
            return True, f"Session: {session['session_name']} (peak crypto volume)"
        elif session["london"]:
            return True, f"Session: London (moderate crypto volume)"
        else:
            return True, f"Session: {session['session_name']} (crypto trades 24/7)"

    # Unknown symbol — allow but note session
    return True, f"Session: {session['session_name']}"


def get_session_score(symbol: str) -> float:
    """Get a session quality score for the symbol (0.0 to 1.0).

    Used to weight signal quality based on trading session.
    """
    session = get_current_session()

    if "XA" in symbol or "XAU" in symbol:
        if session["overlap"]:
            return 1.0
        elif session["london"]:
            return 0.85
        elif session["new_york"]:
            return 0.75
        elif session["asian"]:
            return 0.3
        return 0.2

    elif "BTC" in symbol or "ETH" in symbol:
        if session["overlap"] or session["new_york"]:
            return 0.9
        elif session["london"]:
            return 0.7
        return 0.5

    return 0.5
