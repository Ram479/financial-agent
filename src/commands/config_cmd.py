"""Config command — setup wizard, view/set config."""

import click
from rich.prompt import Prompt, IntPrompt, Confirm

from src.config.settings import load_config, save_config, get_config_value, set_config_value
from src.utils.formatting import console, print_header, print_success, print_info, make_table


@click.command("config")
@click.option("--init", "do_init", is_flag=True, help="Run interactive setup wizard")
@click.option("--get", "get_key", default=None, help="Get a config value (dot notation)")
@click.option("--set", "set_kv", nargs=2, default=None, help="Set a config value (key value)")
@click.option("--show", is_flag=True, help="Show all config")
def config_cmd(do_init, get_key, set_kv, show):
    """Configure the financial agent."""
    config = load_config()

    if do_init:
        _run_setup_wizard(config)
    elif get_key:
        value = get_config_value(config, get_key)
        console.print(f"{get_key} = {value}")
    elif set_kv:
        key, value = set_kv
        # Try to parse as number
        try:
            value = float(value)
            if value == int(value):
                value = int(value)
        except ValueError:
            pass
        config = set_config_value(config, key, value)
        save_config(config)
        print_success(f"Set {key} = {value}")
    elif show:
        _show_config(config)
    else:
        _show_config(config)


def _run_setup_wizard(config: dict):
    """Interactive setup wizard for first-time configuration."""
    print_header("Financial Agent Setup")

    console.print("\n[bold]Step 1: MT5 Connection[/bold]")
    login = IntPrompt.ask("  MT5 Login ID", default=config["mt5"].get("login") or 0)
    password = Prompt.ask("  MT5 Password", password=True)
    server = Prompt.ask("  MT5 Server", default=config["mt5"].get("server") or "")

    config["mt5"]["login"] = login
    config["mt5"]["password"] = password
    config["mt5"]["server"] = server

    mt5_path = Prompt.ask(
        "  MT5 Terminal Path (leave empty for auto-detect)",
        default=config["mt5"].get("path") or "",
    )
    if mt5_path:
        config["mt5"]["path"] = mt5_path

    console.print("\n[bold]Step 2: Trading Mode[/bold]")
    mode = Prompt.ask(
        "  Mode",
        choices=["alert", "auto"],
        default=config["trading"]["mode"],
    )
    config["trading"]["mode"] = mode

    console.print("\n[bold]Step 3: Risk Settings[/bold]")
    config["risk"]["account_balance"] = float(Prompt.ask(
        "  Account Balance ($)",
        default=str(config["risk"]["account_balance"]),
    ))
    config["risk"]["daily_loss_limit"] = float(Prompt.ask(
        "  Daily Loss Limit ($)",
        default=str(config["risk"]["daily_loss_limit"]),
    ))
    config["risk"]["max_drawdown"] = float(Prompt.ask(
        "  Max Drawdown ($)",
        default=str(config["risk"]["max_drawdown"]),
    ))

    console.print("\n[bold]Step 4: Prop Firm Phase[/bold]")
    phase = Prompt.ask(
        "  Current Phase",
        choices=["student", "master", "real"],
        default=config["prop_firm"]["phase"],
    )
    config["prop_firm"]["phase"] = phase

    console.print("\n[bold]Step 5: Default Lot Size[/bold]")
    lot = float(Prompt.ask(
        "  Default Lot Size",
        default=str(config["trading"]["default_lot_size"]),
    ))
    config["trading"]["default_lot_size"] = lot

    save_config(config)
    print_success("Configuration saved!")

    if Confirm.ask("\n  Test MT5 connection now?", default=True):
        _test_connection(config)


def _test_connection(config: dict):
    """Test MT5 connection with saved config."""
    from src.mt5.connection import MT5Connection

    print_info("Testing MT5 connection...")
    conn = MT5Connection(config)
    if conn.connect():
        print_success("Connected to MT5 successfully!")
        from src.mt5.account import AccountInfo
        acct = AccountInfo()
        info = acct.get_info()
        if info:
            console.print(f"  Account: {info['login']} ({info['server']})")
            console.print(f"  Balance: ${info['balance']:.2f}")
            console.print(f"  Equity:  ${info['equity']:.2f}")
            console.print(f"  Leverage: 1:{info['leverage']}")
        conn.disconnect()
    else:
        console.print("[red]Failed to connect to MT5. Check credentials.[/red]")


def _show_config(config: dict):
    """Display current configuration."""
    print_header("Current Configuration")

    rows = []
    for section, values in config.items():
        if isinstance(values, dict):
            for key, val in values.items():
                if key == "password":
                    val = "****" if val else "(not set)"
                rows.append([f"{section}.{key}", str(val)])
        else:
            rows.append([section, str(values)])

    table = make_table(
        "Config",
        [("Key", "left"), ("Value", "left")],
        rows,
    )
    console.print(table)
