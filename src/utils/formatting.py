"""Table formatting, colors, and display utilities using Rich."""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich import box

console = Console()


def color_pnl(value: float) -> str:
    """Return colored P&L string."""
    if value > 0:
        return f"[bold green]+${value:.2f}[/bold green]"
    elif value < 0:
        return f"[bold red]-${abs(value):.2f}[/bold red]"
    return f"[dim]$0.00[/dim]"


def color_bias(bias: str) -> str:
    """Return colored bias string."""
    colors = {
        "BULLISH": "[bold green]BULLISH[/bold green]",
        "BEARISH": "[bold red]BEARISH[/bold red]",
        "NEUTRAL": "[yellow]NEUTRAL[/yellow]",
    }
    return colors.get(bias, bias)


def color_signal(signal: str) -> str:
    """Return colored signal string."""
    colors = {
        "BUY": "[bold green]BUY[/bold green]",
        "SELL": "[bold red]SELL[/bold red]",
        "NONE": "[dim]NONE[/dim]",
    }
    return colors.get(signal, signal)


def color_confidence(score: float) -> str:
    """Return colored confidence score."""
    pct = score * 100
    if pct >= 75:
        return f"[bold green]{pct:.0f}%[/bold green]"
    elif pct >= 60:
        return f"[yellow]{pct:.0f}%[/yellow]"
    return f"[red]{pct:.0f}%[/red]"


def print_header(title: str):
    """Print a styled header."""
    console.print(Panel(f"[bold cyan]{title}[/bold cyan]", box=box.DOUBLE))


def print_success(msg: str):
    """Print a success message."""
    console.print(f"[bold green]>>> {msg}[/bold green]")


def print_warning(msg: str):
    """Print a warning message."""
    console.print(f"[bold yellow]!!! {msg}[/bold yellow]")


def print_error(msg: str):
    """Print an error message."""
    console.print(f"[bold red]*** {msg}[/bold red]")


def print_info(msg: str):
    """Print an info message."""
    console.print(f"[cyan]--- {msg}[/cyan]")


def make_table(title: str, columns: list[tuple[str, str]], rows: list[list[str]]) -> Table:
    """Create a Rich table.

    Args:
        title: Table title
        columns: List of (name, justify) tuples
        rows: List of row data (list of strings)
    """
    table = Table(title=title, box=box.ROUNDED, show_lines=True)
    for col_name, justify in columns:
        table.add_column(col_name, justify=justify)
    for row in rows:
        table.add_row(*row)
    return table


def format_price(price: float, decimals: int = 2) -> str:
    """Format a price with appropriate decimal places."""
    return f"{price:.{decimals}f}"


def format_lot(lot: float) -> str:
    """Format lot size."""
    return f"{lot:.2f}"


def print_signal_alert(symbol: str, signal: str, entry: float, sl: float, tp: float,
                       confidence: float, rr_ratio: float, lot: float):
    """Print a formatted trade signal alert."""
    panel_color = "green" if signal == "BUY" else "red"
    decimals = 2 if "XA" in symbol else 2

    content = (
        f"[bold]Symbol:[/bold]     {symbol}\n"
        f"[bold]Signal:[/bold]     {color_signal(signal)}\n"
        f"[bold]Entry:[/bold]      {format_price(entry, decimals)}\n"
        f"[bold]Stop Loss:[/bold]  {format_price(sl, decimals)}\n"
        f"[bold]Take Profit:[/bold]{format_price(tp, decimals)}\n"
        f"[bold]Lot Size:[/bold]   {format_lot(lot)}\n"
        f"[bold]R:R Ratio:[/bold]  1:{rr_ratio:.1f}\n"
        f"[bold]Confidence:[/bold] {color_confidence(confidence)}"
    )

    console.print(Panel(
        content,
        title=f"[bold {panel_color}]TRADE SIGNAL[/bold {panel_color}]",
        border_style=panel_color,
        box=box.HEAVY,
    ))
