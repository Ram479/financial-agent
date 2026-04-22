"""History command — recent trade history with P&L."""

import click

from src.mt5.connection import MT5Connection
from src.mt5.account import AccountInfo
from src.config.settings import load_config
from src.utils.formatting import (
    console, print_header, print_error,
    make_table, color_pnl, format_price, format_lot,
)


@click.command("history")
@click.option("--days", default=7, help="Number of days to look back")
def history_cmd(days):
    """Show recent trade history with P&L."""
    config = load_config()

    with MT5Connection(config) as conn:
        if not conn.is_connected:
            print_error("Failed to connect to MT5")
            return

        print_header(f"Trade History (Last {days} Days)")

        acct = AccountInfo()
        trades = acct.get_trade_history(days=days)

        if not trades:
            console.print("  [dim]No closed trades in this period[/dim]")
            return

        rows = []
        total_pnl = 0.0
        wins = 0
        losses = 0

        for trade in trades:
            net = trade["net_pnl"]
            total_pnl += net
            if net >= 0:
                wins += 1
            else:
                losses += 1

            time_str = trade["time"].strftime("%m/%d %H:%M")

            rows.append([
                str(trade["ticket"]),
                time_str,
                trade["symbol"],
                trade["type"],
                format_lot(trade["volume"]),
                format_price(trade["price"]),
                color_pnl(trade["profit"]),
                f"${trade['commission']:.2f}",
                color_pnl(net),
            ])

        table = make_table(
            f"Closed Trades ({len(trades)})",
            [
                ("Ticket", "left"),
                ("Time", "left"),
                ("Symbol", "left"),
                ("Type", "center"),
                ("Lots", "right"),
                ("Price", "right"),
                ("Profit", "right"),
                ("Comm", "right"),
                ("Net P&L", "right"),
            ],
            rows,
        )
        console.print(table)

        # Summary
        total = wins + losses
        win_rate = (wins / total * 100) if total > 0 else 0

        console.print(f"\n  Total Net P&L:  {color_pnl(total_pnl)}")
        console.print(f"  Win Rate:       {wins}/{total} ({win_rate:.0f}%)")
        console.print(f"  Wins:           {wins}")
        console.print(f"  Losses:         {losses}")
