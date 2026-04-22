"""CLI entrypoint for the financial trading agent."""

import click

from src.commands.config_cmd import config_cmd
from src.commands.status import status_cmd
from src.commands.analyze import analyze_cmd
from src.commands.trade import trade_cmd
from src.commands.watch import watch_cmd
from src.commands.positions import positions_cmd
from src.commands.history import history_cmd


@click.group()
@click.version_option(version="1.0.0", prog_name="financial-agent")
def cli():
    """Financial Trading Agent — Multi-timeframe analysis & trading on MT5.

    Supports Gold (XAUUSD), Silver (XAGUSD), Bitcoin (BTCUSD), Ethereum (ETHUSD)
    with 100x leverage through Funding Pips prop firm.

    Modes:
      Alert (default) — Prints trade signals for manual execution
      Auto (opt-in)   — Places orders on MT5 with confirmation
    """
    pass


cli.add_command(config_cmd)
cli.add_command(status_cmd)
cli.add_command(analyze_cmd)
cli.add_command(trade_cmd)
cli.add_command(watch_cmd)
cli.add_command(positions_cmd)
cli.add_command(history_cmd)


if __name__ == "__main__":
    cli()
