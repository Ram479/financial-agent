"""Load and save YAML configuration from ~/.financial-agent/config.yaml."""

import copy
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
import os

from src.config.defaults import DEFAULTS
from src.utils.logger import setup_logger

logger = setup_logger(__name__)

CONFIG_DIR = Path.home() / ".financial-agent"
CONFIG_FILE = CONFIG_DIR / "config.yaml"


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge override into base, returning a new dict."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_config() -> dict:
    """Load configuration from YAML file, merged with defaults.

    Also loads .env for MT5 credentials if present.
    """
    load_dotenv()

    config = copy.deepcopy(DEFAULTS)

    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r") as f:
                file_config = yaml.safe_load(f) or {}
            config = _deep_merge(config, file_config)
            logger.info("Loaded config from %s", CONFIG_FILE)
        except Exception as e:
            logger.error("Failed to load config file: %s", e)

    # Override MT5 credentials from environment variables
    env_login = os.getenv("MT5_LOGIN")
    if env_login:
        config["mt5"]["login"] = int(env_login)
    env_password = os.getenv("MT5_PASSWORD")
    if env_password:
        config["mt5"]["password"] = env_password
    env_server = os.getenv("MT5_SERVER")
    if env_server:
        config["mt5"]["server"] = env_server

    # Override trading mode from env
    env_mode = os.getenv("TRADING_MODE")
    if env_mode:
        config["trading"]["mode"] = env_mode

    # Override risk settings from env
    for env_key, config_key in [
        ("DAILY_LOSS_LIMIT", "daily_loss_limit"),
        ("MAX_DRAWDOWN", "max_drawdown"),
        ("SLIPPAGE_BUFFER", "slippage_buffer"),
    ]:
        val = os.getenv(env_key)
        if val:
            config["risk"][config_key] = float(val)

    return config


def save_config(config: dict):
    """Save configuration to YAML file."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    # Don't persist secrets to the YAML file
    save_data = copy.deepcopy(config)
    if "mt5" in save_data:
        save_data["mt5"].pop("password", None)

    with open(CONFIG_FILE, "w") as f:
        yaml.dump(save_data, f, default_flow_style=False, sort_keys=False)

    logger.info("Config saved to %s", CONFIG_FILE)


def get_config_value(config: dict, dotpath: str) -> Any:
    """Get a nested config value using dot notation, e.g. 'risk.daily_loss_limit'."""
    keys = dotpath.split(".")
    current = config
    for key in keys:
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return None
    return current


def set_config_value(config: dict, dotpath: str, value: Any) -> dict:
    """Set a nested config value using dot notation."""
    keys = dotpath.split(".")
    current = config
    for key in keys[:-1]:
        if key not in current:
            current[key] = {}
        current = current[key]
    current[keys[-1]] = value
    return config
