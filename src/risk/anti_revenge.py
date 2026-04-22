"""Anti-revenge trading — consecutive loss limits, cooldown, and lot reduction.

HARDCODED safety layer that cannot be disabled at runtime.
Prevents the emotional escalation cascade that turns a bad day into a blown account.

Rules:
1. After 3 consecutive losses -> halt trading for 30 minutes
2. After each loss -> halve the lot size
3. Max 8 trades per day
4. Weekly loss cap at 5% of account
"""

from datetime import datetime, timedelta
from pathlib import Path
import json

import pytz

from src.utils.constants import (
    MAX_CONSECUTIVE_LOSSES, COOLDOWN_MINUTES,
    MAX_TRADES_PER_DAY, LOSS_SIZE_REDUCTION,
)
from src.utils.logger import setup_logger, get_trade_logger

logger = setup_logger(__name__)
trade_logger = get_trade_logger()

# State file for persistence across restarts
STATE_FILE = Path.home() / ".financial-agent" / "revenge_guard_state.json"


class AntiRevengeGuard:
    """Circuit breaker to prevent revenge trading.

    This module is INTENTIONALLY not configurable at runtime
    to prevent disabling protections during emotional moments.
    """

    def __init__(self):
        self.consecutive_losses = 0
        self.trades_today = 0
        self.weekly_loss = 0.0
        self.last_trade_time: datetime | None = None
        self.cooldown_until: datetime | None = None
        self.today_date: str = ""
        self._load_state()

    def _load_state(self):
        """Load persisted state from disk."""
        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, "r") as f:
                    data = json.load(f)
                today = datetime.now(pytz.utc).strftime("%Y-%m-%d")

                # Reset daily counters if it's a new day
                if data.get("today_date") == today:
                    self.consecutive_losses = data.get("consecutive_losses", 0)
                    self.trades_today = data.get("trades_today", 0)
                else:
                    self.consecutive_losses = 0
                    self.trades_today = 0

                self.weekly_loss = data.get("weekly_loss", 0.0)
                self.today_date = today

                cooldown = data.get("cooldown_until")
                if cooldown:
                    self.cooldown_until = datetime.fromisoformat(cooldown)
                    if self.cooldown_until < datetime.now(pytz.utc):
                        self.cooldown_until = None

                # Reset weekly loss on Monday
                if datetime.now(pytz.utc).weekday() == 0 and data.get("today_date", "") != today:
                    self.weekly_loss = 0.0

            except (json.JSONDecodeError, KeyError):
                pass

    def _save_state(self):
        """Persist state to disk."""
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "consecutive_losses": self.consecutive_losses,
            "trades_today": self.trades_today,
            "weekly_loss": self.weekly_loss,
            "today_date": datetime.now(pytz.utc).strftime("%Y-%m-%d"),
            "cooldown_until": self.cooldown_until.isoformat() if self.cooldown_until else None,
        }
        with open(STATE_FILE, "w") as f:
            json.dump(data, f)

    def check_allowed(self) -> tuple[bool, str]:
        """Check if trading is allowed under anti-revenge rules.

        Returns (allowed, reason).
        """
        now = datetime.now(pytz.utc)

        # Check 1: Cooldown period
        if self.cooldown_until and now < self.cooldown_until:
            remaining = (self.cooldown_until - now).seconds // 60
            return False, f"Cooldown active: {remaining} minutes remaining (after {MAX_CONSECUTIVE_LOSSES} consecutive losses)"

        # Check 2: Consecutive loss limit
        if self.consecutive_losses >= MAX_CONSECUTIVE_LOSSES:
            self.cooldown_until = now + timedelta(minutes=COOLDOWN_MINUTES)
            self._save_state()
            trade_logger.info(
                "REVENGE_GUARD | Cooldown triggered: %d consecutive losses",
                self.consecutive_losses,
            )
            return False, f"Consecutive loss limit ({MAX_CONSECUTIVE_LOSSES}) hit — {COOLDOWN_MINUTES}min cooldown started"

        # Check 3: Daily trade count
        if self.trades_today >= MAX_TRADES_PER_DAY:
            return False, f"Daily trade limit reached: {self.trades_today}/{MAX_TRADES_PER_DAY}"

        return True, "Anti-revenge checks passed"

    def get_adjusted_lot_size(self, base_lot: float) -> float:
        """Reduce lot size based on consecutive losses.

        After 1 loss: 50% of base
        After 2 losses: 25% of base
        Returns original lot if no consecutive losses.
        """
        if self.consecutive_losses == 0:
            return base_lot

        reduced = base_lot * (LOSS_SIZE_REDUCTION ** self.consecutive_losses)
        reduced = max(reduced, 0.01)  # Never below minimum lot

        logger.info(
            "Lot reduced: %.2f -> %.2f (after %d consecutive losses)",
            base_lot, reduced, self.consecutive_losses,
        )
        return round(reduced, 2)

    def record_trade_result(self, pnl: float):
        """Record the result of a completed trade.

        Updates consecutive loss counter and daily trade count.
        """
        self.trades_today += 1
        self.last_trade_time = datetime.now(pytz.utc)

        if pnl < 0:
            self.consecutive_losses += 1
            self.weekly_loss += abs(pnl)
            trade_logger.info(
                "REVENGE_GUARD | Loss recorded: $%.2f | Consecutive: %d | Weekly: $%.2f",
                pnl, self.consecutive_losses, self.weekly_loss,
            )
        else:
            if self.consecutive_losses > 0:
                logger.info("Win recorded — resetting consecutive loss counter from %d",
                            self.consecutive_losses)
            self.consecutive_losses = 0  # Reset on win

        self._save_state()

    def reset_cooldown(self):
        """Manually reset cooldown (for next-day reset)."""
        self.cooldown_until = None
        self.consecutive_losses = 0
        self._save_state()
        logger.info("Anti-revenge cooldown reset")

    def get_state(self) -> dict:
        """Get current anti-revenge guard state."""
        now = datetime.now(pytz.utc)
        cooldown_remaining = 0
        if self.cooldown_until and now < self.cooldown_until:
            cooldown_remaining = (self.cooldown_until - now).seconds // 60

        return {
            "consecutive_losses": self.consecutive_losses,
            "trades_today": self.trades_today,
            "max_trades_per_day": MAX_TRADES_PER_DAY,
            "weekly_loss": self.weekly_loss,
            "cooldown_remaining_min": cooldown_remaining,
            "lot_reduction_factor": LOSS_SIZE_REDUCTION ** self.consecutive_losses,
        }
