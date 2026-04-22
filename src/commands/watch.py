"""Watch command — continuous monitoring loop with alerts or auto-trades."""

import atexit
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import click
import pytz
import MetaTrader5 as mt5

from src.mt5.connection import MT5Connection
from src.risk.manager import RiskManager
from src.risk.trailing_stop import (
    TrailedPosition, calculate_initial_risk, update_trailing_stop,
    check_profit_protection, check_near_tp_close,
)
from src.strategy.signals import generate_signal
from src.mt5.orders import TradeRequest, place_order, close_position
from src.mt5.symbols import get_symbol_info
from src.alerts.console import alert_signal, alert_risk_state
from src.config.settings import load_config, CONFIG_DIR
from src.utils.constants import (
    SUPPORTED_SYMBOLS, MODE_AUTO, SIGNAL_NONE, WATCH_INTERVAL_SECONDS,
    MAX_RISK_PER_TRADE,
)
from src.utils.formatting import (
    console, print_header, print_error, print_success,
    print_warning, print_info,
)
from src.utils.logger import setup_logger

logger = setup_logger(__name__)

# Emergency close threshold — close position if loss exceeds 80% of max risk
EMERGENCY_LOSS_PCT = 0.80

# Lock file to prevent multiple watch loops
WATCH_LOCK_FILE = CONFIG_DIR / "watch.lock"


def _acquire_lock() -> bool:
    """Acquire the watch lock file. Returns False if another instance is running."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    if WATCH_LOCK_FILE.exists():
        try:
            old_pid = int(WATCH_LOCK_FILE.read_text().strip())
            # Check if that process is still alive
            try:
                os.kill(old_pid, 0)  # Signal 0 = just check existence
                # Process is alive — another watch loop is running
                return False
            except OSError:
                # Process is dead — stale lock file, safe to overwrite
                logger.info("Removing stale lock file (PID %d is dead)", old_pid)
        except (ValueError, OSError):
            # Corrupt lock file — remove it
            logger.warning("Removing corrupt lock file")

    # Write our PID
    WATCH_LOCK_FILE.write_text(str(os.getpid()))
    atexit.register(_release_lock)
    return True


def _release_lock():
    """Release the watch lock file."""
    try:
        if WATCH_LOCK_FILE.exists():
            stored_pid = int(WATCH_LOCK_FILE.read_text().strip())
            if stored_pid == os.getpid():
                WATCH_LOCK_FILE.unlink()
                logger.info("Watch lock released")
    except (ValueError, OSError):
        pass


@click.command("watch")
@click.option("--symbols", "-s", multiple=True, default=None,
              help="Symbols to watch (default: all configured)")
@click.option("--interval", "-i", type=int, default=None,
              help="Scan interval in seconds")
@click.option("--auto", "auto_mode", is_flag=True,
              help="Auto-trade on strong signals (requires auto mode in config)")
def watch_cmd(symbols, interval, auto_mode):
    """Continuous market monitoring — alerts or auto-trades."""
    # === SAFETY: Prevent multiple watch loops ===
    if not _acquire_lock():
        try:
            old_pid = int(WATCH_LOCK_FILE.read_text().strip())
        except (ValueError, OSError):
            old_pid = "?"
        print_error(
            f"Another watch loop is already running (PID {old_pid}).\n"
            f"  Kill it first, or delete {WATCH_LOCK_FILE}"
        )
        sys.exit(1)

    config = load_config()
    watch_symbols = list(symbols) if symbols else config["trading"]["symbols"]
    scan_interval = interval or config.get("watch", {}).get("interval_seconds", WATCH_INTERVAL_SECONDS)

    with MT5Connection(config) as conn:
        if not conn.is_connected:
            print_error("Failed to connect to MT5")
            return

        risk_mgr = RiskManager(config)
        is_auto = auto_mode and config["trading"]["mode"] == MODE_AUTO

        mode_str = "[bold red]AUTO-TRADE[/bold red]" if is_auto else "[bold green]ALERT ONLY[/bold green]"
        print_header("Market Watch")
        console.print(f"  Mode:     {mode_str}")
        console.print(f"  Symbols:  {', '.join(watch_symbols)}")
        console.print(f"  Interval: {scan_interval}s")
        console.print(f"  PID:      {os.getpid()}")
        console.print(f"\n  Press Ctrl+C to stop\n")

        try:
            _watch_loop(watch_symbols, scan_interval, risk_mgr, config, is_auto)
        except KeyboardInterrupt:
            console.print("\n[yellow]Watch stopped by user[/yellow]")
        finally:
            _release_lock()


def _watch_loop(symbols: list[str], interval: int, risk_mgr: RiskManager,
                config: dict, auto_trade: bool):
    """Main watch loop — scan, monitor positions, and trade."""
    scan_count = 0
    lot = config["trading"]["default_lot_size"]
    tracked_positions: dict[int, TrailedPosition] = {}  # ticket -> TrailedPosition

    while True:
        scan_count += 1
        now = datetime.now(pytz.utc).strftime("%H:%M:%S UTC")
        console.print(f"\n[dim]--- Scan #{scan_count} at {now} ---[/dim]")

        # === STEP 1: MONITOR OPEN POSITIONS (always, even if trading blocked) ===
        open_positions = mt5.positions_get() or []

        # Adopt any untracked positions (manual, previous-run, etc.)
        for pos in open_positions:
            if pos.ticket not in tracked_positions:
                tracked_positions[pos.ticket] = _adopt_position(pos)
                console.print(
                    f"  [yellow]Adopted position {pos.ticket} ({pos.symbol}) "
                    f"— P&L: ${pos.profit:.2f}[/yellow]"
                )

        position_closed_this_scan = _monitor_positions(open_positions, tracked_positions)

        # Clean up tracked positions that are no longer open
        open_tickets = {p.ticket for p in open_positions}
        closed_tickets = [t for t in tracked_positions if t not in open_tickets]
        for t in closed_tickets:
            del tracked_positions[t]

        # === STEP 2: CHECK IF WE CAN TRADE ===
        can_trade = risk_mgr.can_trade()
        if not can_trade.allowed:
            print_warning(f"Trading blocked: {can_trade.reason}")
            alert_risk_state(risk_mgr.get_risk_state())
            console.print(f"[dim]Waiting {interval}s...[/dim]")
            time.sleep(interval)
            continue

        # === STEP 3: LOOK FOR NEW SIGNALS ===
        # Skip if we just closed a position — prevent immediate re-entry
        if position_closed_this_scan:
            console.print("  [yellow]Position closed this scan — skipping signal generation[/yellow]")
            console.print(f"[dim]Next scan in {interval}s...[/dim]")
            time.sleep(interval)
            continue

        open_symbols = {p.symbol for p in open_positions}

        for symbol in symbols:
            try:
                # Only 1 position per symbol — never stack
                if symbol in open_symbols:
                    pos = [p for p in open_positions if p.symbol == symbol][0]
                    console.print(
                        f"  [dim]{symbol}: In position "
                        f"({'BUY' if pos.type == 0 else 'SELL'} "
                        f"P&L: ${pos.profit:.2f}) — monitoring[/dim]"
                    )
                    continue

                signal = generate_signal(symbol, lot_size=lot)

                if signal.direction == SIGNAL_NONE:
                    console.print(f"  [dim]{symbol}: No signal — {signal.reason}[/dim]")
                    continue

                # Display alert
                alert_signal(signal)

                # Auto-trade if enabled and conditions met
                if auto_trade and signal.filters_passed:
                    result = _try_auto_trade(signal, risk_mgr)
                    if result and result.success:
                        # Track the new position for trailing stop management
                        tracked_positions[result.order_ticket] = TrailedPosition(
                            ticket=result.order_ticket,
                            symbol=signal.symbol,
                            direction=signal.direction,
                            entry_price=result.price,
                            original_sl=signal.stop_loss,
                            original_tp=signal.take_profit,
                            original_volume=signal.lot_size,
                            initial_risk=calculate_initial_risk(result.price, signal.stop_loss),
                            current_sl=signal.stop_loss,
                        )

            except Exception as e:
                logger.error("Error analyzing %s: %s", symbol, e)
                print_error(f"Error analyzing {symbol}: {e}")

        # Show brief risk summary
        state = risk_mgr.get_risk_state()
        console.print(
            f"\n  [dim]Positions: {state['open_positions']}/{state['max_positions']} | "
            f"Daily P&L: ${state['daily_pnl']:.2f} | "
            f"Remaining: ${state['daily_remaining']:.2f}[/dim]"
        )

        console.print(f"[dim]Next scan in {interval}s...[/dim]")
        time.sleep(interval)


def _monitor_positions(positions, tracked: dict) -> bool:
    """Monitor open positions — emergency close, profit protect, near-TP close.

    Returns True if any position was closed (used to suppress re-entry).
    """
    emergency_limit = MAX_RISK_PER_TRADE * EMERGENCY_LOSS_PCT  # $80
    any_closed = False

    for pos in positions:
        pnl = pos.profit

        # EMERGENCY CLOSE: if any single position loses more than $80
        if pnl < -emergency_limit:
            console.print(
                f"  [bold red]EMERGENCY CLOSE {pos.symbol}: "
                f"Loss ${abs(pnl):.2f} exceeds ${emergency_limit:.0f} limit![/bold red]"
            )
            result = close_position(pos.ticket)
            if result.success:
                print_warning(f"Emergency closed {pos.symbol} ticket {pos.ticket} at ${pnl:.2f}")
                any_closed = True
            else:
                print_error(f"Failed to emergency close {pos.ticket}: {result.message}")
            continue

        # Trailing stop + profit protection for tracked positions
        if pos.ticket in tracked:
            tp = tracked[pos.ticket]
            current_price = pos.price_current

            # Profit protection check (before trailing — may close immediately)
            if check_profit_protection(tp, pnl):
                console.print(
                    f"  [bold yellow]PROFIT PROTECT {pos.symbol}: "
                    f"Closing — peak ${tp.peak_pnl:.2f}, current ${pnl:.2f}[/bold yellow]"
                )
                result = close_position(pos.ticket)
                if result.success:
                    print_success(
                        f"Profit-protected {pos.symbol} ticket {pos.ticket} "
                        f"at ${pnl:.2f} (peak was ${tp.peak_pnl:.2f})"
                    )
                    any_closed = True
                else:
                    print_error(f"Failed to profit-protect close {pos.ticket}: {result.message}")
                continue

            # Near-TP close check (after profit protect, before trailing)
            if check_near_tp_close(tp, current_price):
                console.print(
                    f"  [bold yellow]NEAR-TP CLOSE {pos.symbol}: "
                    f"Closing — best {tp.near_tp_best_price:.5f}, "
                    f"current {current_price:.5f}, P&L ${pnl:.2f}[/bold yellow]"
                )
                result = close_position(pos.ticket)
                if result.success:
                    print_success(
                        f"Near-TP closed {pos.symbol} ticket {pos.ticket} "
                        f"at ${pnl:.2f} (best price was {tp.near_tp_best_price:.5f})"
                    )
                    any_closed = True
                else:
                    print_error(f"Failed to near-TP close {pos.ticket}: {result.message}")
                continue

            # Show peak + near-TP tracking info
            near_tp_str = "Near-TP" if tp.near_tp_reached else ""
            console.print(
                f"  [dim]{pos.symbol}: P&L ${pnl:.2f} | Peak ${tp.peak_pnl:.2f}"
                f"{' | ' + near_tp_str if near_tp_str else ''}[/dim]"
            )

            # ATR trailing stop management
            sym_info = get_symbol_info(pos.symbol)
            if sym_info:
                atr_estimate = tp.initial_risk  # Use initial risk as ATR proxy
                updated = update_trailing_stop(tp, current_price, atr_estimate)
                if updated:
                    console.print(
                        f"  [cyan]{pos.symbol}: Trailing stop updated to "
                        f"${tp.current_sl:.2f}[/cyan]"
                    )

    return any_closed


def _adopt_position(pos) -> TrailedPosition:
    """Create a TrailedPosition from an existing MT5 position (manual or previous-run).

    Uses the position's current SL for initial_risk. If no SL is set, uses
    a fallback so trailing logic doesn't divide by zero.
    """
    direction = "BUY" if pos.type == 0 else "SELL"
    entry = pos.price_open
    sl = pos.sl if pos.sl > 0 else 0.0
    tp = pos.tp if pos.tp > 0 else 0.0

    # Initial risk = distance from entry to SL; fallback to 1% of entry if no SL
    initial_risk = abs(entry - sl) if sl > 0 else entry * 0.01

    return TrailedPosition(
        ticket=pos.ticket,
        symbol=pos.symbol,
        direction=direction,
        entry_price=entry,
        original_sl=sl,
        original_tp=tp,
        original_volume=pos.volume,
        initial_risk=initial_risk,
        current_sl=sl,
        peak_pnl=max(pos.profit, 0.0),  # Seed peak with current profit
    )


def _try_auto_trade(signal, risk_mgr: RiskManager):
    """Attempt to auto-trade a signal after risk validation.

    Returns the TradeResult if successful, None otherwise.
    """
    check = risk_mgr.validate_signal(
        signal.symbol, signal.direction, signal.entry,
        signal.stop_loss, signal.take_profit, signal.lot_size,
    )

    if not check.allowed:
        print_warning(f"Auto-trade blocked: {check.reason}")
        return None

    print_info(f"Auto-placing: {signal.direction} {signal.symbol} @ {signal.entry}")

    request = TradeRequest(
        symbol=signal.symbol,
        order_type=signal.direction,
        volume=signal.lot_size,
        price=signal.entry,
        sl=signal.stop_loss,
        tp=signal.take_profit,
        comment="FA-Watch",
    )

    result = place_order(request)
    if result.success:
        print_success(f"Auto-trade filled! Ticket: {result.order_ticket} @ {result.price}")
        return result
    else:
        print_error(f"Auto-trade failed: {result.message}")
        return None
