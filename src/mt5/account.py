"""Account information and daily P&L tracking."""

from datetime import datetime, timedelta

import MetaTrader5 as mt5
import pytz

from src.utils.logger import setup_logger

logger = setup_logger(__name__)


class AccountInfo:
    """Fetches and tracks account-level information from MT5."""

    def __init__(self):
        self._start_of_day_balance: float | None = None

    def get_info(self) -> dict | None:
        """Get current account information."""
        info = mt5.account_info()
        if info is None:
            logger.error("Failed to get account info: %s", mt5.last_error())
            return None

        return {
            "login": info.login,
            "server": info.server,
            "balance": info.balance,
            "equity": info.equity,
            "margin": info.margin,
            "free_margin": info.margin_free,
            "margin_level": info.margin_level,
            "profit": info.profit,
            "leverage": info.leverage,
            "currency": info.currency,
        }

    def get_balance(self) -> float:
        """Get current account balance."""
        info = self.get_info()
        return info["balance"] if info else 0.0

    def get_equity(self) -> float:
        """Get current account equity (balance + floating P&L)."""
        info = self.get_info()
        return info["equity"] if info else 0.0

    def get_floating_pnl(self) -> float:
        """Get total floating P&L from open positions."""
        info = self.get_info()
        return info["profit"] if info else 0.0

    def get_daily_pnl(self) -> float:
        """Calculate today's realized + unrealized P&L.

        Uses closed trades from today plus current floating P&L.
        """
        today_start = datetime.now(pytz.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )

        # Get today's closed deals
        deals = mt5.history_deals_get(today_start, datetime.now(pytz.utc))
        realized_pnl = 0.0
        if deals:
            for deal in deals:
                if deal.entry == mt5.DEAL_ENTRY_OUT or deal.entry == mt5.DEAL_ENTRY_INOUT:
                    realized_pnl += deal.profit + deal.commission + deal.swap

        # Add floating P&L
        floating_pnl = self.get_floating_pnl()

        total_daily_pnl = realized_pnl + floating_pnl
        logger.debug(
            "Daily P&L: realized=%.2f, floating=%.2f, total=%.2f",
            realized_pnl, floating_pnl, total_daily_pnl,
        )
        return total_daily_pnl

    def get_open_positions(self) -> list[dict]:
        """Get all currently open positions."""
        positions = mt5.positions_get()
        if positions is None:
            return []

        result = []
        for pos in positions:
            result.append({
                "ticket": pos.ticket,
                "symbol": pos.symbol,
                "type": "BUY" if pos.type == mt5.ORDER_TYPE_BUY else "SELL",
                "volume": pos.volume,
                "price_open": pos.price_open,
                "price_current": pos.price_current,
                "sl": pos.sl,
                "tp": pos.tp,
                "profit": pos.profit,
                "swap": pos.swap,
                "commission": pos.commission,
                "magic": pos.magic,
                "time": datetime.fromtimestamp(pos.time, tz=pytz.utc),
                "comment": pos.comment,
            })
        return result

    def get_open_position_count(self) -> int:
        """Count open positions."""
        positions = mt5.positions_get()
        return len(positions) if positions else 0

    def get_trade_history(self, days: int = 7) -> list[dict]:
        """Get recent closed trade history."""
        now = datetime.now(pytz.utc)
        from_date = now - timedelta(days=days)

        deals = mt5.history_deals_get(from_date, now)
        if deals is None:
            return []

        trades = []
        for deal in deals:
            if deal.entry == mt5.DEAL_ENTRY_OUT or deal.entry == mt5.DEAL_ENTRY_INOUT:
                trades.append({
                    "ticket": deal.ticket,
                    "order": deal.order,
                    "symbol": deal.symbol,
                    "type": "BUY" if deal.type == mt5.DEAL_TYPE_BUY else "SELL",
                    "volume": deal.volume,
                    "price": deal.price,
                    "profit": deal.profit,
                    "commission": deal.commission,
                    "swap": deal.swap,
                    "time": datetime.fromtimestamp(deal.time, tz=pytz.utc),
                    "comment": deal.comment,
                    "magic": deal.magic,
                    "net_pnl": deal.profit + deal.commission + deal.swap,
                })
        return trades
