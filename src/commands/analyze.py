"""Analyze command — full multi-timeframe analysis for a symbol."""

import click

from src.mt5.connection import MT5Connection
from src.mt5.symbols import resolve_symbol
from src.analysis.multi_timeframe import analyze_multi_timeframe
from src.config.settings import load_config
from src.utils.formatting import (
    console, print_header, print_error, print_info,
    color_bias, color_confidence, make_table, format_price,
)


@click.command("analyze")
@click.argument("symbol")
def analyze_cmd(symbol):
    """Full multi-timeframe analysis with indicators and S/R levels."""
    config = load_config()
    symbol = resolve_symbol(symbol)

    with MT5Connection(config) as conn:
        if not conn.is_connected:
            print_error("Failed to connect to MT5")
            return

        print_header(f"Analysis: {symbol}")
        print_info("Running multi-timeframe analysis...")

        analysis = analyze_multi_timeframe(symbol)

        # Overall summary
        console.print(f"\n  [bold]Overall Bias:[/bold]  {color_bias(analysis['overall_bias'])}")
        console.print(f"  [bold]Confidence:[/bold]    {color_confidence(analysis['confidence'])}")
        console.print(f"  [bold]Weighted Score:[/bold]{analysis['weighted_score']:+.3f}")

        # Per-timeframe breakdown
        tf_rows = []
        for tf_key in ["D1", "H4", "H1", "M15", "M5", "M1"]:
            tf_data = analysis.get("timeframes", {}).get(tf_key)
            if tf_data is None:
                continue

            indicators = tf_data.get("indicators", {})
            bias = tf_data["bias"]

            if bias > 0.2:
                bias_str = "[green]Bullish[/green]"
            elif bias < -0.2:
                bias_str = "[red]Bearish[/red]"
            else:
                bias_str = "[yellow]Neutral[/yellow]"

            close = format_price(indicators.get("close", 0))
            rsi = f"{indicators.get('rsi', 0):.1f}" if "rsi" in indicators else "-"
            macd = f"{indicators.get('macd_hist', 0):.5f}" if "macd_hist" in indicators else "-"
            ema_f = format_price(indicators.get("ema_fast", 0)) if "ema_fast" in indicators else "-"
            ema_s = format_price(indicators.get("ema_slow", 0)) if "ema_slow" in indicators else "-"

            tf_rows.append([tf_key, bias_str, close, rsi, macd, ema_f, ema_s])

        table = make_table(
            "Timeframe Analysis",
            [
                ("TF", "center"),
                ("Bias", "center"),
                ("Close", "right"),
                ("RSI", "right"),
                ("MACD Hist", "right"),
                ("EMA 9", "right"),
                ("EMA 21", "right"),
            ],
            tf_rows,
        )
        console.print(table)

        # S/R levels
        sr = analysis.get("sr_levels", {})
        support = sr.get("support", [])
        resistance = sr.get("resistance", [])

        if support or resistance:
            sr_rows = []
            max_len = max(len(support), len(resistance))
            for i in range(max_len):
                s = format_price(support[i]) if i < len(support) else "-"
                r = format_price(resistance[i]) if i < len(resistance) else "-"
                sr_rows.append([s, r])

            sr_table = make_table(
                "Support & Resistance",
                [("Support", "right"), ("Resistance", "right")],
                sr_rows,
            )
            console.print(sr_table)

        # Market Structure
        structure = analysis.get("market_structure", {})
        if structure:
            trend = structure.get("trend", "NEUTRAL")
            bos = structure.get("bos", False)
            choch = structure.get("choch", False)
            console.print(f"\n  [bold]Market Structure:[/bold]")
            console.print(f"  Trend:    {color_bias(trend)}")
            console.print(f"  Swing H:  {structure.get('last_high_label', '-')} ({format_price(structure.get('last_swing_high', 0))})")
            console.print(f"  Swing L:  {structure.get('last_low_label', '-')} ({format_price(structure.get('last_swing_low', 0))})")
            if bos:
                console.print("  [green]Break of Structure (BoS) confirmed[/green]")
            if choch:
                console.print("  [yellow]Change of Character (ChoCH) detected[/yellow]")

        # Fibonacci Levels
        fib = analysis.get("fibonacci", {})
        if fib and fib.get("retracements"):
            console.print(f"\n  [bold]Fibonacci Analysis:[/bold]")
            if fib.get("in_golden_pocket"):
                console.print("  [bold green]PRICE IN GOLDEN POCKET (61.8%-78.6%)[/bold green]")
            gp = fib.get("golden_pocket_range", (0, 0))
            console.print(f"  Golden Pocket: {format_price(gp[0])} - {format_price(gp[1])}")
            for name, price in fib["retracements"].items():
                if name.startswith("fib_"):
                    level = name.replace("fib_", "")
                    console.print(f"  Fib {level}:  {format_price(price)}")

        # Smart Money & Divergence
        smc = analysis.get("smart_money_score", 0)
        div = analysis.get("divergence_score", 0)
        patterns = analysis.get("candlestick_patterns", {})

        console.print(f"\n  [bold]Advanced Signals:[/bold]")
        console.print(f"  Smart Money Score: {color_confidence(smc)}")
        console.print(f"  Divergence Score:  {color_confidence(div)}")
        if patterns.get("patterns"):
            console.print(f"  Candle Patterns:   {', '.join(patterns['patterns'])}")
        else:
            console.print(f"  Candle Patterns:   [dim]None detected[/dim]")
