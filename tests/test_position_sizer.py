"""Tests for position sizing with slippage buffer."""

import pytest
from unittest.mock import patch

from src.risk.position_sizer import calculate_lot_size, calculate_risk_amount


def _mock_symbol_info():
    return {
        "name": "XAGUSD",
        "point": 0.001,
        "digits": 3,
        "trade_contract_size": 5000.0,
        "volume_min": 0.01,
        "volume_max": 100.0,
        "volume_step": 0.01,
        "trade_tick_size": 0.001,
        "trade_tick_value": 5.0,  # $5 per tick per lot
        "bid": 30.0,
        "ask": 30.01,
        "spread": 10,
        "filling_mode": 1,
    }


class TestCalculateLotSize:
    @patch("src.risk.position_sizer.get_symbol_info")
    def test_basic_calculation(self, mock_info):
        mock_info.return_value = _mock_symbol_info()

        # Entry=30, SL=29.5, risk=$100, slippage=$15
        # Price risk = 0.5
        # Risk per lot = (0.5 / 0.001) * 5.0 = 2500
        # Effective risk = 100 - 15 = 85
        # Lot = 85 / 2500 = 0.034 -> rounded to 0.03
        lot = calculate_lot_size("XAGUSD", 30.0, 29.5, 100.0, slippage_buffer=15.0)
        assert lot == 0.03

    @patch("src.risk.position_sizer.get_symbol_info")
    def test_respects_min_volume(self, mock_info):
        mock_info.return_value = _mock_symbol_info()

        # Very small risk should still respect minimum lot
        lot = calculate_lot_size("XAGUSD", 30.0, 29.5, 20.0, slippage_buffer=15.0)
        assert lot >= 0.01  # volume_min

    @patch("src.risk.position_sizer.get_symbol_info")
    def test_zero_risk_returns_zero(self, mock_info):
        mock_info.return_value = _mock_symbol_info()

        # SL equals entry
        lot = calculate_lot_size("XAGUSD", 30.0, 30.0, 100.0)
        assert lot == 0.0

    @patch("src.risk.position_sizer.get_symbol_info")
    def test_slippage_larger_than_risk_returns_zero(self, mock_info):
        mock_info.return_value = _mock_symbol_info()

        # Risk $10 with $15 buffer -> effective risk = 0
        lot = calculate_lot_size("XAGUSD", 30.0, 29.5, 10.0, slippage_buffer=15.0)
        assert lot == 0.0

    @patch("src.risk.position_sizer.get_symbol_info")
    def test_symbol_not_found(self, mock_info):
        mock_info.return_value = None
        lot = calculate_lot_size("INVALID", 30.0, 29.5, 100.0)
        assert lot == 0.0


class TestCalculateRiskAmount:
    @patch("src.risk.position_sizer.get_symbol_info")
    def test_risk_calculation(self, mock_info):
        mock_info.return_value = _mock_symbol_info()

        # Entry=30, SL=29.5, lot=0.02
        # Risk = (0.5 / 0.001) * 5.0 * 0.02 = 50.0
        risk = calculate_risk_amount("XAGUSD", 30.0, 29.5, 0.02)
        assert risk == 50.0

    @patch("src.risk.position_sizer.get_symbol_info")
    def test_sell_risk_calculation(self, mock_info):
        mock_info.return_value = _mock_symbol_info()

        # SELL: Entry=30, SL=30.5, lot=0.02
        # Risk = (0.5 / 0.001) * 5.0 * 0.02 = 50.0
        risk = calculate_risk_amount("XAGUSD", 30.0, 30.5, 0.02)
        assert risk == 50.0

    @patch("src.risk.position_sizer.get_symbol_info")
    def test_zero_lot_returns_zero(self, mock_info):
        mock_info.return_value = _mock_symbol_info()
        risk = calculate_risk_amount("XAGUSD", 30.0, 29.5, 0.0)
        assert risk == 0.0
