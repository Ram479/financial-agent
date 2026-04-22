"""MT5 connection management — initialize, login, shutdown."""

import MetaTrader5 as mt5

from src.config.settings import load_config
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


class MT5Connection:
    """Manages the MetaTrader5 terminal connection."""

    def __init__(self, config: dict | None = None):
        self.config = config or load_config()
        self._connected = False

    def connect(self) -> bool:
        """Initialize MT5 terminal and login."""
        mt5_config = self.config.get("mt5", {})
        path = mt5_config.get("path")

        # Initialize terminal
        init_kwargs = {}
        if path:
            init_kwargs["path"] = path

        if not mt5.initialize(**init_kwargs):
            error = mt5.last_error()
            logger.error("MT5 initialization failed: %s", error)
            return False

        logger.info("MT5 terminal initialized")

        # Login if credentials provided
        login = mt5_config.get("login")
        password = mt5_config.get("password")
        server = mt5_config.get("server")

        if login and password and server:
            if not mt5.login(login=int(login), password=password, server=server):
                error = mt5.last_error()
                logger.error("MT5 login failed: %s", error)
                mt5.shutdown()
                return False
            logger.info("Logged in to MT5 account %s on %s", login, server)

        self._connected = True
        return True

    def disconnect(self):
        """Shutdown the MT5 terminal connection."""
        if self._connected:
            mt5.shutdown()
            self._connected = False
            logger.info("MT5 connection closed")

    @property
    def is_connected(self) -> bool:
        return self._connected

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()
        return False
