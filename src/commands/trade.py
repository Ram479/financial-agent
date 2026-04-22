"""Trade command — manual or auto trading."""

import click
from rich.prompt import Confirm

from src.mt5.connection import MT5Connection
from src.mt5.orders import TradeRequest, place_order
from src.mt5.symbols import resolve_symbol, get_current_price, get_symbol_info
from src.risk.manager import RiskManager
from src.strategy.signals import generate_signal
from src.alerts.console import alert_signal
from src.config.settings import load_config
from src.utils.constants import MODE_AUTO, SIGNAL_NONE
from src.utils.formatting import (
    console, print_header, print_error, print_success,
    print_warning, print_info, format_price,
)


@click.command("trade")
@click.argument("symbol", required=False)
@click.option("--buy", "direction", flag_value="BUY", help="Place a buy order")
@click.option("--sell", "direction", flag_value="SELL", help="Place a sell order")
@click.option("--lot", type=float, default=None, help="Lot size")
@click.option("--sl", type=float, default=None, help="Stop loss price")
@click.option("--tp", type=float, default=None, help="Take profit price")
@click.option("--auto", "auto_mode", is_flag=True, help="Auto-generate signal and trade")
def trade_cmd(symbol, direction, lot, sl, tp, auto_mode):
    """Place a trade manually or auto-generate from signals."""
    config = load_config()

    with MT5Connection(config) as conn:
        if not conn.is_connected:
            print_error("Failed to connect to MT5")
            return

        risk_mgr = RiskManager(config)

        if auto_mode and symbol:
            _auto_trade(symbol, config, risk_mgr)
        elif symbol and direction and sl and tp:
            _manual_trade(symbol, direction, lot, sl, tp, config, risk_mgr)
        elif symbol:
            # Just generate and display signal
            _show_signal(symbol, config)
        else:
            print_error("Usage: trade SYMBOL --buy/--sell --sl PRICE --tp PRICE [--lot SIZE]")
            print_info("  Or: trade SYMBOL --auto")
            print_info("  Or: trade SYMBOL (to see signal only)")


def _manual_trade(symbol: str, direction: str, lot: float | None,
                  sl: float, tp: float, config: dict, risk_mgr: RiskManager):
    """Place a manual trade with explicit parameters."""
    symbol = resolve_symbol(symbol)
    lot = lot or config["trading"]["default_lot_size"]

    print_header(f"Manual Trade: {direction} {symbol}")

    # Get current price for entry
    price_data = get_current_price(symbol)
    if price_data is None:
        print_error("Cannot get current price")
        return

    entry = price_data["ask"] if direction == "BUY" else price_data["bid"]

    console.print(f"  Symbol:     {symbol}")
    console.print(f"  Direction:  {direction}")
    console.print(f"  Entry:      {format_price(entry)}")
    console.print(f"  Lot Size:   {lot}")
    console.print(f"  Stop Loss:  {format_price(sl)}")
    console.print(f"  Take Profit:{format_price(tp)}")

    # Risk validation
    check = risk_mgr.validate_signal(symbol, direction, entry, sl, tp, lot)
    if not check.allowed:
        print_error(f"Risk check failed: {check.reason}")
        return

    print_success("Risk check passed")

    # Confirm before placing
    if not Confirm.ask("\n  Place this trade?", default=False):
        print_info("Trade cancelled")
        return

    # Place order
    request = TradeRequest(
        symbol=symbol,
        order_type=direction,
        volume=lot,
        price=entry,
        sl=sl,
        tp=tp,
        comment="FA-Manual",
    )

    result = place_order(request)
    if result.success:
        print_success(f"Order filled! Ticket: {result.order_ticket} @ {result.price}")
    else:
        print_error(f"Order failed: {result.message}")


def _auto_trade(symbol: str, config: dict, risk_mgr: RiskManager):
    """Generate signal and place trade automatically."""
    symbol = resolve_symbol(symbol)
    lot = config["trading"]["default_lot_size"]

    print_header(f"Auto Trade: {symbol}")

    # Check if auto mode is enabled
    if config["trading"]["mode"] != MODE_AUTO:
        print_warning("Auto trading is not enabled in config.")
        print_info("Set trading.mode to 'auto' or run: financial-agent config --set trading.mode auto")
        return

    # Generate signal
    signal = generate_signal(symbol, lot_size=lot)
    alert_signal(signal)

    if signal.direction == SIGNAL_NONE:
        return

    if not signal.filters_passed:
        print_warning("Filters not passed — skipping auto-trade")
        return

    # Risk validation
    check = risk_mgr.validate_signal(
        symbol, signal.direction, signal.entry,
        signal.stop_loss, signal.take_profit, signal.lot_size,
    )
    if not check.allowed:
        print_error(f"Risk check failed: {check.reason}")
        return

    # Confirm even in auto mode
    console.print("\n[bold yellow]AUTO MODE — Confirm trade placement:[/bold yellow]")
    if not Confirm.ask("  Execute this trade?", default=False):
        print_info("Trade cancelled")
        return

    # Place order
    request = TradeRequest(
        symbol=symbol,
        order_type=signal.direction,
        volume=signal.lot_size,
        price=signal.entry,
        sl=signal.stop_loss,
        tp=signal.take_profit,
        comment="FA-Auto",
    )

    result = place_order(request)
    if result.success:
        print_success(f"Auto-trade filled! Ticket: {result.order_ticket} @ {result.price}")
    else:
        print_error(f"Auto-trade failed: {result.message}")


def _show_signal(symbol: str, config: dict):
    """Generate and display signal without trading."""
    symbol = resolve_symbol(symbol)
    lot = config["trading"]["default_lot_size"]

    print_header(f"Signal Analysis: {symbol}")
    signal = generate_signal(symbol, lot_size=lot)
    alert_signal(signal)
