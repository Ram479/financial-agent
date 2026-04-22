"""Positions command — view and close open positions."""

import click

from src.mt5.connection import MT5Connection
from src.mt5.account import AccountInfo
from src.mt5.orders import close_position, close_all_positions
from src.config.settings import load_config
from src.utils.formatting import (
    console, print_header, print_error, print_success, print_warning,
    make_table, color_pnl, format_price, format_lot,
)


@click.command("positions")
@click.option("--close", "close_ticket", type=int, default=None, help="Close position by ticket")
@click.option("--close-all", "do_close_all", is_flag=True, help="Emergency close all positions")
def positions_cmd(close_ticket, do_close_all):
    """View open positions or close them."""
    config = load_config()

    with MT5Connection(config) as conn:
        if not conn.is_connected:
            print_error("Failed to connect to MT5")
            return

        if do_close_all:
            _close_all()
            return

        if close_ticket:
            _close_single(close_ticket)
            return

        _show_positions()


def _show_positions():
    """Display all open positions."""
    print_header("Open Positions")

    acct = AccountInfo()
    positions = acct.get_open_positions()

    if not positions:
        console.print("  [dim]No open positions[/dim]")
        return

    rows = []
    total_pnl = 0.0

    for pos in positions:
        pnl = pos["profit"]
        total_pnl += pnl

        rows.append([
            str(pos["ticket"]),
            pos["symbol"],
            pos["type"],
            format_lot(pos["volume"]),
            format_price(pos["price_open"]),
            format_price(pos["price_current"]),
            format_price(pos["sl"]) if pos["sl"] else "-",
            format_price(pos["tp"]) if pos["tp"] else "-",
            color_pnl(pnl),
        ])

    table = make_table(
        f"Positions ({len(positions)})",
        [
            ("Ticket", "left"),
            ("Symbol", "left"),
            ("Type", "center"),
            ("Lots", "right"),
            ("Open", "right"),
            ("Current", "right"),
            ("SL", "right"),
            ("TP", "right"),
            ("P&L", "right"),
        ],
        rows,
    )
    console.print(table)
    console.print(f"\n  Total Floating P&L: {color_pnl(total_pnl)}")


def _close_single(ticket: int):
    """Close a single position."""
    print_warning(f"Closing position {ticket}...")
    result = close_position(ticket)
    if result.success:
        print_success(f"Position {ticket} closed at {result.price}")
    else:
        print_error(f"Failed: {result.message}")


def _close_all():
    """Emergency close all positions."""
    print_warning("EMERGENCY: Closing ALL positions...")
    results = close_all_positions()

    if not results:
        console.print("  No positions to close")
        return

    for r in results:
        if r.success:
            print_success(f"  Closed ticket {r.order_ticket}")
        else:
            print_error(f"  Failed: {r.message}")

    closed = sum(1 for r in results if r.success)
    print_success(f"Closed {closed}/{len(results)} positions")
