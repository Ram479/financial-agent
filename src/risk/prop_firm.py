"""Funding Pips prop firm rules per phase (student/master/real)."""

from dataclasses import dataclass

from src.utils.logger import setup_logger

logger = setup_logger(__name__)


@dataclass
class PhaseRules:
    name: str
    profit_target: float
    daily_loss_limit: float
    max_drawdown: float
    min_trading_days: int


PHASE_RULES = {
    "student": PhaseRules(
        name="Student",
        profit_target=400.0,
        daily_loss_limit=250.0,
        max_drawdown=500.0,
        min_trading_days=0,
    ),
    "master": PhaseRules(
        name="Master",
        profit_target=300.0,
        daily_loss_limit=250.0,
        max_drawdown=500.0,
        min_trading_days=0,
    ),
    "real": PhaseRules(
        name="Real (Funded)",
        profit_target=0.0,  # No target, just trade profitably
        daily_loss_limit=250.0,
        max_drawdown=500.0,
        min_trading_days=0,
    ),
}


class PropFirmTracker:
    """Track prop firm progress and enforce phase-specific rules."""

    def __init__(self, config: dict):
        self.phase = config.get("prop_firm", {}).get("phase", "student")
        self.initial_balance = config.get("risk", {}).get("account_balance", 5000.0)

        # Override defaults from config if provided
        pf_config = config.get("prop_firm", {})
        for phase_key, rules in PHASE_RULES.items():
            prefix = phase_key
            if f"{prefix}_profit_target" in pf_config:
                rules.profit_target = pf_config[f"{prefix}_profit_target"]
            if f"{prefix}_daily_loss_limit" in pf_config:
                rules.daily_loss_limit = pf_config[f"{prefix}_daily_loss_limit"]
            if f"{prefix}_max_drawdown" in pf_config:
                rules.max_drawdown = pf_config[f"{prefix}_max_drawdown"]

    @property
    def rules(self) -> PhaseRules:
        return PHASE_RULES.get(self.phase, PHASE_RULES["student"])

    def get_progress(self, current_balance: float) -> dict:
        """Calculate progress towards phase completion."""
        rules = self.rules
        profit = current_balance - self.initial_balance
        drawdown = self.initial_balance - current_balance if current_balance < self.initial_balance else 0.0

        if rules.profit_target > 0:
            progress_pct = (profit / rules.profit_target) * 100
        else:
            progress_pct = 100.0  # Real account, no target

        drawdown_pct = (drawdown / rules.max_drawdown) * 100 if rules.max_drawdown > 0 else 0

        return {
            "phase": rules.name,
            "profit": profit,
            "profit_target": rules.profit_target,
            "progress_pct": min(progress_pct, 100.0),
            "drawdown": drawdown,
            "max_drawdown": rules.max_drawdown,
            "drawdown_pct": drawdown_pct,
            "daily_loss_limit": rules.daily_loss_limit,
            "passed": profit >= rules.profit_target and rules.profit_target > 0,
            "blown": drawdown >= rules.max_drawdown,
        }

    def check_compliance(self, daily_pnl: float, current_balance: float) -> tuple[bool, str]:
        """Check if current state complies with prop firm rules.

        Returns (is_compliant, reason)
        """
        rules = self.rules
        drawdown = self.initial_balance - current_balance

        if drawdown >= rules.max_drawdown:
            msg = f"MAX DRAWDOWN BREACHED: ${drawdown:.2f} >= ${rules.max_drawdown:.2f}"
            logger.error(msg)
            return False, msg

        if abs(daily_pnl) >= rules.daily_loss_limit and daily_pnl < 0:
            msg = f"DAILY LOSS LIMIT BREACHED: ${abs(daily_pnl):.2f} >= ${rules.daily_loss_limit:.2f}"
            logger.error(msg)
            return False, msg

        return True, "Compliant"
