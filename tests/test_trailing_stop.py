"""Tests for trailing stop profit protection."""

import pytest

from src.risk.trailing_stop import TrailedPosition, check_profit_protection, check_near_tp_close


def _make_position(**overrides) -> TrailedPosition:
    """Create a TrailedPosition with sensible defaults for testing."""
    defaults = dict(
        ticket=12345,
        symbol="XAGUSD",
        direction="BUY",
        entry_price=30.00,
        original_sl=29.00,
        original_tp=34.00,
        original_volume=0.01,
        initial_risk=1.00,
        current_sl=29.00,
        peak_pnl=0.0,
    )
    defaults.update(overrides)
    return TrailedPosition(**defaults)


class TestPeakTracking:
    """Peak P&L should only ratchet upward, never decrease."""

    def test_peak_increases_with_profit(self):
        pos = _make_position()
        check_profit_protection(pos, 5.0)
        assert pos.peak_pnl == 5.0
        check_profit_protection(pos, 10.0)
        assert pos.peak_pnl == 10.0

    def test_peak_never_decreases(self):
        pos = _make_position()
        check_profit_protection(pos, 20.0)
        assert pos.peak_pnl == 20.0
        check_profit_protection(pos, 10.0)
        assert pos.peak_pnl == 20.0  # Still 20, not 10

    def test_peak_ignores_negative_pnl(self):
        pos = _make_position()
        check_profit_protection(pos, -5.0)
        assert pos.peak_pnl == 0.0  # Never goes below initial 0

    def test_peak_seeded_from_adoption(self):
        pos = _make_position(peak_pnl=15.0)
        check_profit_protection(pos, 10.0)
        assert pos.peak_pnl == 15.0  # Keeps adoption seed


class TestTier1ProfitProtection:
    """Tier 1: peak > $15, close if current drops to 50% of peak."""

    def test_triggers_at_50pct_of_peak(self):
        pos = _make_position(peak_pnl=30.0)
        # 50% of $30 = $15 — should trigger at $15
        assert check_profit_protection(pos, 15.0) is True

    def test_triggers_below_50pct(self):
        pos = _make_position(peak_pnl=30.0)
        assert check_profit_protection(pos, 10.0) is True

    def test_does_not_trigger_above_50pct(self):
        pos = _make_position(peak_pnl=30.0)
        # $20 is above 50% of $30 ($15), and pullback ($10) is right at Tier 2 limit
        # but since both tiers could interact, test with value clearly above both
        assert check_profit_protection(pos, 20.01) is False

    def test_does_not_trigger_when_peak_below_threshold(self):
        pos = _make_position(peak_pnl=14.0)
        # Peak $14 < $15 threshold — Tier 1 should not activate
        assert check_profit_protection(pos, 7.0) is False

    def test_exact_threshold_boundary(self):
        pos = _make_position(peak_pnl=15.0)
        # 50% of $15 = $7.50, current = $7.50 — should trigger
        assert check_profit_protection(pos, 7.50) is True

    def test_real_scenario_silver_30_to_15(self):
        """The exact scenario that motivated this feature."""
        pos = _make_position(peak_pnl=30.30)
        # Drops to $15.15 (50% of $30.30) — Tier 1 triggers
        assert check_profit_protection(pos, 15.15) is True
        # At $21 — above 50% ($15.15) and pullback only $9.30 — safe
        pos2 = _make_position(peak_pnl=30.30)
        assert check_profit_protection(pos2, 21.0) is False


class TestTier2ProfitProtection:
    """Tier 2: peak > $8, close if pullback exceeds $10."""

    def test_triggers_on_10_dollar_pullback(self):
        pos = _make_position(peak_pnl=12.0)
        # Pullback = $12 - $2 = $10 — should trigger
        assert check_profit_protection(pos, 2.0) is True

    def test_does_not_trigger_small_pullback(self):
        pos = _make_position(peak_pnl=12.0)
        # Pullback = $12 - $5 = $7 — not enough
        assert check_profit_protection(pos, 5.0) is False

    def test_does_not_trigger_when_peak_below_threshold(self):
        pos = _make_position(peak_pnl=7.0)
        # Peak $7 < $8 threshold — Tier 2 should not activate
        assert check_profit_protection(pos, 0.5) is False

    def test_exact_pullback_boundary(self):
        pos = _make_position(peak_pnl=10.0)
        # Pullback = $10 - $0 = $10 — exactly $10, but current is 0 so won't trigger
        # (current_pnl <= 0 returns False before tier checks)
        assert check_profit_protection(pos, 0.0) is False
        # Pullback at $0.01 — pullback = $9.99 — not enough
        assert check_profit_protection(pos, 0.01) is False
        # But current of $0.01 with peak of $10.01 — pullback = $10 — triggers
        pos2 = _make_position(peak_pnl=10.01)
        assert check_profit_protection(pos2, 0.01) is True


class TestEdgeCases:
    """Edge cases and safety checks."""

    def test_never_closes_at_loss(self):
        """Profit protection must never trigger when P&L is negative."""
        pos = _make_position(peak_pnl=20.0)
        assert check_profit_protection(pos, -5.0) is False
        assert check_profit_protection(pos, -0.01) is False
        assert check_profit_protection(pos, 0.0) is False

    def test_zero_peak_no_trigger(self):
        pos = _make_position(peak_pnl=0.0)
        assert check_profit_protection(pos, 0.0) is False

    def test_peak_updates_then_triggers(self):
        """Simulate price climbing then pulling back."""
        pos = _make_position()
        # Climb to $20
        check_profit_protection(pos, 5.0)
        check_profit_protection(pos, 10.0)
        check_profit_protection(pos, 15.0)
        check_profit_protection(pos, 20.0)
        assert pos.peak_pnl == 20.0
        # Pull back — still above 50%
        assert check_profit_protection(pos, 12.0) is False
        # Pull back to exactly 50% = $10 — triggers
        assert check_profit_protection(pos, 10.0) is True

    def test_sell_position_same_logic(self):
        """Profit protection is P&L-based, not direction-dependent."""
        pos = _make_position(direction="SELL", peak_pnl=25.0)
        assert check_profit_protection(pos, 12.0) is True  # Below 50% of $25

    def test_tier1_takes_priority_over_tier2(self):
        """When both could trigger, Tier 1 fires first (checked first in code)."""
        pos = _make_position(peak_pnl=20.0)
        # 50% of $20 = $10, pullback from $20 would be $10 at current $10
        # Both tiers could trigger at $10 — Tier 1 fires first
        assert check_profit_protection(pos, 10.0) is True


class TestNearTPCloseBuy:
    """Near-TP close for BUY positions."""

    def test_triggers_on_pullback_from_90pct(self):
        """BUY: entry 85.20, TP 85.785 → target 0.585, 90% = 85.7265.
        Price reaches 85.75 (enters zone), then 85.77 (new best), then 85.74 → close.
        """
        pos = _make_position(
            direction="BUY", entry_price=85.20,
            original_tp=85.785, original_sl=84.80,
            initial_risk=0.40,
        )
        # Below 90% — no trigger
        assert check_near_tp_close(pos, 85.70) is False
        assert pos.near_tp_reached is False

        # Enters near-TP zone at 85.75 (progress ≈ 93.8%)
        assert check_near_tp_close(pos, 85.75) is False  # First entry — no pullback yet
        assert pos.near_tp_reached is True
        assert pos.near_tp_best_price == 85.75

        # Price rises — best ratchets up
        assert check_near_tp_close(pos, 85.77) is False
        assert pos.near_tp_best_price == 85.77

        # Price pulls back below best → triggers close
        assert check_near_tp_close(pos, 85.74) is True

    def test_no_close_when_price_keeps_rising(self):
        pos = _make_position(
            direction="BUY", entry_price=30.00,
            original_tp=31.00, original_sl=29.50,
            initial_risk=0.50,
        )
        # Price at 30.90 = 90% of target → enters zone
        assert check_near_tp_close(pos, 30.90) is False
        # Keeps going up — never triggers
        assert check_near_tp_close(pos, 30.95) is False
        assert check_near_tp_close(pos, 31.00) is False
        assert pos.near_tp_best_price == 31.00


class TestNearTPCloseSell:
    """Near-TP close for SELL positions."""

    def test_triggers_on_pullback_from_90pct(self):
        """SELL: entry 85.785, TP 85.20 → target 0.585, 90% = 85.2585.
        Price drops to 85.26 (enters zone), then 85.24 (new best), then 85.28 → close.
        """
        pos = _make_position(
            direction="SELL", entry_price=85.785,
            original_tp=85.20, original_sl=86.20,
            initial_risk=0.415,
        )
        # Below 90% — no trigger
        assert check_near_tp_close(pos, 85.30) is False
        assert pos.near_tp_reached is False

        # Enters near-TP zone at 85.26 (progress ≈ 89.7% → wait, let's be precise)
        # progress = (85.785 - 85.25) / 0.585 = 0.535/0.585 ≈ 91.5%
        assert check_near_tp_close(pos, 85.25) is False  # First entry
        assert pos.near_tp_reached is True
        assert pos.near_tp_best_price == 85.25

        # Price drops further — best ratchets down
        assert check_near_tp_close(pos, 85.22) is False
        assert pos.near_tp_best_price == 85.22

        # Price pulls back above best → triggers close
        assert check_near_tp_close(pos, 85.25) is True

    def test_no_close_when_price_keeps_falling(self):
        pos = _make_position(
            direction="SELL", entry_price=31.00,
            original_tp=30.00, original_sl=31.50,
            initial_risk=0.50,
        )
        # Price at 30.10 = 90% of target → enters zone
        assert check_near_tp_close(pos, 30.10) is False
        # Keeps going down — never triggers
        assert check_near_tp_close(pos, 30.05) is False
        assert check_near_tp_close(pos, 30.00) is False
        assert pos.near_tp_best_price == 30.00


class TestNearTPEdgeCases:
    """Edge cases for near-TP close."""

    def test_no_close_below_90pct(self):
        pos = _make_position(
            direction="BUY", entry_price=100.00,
            original_tp=110.00, original_sl=95.00,
            initial_risk=5.00,
        )
        # 80% of target = 108.00 — not in zone
        assert check_near_tp_close(pos, 108.00) is False
        assert pos.near_tp_reached is False
        # Even with pullback — never entered zone so no close
        assert check_near_tp_close(pos, 107.00) is False

    def test_no_close_when_no_tp_set(self):
        pos = _make_position(
            direction="BUY", entry_price=100.00,
            original_tp=0.0, original_sl=95.00,
            initial_risk=5.00,
        )
        assert check_near_tp_close(pos, 109.50) is False
        assert pos.near_tp_reached is False

    def test_best_price_ratchets_up_for_buy(self):
        pos = _make_position(
            direction="BUY", entry_price=100.00,
            original_tp=110.00, original_sl=95.00,
            initial_risk=5.00,
        )
        # Enter zone at 109 (90%)
        check_near_tp_close(pos, 109.00)
        assert pos.near_tp_best_price == 109.00
        # Ratchets up
        check_near_tp_close(pos, 109.50)
        assert pos.near_tp_best_price == 109.50
        # Does NOT ratchet down
        check_near_tp_close(pos, 109.20)
        assert pos.near_tp_best_price == 109.50

    def test_best_price_ratchets_down_for_sell(self):
        pos = _make_position(
            direction="SELL", entry_price=110.00,
            original_tp=100.00, original_sl=115.00,
            initial_risk=5.00,
        )
        # Enter zone at 101 (progress = 9/10 = 90%)
        check_near_tp_close(pos, 101.00)
        assert pos.near_tp_best_price == 101.00
        # Ratchets down
        check_near_tp_close(pos, 100.50)
        assert pos.near_tp_best_price == 100.50
        # Does NOT ratchet up
        check_near_tp_close(pos, 100.80)
        assert pos.near_tp_best_price == 100.50

    def test_no_trigger_when_price_negative(self):
        """Price below entry for BUY — not in profit, skip."""
        pos = _make_position(
            direction="BUY", entry_price=100.00,
            original_tp=110.00, original_sl=95.00,
            initial_risk=5.00,
        )
        assert check_near_tp_close(pos, 99.00) is False
