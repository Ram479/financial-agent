"""Default configuration values."""

DEFAULTS = {
    "mt5": {
        "login": None,
        "password": None,
        "server": None,
        "path": None,  # MT5 terminal path, auto-detected if None
    },
    "trading": {
        "mode": "alert",  # "alert" or "auto"
        "symbols": ["XAGUSD", "XAUUSD", "BTCUSD", "ETHUSD"],
        "default_lot_size": 0.02,
    },
    "risk": {
        "account_balance": 5000.0,
        "daily_loss_limit": 250.0,
        "max_drawdown": 500.0,
        "slippage_buffer": 15.0,
        "max_positions": 1,
        "min_rr_ratio": 2.0,
    },
    "prop_firm": {
        "phase": "student",  # "student", "master", "real"
        "student_profit_target": 400.0,
        "student_daily_loss_limit": 250.0,
        "student_max_drawdown": 500.0,
        "master_profit_target": 300.0,
        "master_daily_loss_limit": 250.0,
        "master_max_drawdown": 500.0,
        "real_daily_loss_limit": 250.0,
        "real_max_drawdown": 500.0,
    },
    "analysis": {
        "min_confluence": 0.60,
        "timeframes": ["M1", "M5", "M15", "H1", "H4", "D1"],
    },
    "watch": {
        "interval_seconds": 30,
        "sound_alerts": False,
    },
}
