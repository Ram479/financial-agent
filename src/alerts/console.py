"""Colored console alerts for trade signals."""

from src.strategy.signals import TradeSignal
from src.utils.constants import SIGNAL_NONE
from src.utils.formatting import (
    console, print_signal_alert, print_warning, print_info,
    color_pnl, color_bias, print_header,
)
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def alert_signal(signal: TradeSignal):
    """Display a trade signal alert in the console."""
    if signal.direction == SIGNAL_NONE:
        print_info(f"[{signal.symbol}] No signal — {signal.reason}")
        return

    print_signal_alert(
        symbol=signal.symbol,
        signal=signal.direction,
        entry=signal.entry,
        sl=signal.stop_loss,
        tp=signal.take_profit,
        confidence=signal.confidence,
        rr_ratio=signal.rr_ratio,
        lot=signal.lot_size,
    )

    # Show filter status
    if not signal.filters_passed:
        print_warning("FILTERS NOT PASSED — trade not recommended:")
        for msg in signal.filter_messages:
            print_info(f"  {msg}")
    else:
        for msg in signal.filter_messages:
            print_info(f"  {msg}")

    console.print(f"\n[dim]Reason: {signal.reason}[/dim]\n")


def alert_risk_state(risk_state: dict):
    """Display current risk state."""
    print_header("Risk Status")

    locked = risk_state["locked"]
    if locked:
        print_warning(f"TRADING LOCKED: {risk_state['lock_reason']}")

    console.print(f"  Balance:          ${risk_state['balance']:.2f}")
    console.print(f"  Equity:           ${risk_state['equity']:.2f}")
    console.print(f"  Daily P&L:        {color_pnl(risk_state['daily_pnl'])}")
    console.print(f"  Daily Remaining:  ${risk_state['daily_remaining']:.2f}")
    console.print(f"  Drawdown:         ${risk_state['drawdown']:.2f} / ${risk_state['max_drawdown']:.2f}")
    console.print(f"  Open Positions:   {risk_state['open_positions']}/{risk_state['max_positions']}")

    # Prop firm progress
    pf = risk_state.get("prop_firm", {})
    if pf:
        console.print(f"\n  [bold]Prop Firm Phase:[/bold] {pf.get('phase', 'Unknown')}")
        console.print(f"  Profit:           {color_pnl(pf.get('profit', 0))}")
        if pf.get("profit_target", 0) > 0:
            console.print(f"  Target:           ${pf['profit_target']:.2f} ({pf.get('progress_pct', 0):.0f}%)")
        if pf.get("blown"):
            print_warning("ACCOUNT BLOWN — max drawdown exceeded!")
        elif pf.get("passed"):
            console.print("  [bold green]PHASE PASSED![/bold green]")

    # Anti-revenge trading state
    ar = risk_state.get("anti_revenge", {})
    if ar:
        consec = ar.get("consecutive_losses", 0)
        trades = ar.get("trades_today", 0)
        max_trades = ar.get("max_trades_per_day", 8)
        cooldown = ar.get("cooldown_remaining_min", 0)
        lot_factor = ar.get("lot_reduction_factor", 1.0)

        console.print(f"\n  [bold]Anti-Revenge Guard:[/bold]")
        console.print(f"  Trades Today:     {trades}/{max_trades}")

        if consec > 0:
            console.print(f"  [yellow]Consecutive Losses: {consec}[/yellow]")
            console.print(f"  [yellow]Lot Reduction:      {lot_factor:.0%} of base[/yellow]")
        else:
            console.print(f"  Consecutive Losses: {consec}")

        if cooldown > 0:
            print_warning(f"COOLDOWN: {cooldown} minutes remaining")
