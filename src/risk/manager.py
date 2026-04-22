"""SAFETY-CRITICAL: Risk manager — daily loss cap, drawdown cap, trade gate.

Every order MUST pass through can_trade() and validate_signal() — NO BYPASS.

Enhanced with anti-revenge trading guard and session-aware risk adjustments.
"""

from dataclasses import dataclass
from datetime import datetime

import pytz

from src.mt5.account import AccountInfo
from src.risk.prop_firm import PropFirmTracker
from src.risk.position_sizer import calculate_risk_amount
from src.risk.anti_revenge import AntiRevengeGuard
from src.utils.constants import (
    DAILY_LOSS_LIMIT, MAX_DRAWDOWN, SLIPPAGE_BUFFER,
    MAX_SIMULTANEOUS_POSITIONS, MIN_RISK_REWARD_RATIO,
    ACCOUNT_BALANCE, MAX_RISK_PER_TRADE,
)
from src.utils.logger import setup_logger, get_trade_logger

logger = setup_logger(__name__)
trade_logger = get_trade_logger()


@dataclass
class RiskCheckResult:
    allowed: bool
    reason: str


class RiskManager:
    """Central risk gate — all trades MUST pass through here.

    Enforces:
    - Daily loss cap ($250)
    - Max drawdown ($500 from initial balance)
    - Max 3 simultaneous positions
    - Min R:R ratio of 1:2
    - Slippage buffer ($15)
    - Anti-revenge trading (consecutive loss limits, cooldown, lot reduction)
    - Max 8 trades per day
    """

    def __init__(self, config: dict):
        risk_config = config.get("risk", {})
        self.daily_loss_limit = risk_config.get("daily_loss_limit", DAILY_LOSS_LIMIT)
        self.max_drawdown = risk_config.get("max_drawdown", MAX_DRAWDOWN)
        self.slippage_buffer = risk_config.get("slippage_buffer", SLIPPAGE_BUFFER)
        self.max_positions = risk_config.get("max_positions", MAX_SIMULTANEOUS_POSITIONS)
        self.min_rr_ratio = risk_config.get("min_rr_ratio", MIN_RISK_REWARD_RATIO)
        self.initial_balance = risk_config.get("account_balance", ACCOUNT_BALANCE)

        self.account = AccountInfo()
        self.prop_firm = PropFirmTracker(config)
        self.revenge_guard = AntiRevengeGuard()

        # Trading lock — set True to completely halt trading
        self._locked = False
        self._lock_reason = ""
        self._lock_time: datetime | None = None

    @property
    def is_locked(self) -> bool:
        return self._locked

    @property
    def lock_reason(self) -> str:
        return self._lock_reason

    def lock_trading(self, reason: str):
        """Lock all trading — emergency stop."""
        self._locked = True
        self._lock_reason = reason
        self._lock_time = datetime.now(pytz.utc)
        trade_logger.info("TRADING LOCKED: %s", reason)
        logger.error("TRADING LOCKED: %s", reason)

    def unlock_trading(self):
        """Unlock trading — requires explicit action."""
        self._locked = False
        self._lock_reason = ""
        self._lock_time = None
        trade_logger.info("TRADING UNLOCKED")
        logger.info("Trading unlocked")

    def can_trade(self) -> RiskCheckResult:
        """Master gate — check if trading is allowed right now.

        Checks:
        1. Trading lock
        2. Daily loss limit
        3. Max drawdown
        4. Position count
        5. Prop firm compliance
        """
        # Check 1: Trading lock
        if self._locked:
            return RiskCheckResult(
                allowed=False,
                reason=f"Trading locked: {self._lock_reason}",
            )

        # Check 2: Daily loss limit
        daily_pnl = self.account.get_daily_pnl()
        if daily_pnl <= -self.daily_loss_limit:
            self.lock_trading(f"Daily loss limit reached: ${abs(daily_pnl):.2f} >= ${self.daily_loss_limit:.2f}")
            return RiskCheckResult(
                allowed=False,
                reason=f"Daily loss limit reached: ${abs(daily_pnl):.2f}",
            )

        # Check 3: Max drawdown
        equity = self.account.get_equity()
        min_equity = self.initial_balance - self.max_drawdown
        if equity <= min_equity:
            self.lock_trading(
                f"Max drawdown reached: equity ${equity:.2f} <= min ${min_equity:.2f}"
            )
            return RiskCheckResult(
                allowed=False,
                reason=f"Max drawdown reached: equity ${equity:.2f}",
            )

        # Check 4: Position count
        open_positions = self.account.get_open_position_count()
        if open_positions >= self.max_positions:
            return RiskCheckResult(
                allowed=False,
                reason=f"Max positions reached: {open_positions}/{self.max_positions}",
            )

        # Check 5: Prop firm compliance
        balance = self.account.get_balance()
        compliant, reason = self.prop_firm.check_compliance(daily_pnl, balance)
        if not compliant:
            self.lock_trading(f"Prop firm violation: {reason}")
            return RiskCheckResult(allowed=False, reason=reason)

        # Check 6: Anti-revenge trading guard
        revenge_ok, revenge_reason = self.revenge_guard.check_allowed()
        if not revenge_ok:
            return RiskCheckResult(allowed=False, reason=revenge_reason)

        return RiskCheckResult(allowed=True, reason="All checks passed")

    def validate_signal(self, symbol: str, direction: str, entry: float,
                        stop_loss: float, take_profit: float,
                        lot_size: float) -> RiskCheckResult:
        """Validate a specific trade signal against risk rules.

        Checks:
        1. can_trade() passes
        2. R:R ratio >= minimum
        3. Risk amount within daily remaining budget
        4. Slippage buffer accounted for
        """
        # Check 1: General trading allowed
        can = self.can_trade()
        if not can.allowed:
            return can

        # Check 2: R:R ratio
        risk = abs(entry - stop_loss)
        reward = abs(take_profit - entry)
        if risk == 0:
            return RiskCheckResult(allowed=False, reason="SL equals entry — invalid")

        rr_ratio = reward / risk
        if rr_ratio < self.min_rr_ratio:
            return RiskCheckResult(
                allowed=False,
                reason=f"R:R ratio {rr_ratio:.1f} < min {self.min_rr_ratio:.1f}",
            )

        # Check 3: HARD PER-TRADE CAP — single trade cannot risk more than $100
        dollar_risk = calculate_risk_amount(symbol, entry, stop_loss, lot_size)
        total_risk = dollar_risk + self.slippage_buffer

        if total_risk > MAX_RISK_PER_TRADE:
            return RiskCheckResult(
                allowed=False,
                reason=(
                    f"BLOCKED: Single trade risk ${total_risk:.2f} exceeds "
                    f"max per-trade limit ${MAX_RISK_PER_TRADE:.2f}"
                ),
            )

        # Check 4: Dollar risk within daily remaining budget
        daily_pnl = self.account.get_daily_pnl()
        remaining_budget = self.daily_loss_limit - abs(min(daily_pnl, 0))

        if total_risk > remaining_budget:
            return RiskCheckResult(
                allowed=False,
                reason=(
                    f"Risk ${total_risk:.2f} (trade=${dollar_risk:.2f} + slippage=${self.slippage_buffer:.2f}) "
                    f"exceeds remaining daily budget ${remaining_budget:.2f}"
                ),
            )

        trade_logger.info(
            "RISK_APPROVED | %s %s %.2f @ %.5f | SL=%.5f TP=%.5f | "
            "Risk=$%.2f | R:R=1:%.1f | Daily P&L=$%.2f | Budget=$%.2f",
            direction, symbol, lot_size, entry, stop_loss, take_profit,
            total_risk, rr_ratio, daily_pnl, remaining_budget,
        )

        return RiskCheckResult(allowed=True, reason="Signal approved")

    def get_risk_state(self) -> dict:
        """Get current risk state summary."""
        daily_pnl = self.account.get_daily_pnl()
        balance = self.account.get_balance()
        equity = self.account.get_equity()
        positions = self.account.get_open_position_count()

        drawdown = self.initial_balance - equity
        daily_remaining = self.daily_loss_limit - abs(min(daily_pnl, 0))
        drawdown_remaining = self.max_drawdown - max(drawdown, 0)

        return {
            "locked": self._locked,
            "lock_reason": self._lock_reason,
            "balance": balance,
            "equity": equity,
            "daily_pnl": daily_pnl,
            "daily_loss_limit": self.daily_loss_limit,
            "daily_remaining": daily_remaining,
            "drawdown": drawdown,
            "max_drawdown": self.max_drawdown,
            "drawdown_remaining": drawdown_remaining,
            "open_positions": positions,
            "max_positions": self.max_positions,
            "slippage_buffer": self.slippage_buffer,
            "prop_firm": self.prop_firm.get_progress(balance),
            "anti_revenge": self.revenge_guard.get_state(),
        }

    def get_adjusted_lot_size(self, base_lot: float) -> float:
        """Get lot size adjusted for consecutive losses."""
        return self.revenge_guard.get_adjusted_lot_size(base_lot)

    def record_trade_result(self, pnl: float):
        """Record a trade result for anti-revenge tracking."""
        self.revenge_guard.record_trade_result(pnl)
