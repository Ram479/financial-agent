"""Tests for the risk manager — SAFETY-CRITICAL."""

import pytest
from unittest.mock import patch, MagicMock

from src.risk.manager import RiskManager


def _make_config(**overrides):
    """Create a test config dict."""
    config = {
        "risk": {
            "account_balance": 5000.0,
            "daily_loss_limit": 250.0,
            "max_drawdown": 500.0,
            "slippage_buffer": 15.0,
            "max_positions": 3,
            "min_rr_ratio": 2.0,
        },
        "prop_firm": {
            "phase": "student",
            "student_profit_target": 400.0,
            "student_daily_loss_limit": 250.0,
            "student_max_drawdown": 500.0,
        },
    }
    for key, val in overrides.items():
        if "." in key:
            section, subkey = key.split(".", 1)
            config[section][subkey] = val
        else:
            config[key] = val
    return config


class TestRiskManagerCanTrade:
    """Test the can_trade() gate."""

    @patch("src.risk.manager.AccountInfo")
    def test_allows_when_all_checks_pass(self, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = -50.0  # $50 loss today
        mock_acct.get_equity.return_value = 4800.0
        mock_acct.get_balance.return_value = 4800.0
        mock_acct.get_open_position_count.return_value = 1
        mock_acct_cls.return_value = mock_acct

        mgr = RiskManager(_make_config())
        result = mgr.can_trade()
        assert result.allowed is True

    @patch("src.risk.manager.AccountInfo")
    def test_blocks_when_daily_loss_exceeded(self, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = -260.0  # Over $250 limit
        mock_acct.get_equity.return_value = 4740.0
        mock_acct.get_balance.return_value = 4740.0
        mock_acct.get_open_position_count.return_value = 0
        mock_acct_cls.return_value = mock_acct

        mgr = RiskManager(_make_config())
        result = mgr.can_trade()
        assert result.allowed is False
        assert "Daily loss limit" in result.reason

    @patch("src.risk.manager.AccountInfo")
    def test_blocks_when_max_drawdown_reached(self, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = -100.0
        mock_acct.get_equity.return_value = 4490.0  # Below $4500 min
        mock_acct.get_balance.return_value = 4490.0
        mock_acct.get_open_position_count.return_value = 0
        mock_acct_cls.return_value = mock_acct

        mgr = RiskManager(_make_config())
        result = mgr.can_trade()
        assert result.allowed is False
        assert "drawdown" in result.reason.lower()

    @patch("src.risk.manager.AccountInfo")
    def test_blocks_when_max_positions_reached(self, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = 50.0
        mock_acct.get_equity.return_value = 5050.0
        mock_acct.get_balance.return_value = 5050.0
        mock_acct.get_open_position_count.return_value = 3  # Max is 3
        mock_acct_cls.return_value = mock_acct

        mgr = RiskManager(_make_config())
        result = mgr.can_trade()
        assert result.allowed is False
        assert "Max positions" in result.reason

    @patch("src.risk.manager.AccountInfo")
    def test_blocks_when_locked(self, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct_cls.return_value = mock_acct

        mgr = RiskManager(_make_config())
        mgr.lock_trading("Manual lock for testing")

        result = mgr.can_trade()
        assert result.allowed is False
        assert "locked" in result.reason.lower()

    @patch("src.risk.manager.AccountInfo")
    def test_unlock_allows_trading_again(self, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = 0.0
        mock_acct.get_equity.return_value = 5000.0
        mock_acct.get_balance.return_value = 5000.0
        mock_acct.get_open_position_count.return_value = 0
        mock_acct_cls.return_value = mock_acct

        mgr = RiskManager(_make_config())
        mgr.lock_trading("Test lock")
        assert mgr.can_trade().allowed is False

        mgr.unlock_trading()
        assert mgr.can_trade().allowed is True


class TestRiskManagerValidateSignal:
    """Test signal validation."""

    @patch("src.risk.manager.AccountInfo")
    @patch("src.risk.manager.calculate_risk_amount")
    def test_rejects_low_rr_ratio(self, mock_calc_risk, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = 0.0
        mock_acct.get_equity.return_value = 5000.0
        mock_acct.get_balance.return_value = 5000.0
        mock_acct.get_open_position_count.return_value = 0
        mock_acct_cls.return_value = mock_acct
        mock_calc_risk.return_value = 50.0

        mgr = RiskManager(_make_config())

        # Entry=30, SL=29 (risk=1), TP=31 (reward=1) -> R:R = 1:1
        result = mgr.validate_signal("XAGUSD", "BUY", 30.0, 29.0, 31.0, 0.02)
        assert result.allowed is False
        assert "R:R ratio" in result.reason

    @patch("src.risk.manager.AccountInfo")
    @patch("src.risk.manager.calculate_risk_amount")
    def test_accepts_good_rr_ratio(self, mock_calc_risk, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = 0.0
        mock_acct.get_equity.return_value = 5000.0
        mock_acct.get_balance.return_value = 5000.0
        mock_acct.get_open_position_count.return_value = 0
        mock_acct_cls.return_value = mock_acct
        mock_calc_risk.return_value = 50.0

        mgr = RiskManager(_make_config())

        # Entry=30, SL=29.5 (risk=0.5), TP=31.5 (reward=1.5) -> R:R = 1:3
        result = mgr.validate_signal("XAGUSD", "BUY", 30.0, 29.5, 31.5, 0.02)
        assert result.allowed is True

    @patch("src.risk.manager.AccountInfo")
    @patch("src.risk.manager.calculate_risk_amount")
    def test_rejects_when_risk_exceeds_budget(self, mock_calc_risk, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = -240.0  # Only $10 left
        mock_acct.get_equity.return_value = 4760.0
        mock_acct.get_balance.return_value = 4760.0
        mock_acct.get_open_position_count.return_value = 0
        mock_acct_cls.return_value = mock_acct
        mock_calc_risk.return_value = 50.0  # $50 trade risk + $15 slippage = $65 > $10

        mgr = RiskManager(_make_config())

        result = mgr.validate_signal("XAGUSD", "BUY", 30.0, 29.5, 31.5, 0.02)
        assert result.allowed is False
        assert "budget" in result.reason.lower()


class TestRiskManagerState:
    """Test risk state reporting."""

    @patch("src.risk.manager.AccountInfo")
    def test_get_risk_state(self, mock_acct_cls):
        mock_acct = MagicMock()
        mock_acct.get_daily_pnl.return_value = -100.0
        mock_acct.get_equity.return_value = 4900.0
        mock_acct.get_balance.return_value = 4900.0
        mock_acct.get_open_position_count.return_value = 2
        mock_acct_cls.return_value = mock_acct

        mgr = RiskManager(_make_config())
        state = mgr.get_risk_state()

        assert state["locked"] is False
        assert state["daily_pnl"] == -100.0
        assert state["daily_remaining"] == 150.0  # 250 - 100
        assert state["drawdown"] == 100.0  # 5000 - 4900
        assert state["drawdown_remaining"] == 400.0  # 500 - 100
        assert state["open_positions"] == 2
