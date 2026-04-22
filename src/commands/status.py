"""Status command — account info, risk state, prop firm progress."""

import click

from src.mt5.connection import MT5Connection
from src.mt5.account import AccountInfo
from src.risk.manager import RiskManager
from src.alerts.console import alert_risk_state
from src.config.settings import load_config
from src.utils.formatting import console, print_header, print_error, color_pnl


@click.command("status")
def status_cmd():
    """Show account balance, P&L, risk state, and prop firm progress."""
    config = load_config()

    with MT5Connection(config) as conn:
        if not conn.is_connected:
            print_error("Failed to connect to MT5")
            return

        print_header("Account Status")

        # Account info
        acct = AccountInfo()
        info = acct.get_info()
        if info:
            console.print(f"  Login:      {info['login']}")
            console.print(f"  Server:     {info['server']}")
            console.print(f"  Balance:    ${info['balance']:.2f}")
            console.print(f"  Equity:     ${info['equity']:.2f}")
            console.print(f"  Floating:   {color_pnl(info['profit'])}")
            console.print(f"  Margin:     ${info['margin']:.2f}")
            console.print(f"  Free Margin:${info['free_margin']:.2f}")
            console.print(f"  Leverage:   1:{info['leverage']}")

        # Risk state
        risk_mgr = RiskManager(config)
        state = risk_mgr.get_risk_state()
        console.print("")
        alert_risk_state(state)
