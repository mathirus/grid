"""
Configuracion del Grid Trading Bot.
Carga valores desde config.yaml y variables de entorno (.env).
"""
import os
import yaml
import logging
from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger(__name__)


@dataclass
class TradingConfig:
    """Configuracion de trading."""
    symbol: str = "BTC/USDT"
    total_investment: float = 200.0


@dataclass
class GridConfig:
    """Configuracion del grid."""
    type: str = "arithmetic"  # arithmetic o geometric
    lower_price: float = 92000.0
    upper_price: float = 108000.0
    num_grids: int = 10


@dataclass
class BotSettings:
    """Configuracion del comportamiento del bot."""
    check_interval: int = 30
    max_retries: int = 3
    retry_delay: int = 10


@dataclass
class TrailingConfig:
    """Configuracion de trailing grid."""
    enabled: bool = False
    distance_pct: float = 2.0
    cooldown_seconds: int = 300


@dataclass
class CircuitBreakerConfig:
    """Configuracion del circuit breaker."""
    enabled: bool = True
    volatility_threshold: float = 10.0
    cooldown_minutes: int = 60
    max_daily_loss_pct: float = 5.0


@dataclass
class NotificationsConfig:
    """Configuracion de notificaciones."""
    telegram_enabled: bool = True
    notify_on_trade: bool = True
    notify_on_error: bool = True
    notify_on_pause: bool = True
    daily_summary: bool = True
    daily_summary_hour: int = 20


@dataclass
class LoggingConfig:
    """Configuracion de logging."""
    level: str = "INFO"
    log_to_file: bool = True
    log_to_console: bool = True
    json_logging: bool = True
    max_log_size_mb: int = 50
    keep_logs_days: int = 30


@dataclass
class DatabaseConfig:
    """Configuracion de MySQL."""
    host: str = "localhost"
    port: int = 3306
    user: str = "gridbot"
    password: str = ""
    database: str = "gridbot"

    @property
    def connection_string(self) -> str:
        """Retorna string de conexion para SQLAlchemy."""
        return f"mysql+pymysql://{self.user}:{self.password}@{self.host}:{self.port}/{self.database}"


@dataclass
class ExchangeConfig:
    """Configuracion de credenciales del exchange."""
    api_key: str = ""
    api_secret: str = ""
    testnet_api_key: str = ""
    testnet_api_secret: str = ""


@dataclass
class TelegramConfig:
    """Configuracion de Telegram."""
    bot_token: str = ""
    chat_id: str = ""


@dataclass
class DashboardConfig:
    """Configuracion del dashboard web."""
    enabled: bool = True
    host: str = "0.0.0.0"
    port: int = 5000


@dataclass
class BotConfig:
    """Configuracion completa del bot."""
    # Modo de operacion
    mode: str = "testnet"  # production, testnet, paper

    # Sub-configuraciones
    trading: TradingConfig = field(default_factory=TradingConfig)
    grid: GridConfig = field(default_factory=GridConfig)
    bot: BotSettings = field(default_factory=BotSettings)
    trailing: TrailingConfig = field(default_factory=TrailingConfig)
    circuit_breaker: CircuitBreakerConfig = field(default_factory=CircuitBreakerConfig)
    notifications: NotificationsConfig = field(default_factory=NotificationsConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    exchange: ExchangeConfig = field(default_factory=ExchangeConfig)
    telegram: TelegramConfig = field(default_factory=TelegramConfig)
    dashboard: DashboardConfig = field(default_factory=DashboardConfig)

    @property
    def is_testnet(self) -> bool:
        """Retorna True si estamos en modo testnet."""
        return self.mode == "testnet"

    @property
    def is_paper(self) -> bool:
        """Retorna True si estamos en modo paper trading."""
        return self.mode == "paper"

    @property
    def is_production(self) -> bool:
        """Retorna True si estamos en modo produccion."""
        return self.mode == "production"

    @property
    def active_api_key(self) -> str:
        """Retorna la API key activa segun el modo."""
        if self.is_testnet:
            return self.exchange.testnet_api_key
        return self.exchange.api_key

    @property
    def active_api_secret(self) -> str:
        """Retorna el API secret activo segun el modo."""
        if self.is_testnet:
            return self.exchange.testnet_api_secret
        return self.exchange.api_secret


def load_config(
    config_path: Optional[str] = None,
    env_path: Optional[str] = None,
    mode: Optional[str] = None
) -> BotConfig:
    """
    Carga la configuracion completa del bot.

    Args:
        config_path: Ruta al archivo config.yaml (opcional)
        env_path: Ruta al archivo .env (opcional)
        mode: Modo de operacion (production, testnet, paper). Sobreescribe .env

    Returns:
        BotConfig con toda la configuracion

    Raises:
        FileNotFoundError: Si no se encuentra el archivo de configuracion
        ValueError: Si hay errores en la configuracion
    """
    # Determinar rutas
    base_path = Path(__file__).parent.parent

    if config_path is None:
        config_path = base_path / "config" / "config.yaml"
    else:
        config_path = Path(config_path)

    if env_path is None:
        env_path = base_path / ".env"
    else:
        env_path = Path(env_path)

    # Cargar variables de entorno
    if env_path.exists():
        load_dotenv(env_path)
        logger.debug(f"Variables de entorno cargadas desde {env_path}")
    else:
        logger.warning(f"Archivo .env no encontrado en {env_path}")

    # Cargar YAML
    if not config_path.exists():
        raise FileNotFoundError(f"Archivo de configuracion no encontrado: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        yaml_config = yaml.safe_load(f)

    logger.debug(f"Configuracion YAML cargada desde {config_path}")

    # Construir configuracion
    config = BotConfig(
        # Modo de operacion (prioridad: argumento > env > default)
        mode=mode or os.getenv("BOT_MODE", "testnet"),

        # Trading
        trading=TradingConfig(
            symbol=yaml_config.get("trading", {}).get("symbol", "BTC/USDT"),
            total_investment=float(yaml_config.get("trading", {}).get("total_investment", 200)),
        ),

        # Grid
        grid=GridConfig(
            type=yaml_config.get("grid", {}).get("type", "arithmetic"),
            lower_price=float(yaml_config.get("grid", {}).get("lower_price", 92000)),
            upper_price=float(yaml_config.get("grid", {}).get("upper_price", 108000)),
            num_grids=int(yaml_config.get("grid", {}).get("num_grids", 10)),
        ),

        # Bot settings
        bot=BotSettings(
            check_interval=int(yaml_config.get("bot", {}).get("check_interval", 30)),
            max_retries=int(yaml_config.get("bot", {}).get("max_retries", 3)),
            retry_delay=int(yaml_config.get("bot", {}).get("retry_delay", 10)),
        ),

        # Trailing
        trailing=TrailingConfig(
            enabled=yaml_config.get("trailing", {}).get("enabled", False),
            distance_pct=float(yaml_config.get("trailing", {}).get("distance_pct", 2.0)),
            cooldown_seconds=int(yaml_config.get("trailing", {}).get("cooldown_seconds", 300)),
        ),

        # Circuit breaker
        circuit_breaker=CircuitBreakerConfig(
            enabled=yaml_config.get("circuit_breaker", {}).get("enabled", True),
            volatility_threshold=float(yaml_config.get("circuit_breaker", {}).get("volatility_threshold", 10)),
            cooldown_minutes=int(yaml_config.get("circuit_breaker", {}).get("cooldown_minutes", 60)),
            max_daily_loss_pct=float(yaml_config.get("circuit_breaker", {}).get("max_daily_loss_pct", 5)),
        ),

        # Notifications
        notifications=NotificationsConfig(
            telegram_enabled=yaml_config.get("notifications", {}).get("telegram_enabled", True),
            notify_on_trade=yaml_config.get("notifications", {}).get("notify_on_trade", True),
            notify_on_error=yaml_config.get("notifications", {}).get("notify_on_error", True),
            notify_on_pause=yaml_config.get("notifications", {}).get("notify_on_pause", True),
            daily_summary=yaml_config.get("notifications", {}).get("daily_summary", True),
            daily_summary_hour=int(yaml_config.get("notifications", {}).get("daily_summary_hour", 20)),
        ),

        # Logging
        logging=LoggingConfig(
            level=yaml_config.get("logging", {}).get("level", "INFO"),
            log_to_file=yaml_config.get("logging", {}).get("log_to_file", True),
            log_to_console=yaml_config.get("logging", {}).get("log_to_console", True),
            json_logging=yaml_config.get("logging", {}).get("json_logging", True),
            max_log_size_mb=int(yaml_config.get("logging", {}).get("max_log_size_mb", 50)),
            keep_logs_days=int(yaml_config.get("logging", {}).get("keep_logs_days", 30)),
        ),

        # Database (desde .env)
        database=DatabaseConfig(
            host=os.getenv("MYSQL_HOST", "localhost"),
            port=int(os.getenv("MYSQL_PORT", 3306)),
            user=os.getenv("MYSQL_USER", "gridbot"),
            password=os.getenv("MYSQL_PASSWORD", ""),
            database=os.getenv("MYSQL_DATABASE", "gridbot"),
        ),

        # Exchange credentials (desde .env)
        exchange=ExchangeConfig(
            api_key=os.getenv("BINANCE_API_KEY", ""),
            api_secret=os.getenv("BINANCE_API_SECRET", ""),
            testnet_api_key=os.getenv("BINANCE_TESTNET_API_KEY", ""),
            testnet_api_secret=os.getenv("BINANCE_TESTNET_API_SECRET", ""),
        ),

        # Telegram (desde .env)
        telegram=TelegramConfig(
            bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
            chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        ),

        # Dashboard
        dashboard=DashboardConfig(
            enabled=yaml_config.get("dashboard", {}).get("enabled", True),
            host=yaml_config.get("dashboard", {}).get("host", "0.0.0.0"),
            port=int(yaml_config.get("dashboard", {}).get("port", 5000)),
        ),
    )

    # Validar configuracion
    _validate_config(config)

    return config


def _validate_config(config: BotConfig) -> None:
    """
    Valida la configuracion y lanza excepciones si hay errores.

    Args:
        config: Configuracion a validar

    Raises:
        ValueError: Si hay errores en la configuracion
    """
    errors = []

    # Validar grid
    if config.grid.lower_price >= config.grid.upper_price:
        errors.append("lower_price debe ser menor que upper_price")

    if config.grid.num_grids < 2:
        errors.append("num_grids debe ser al menos 2")

    # Validar inversion minima por orden (Binance minimo $5)
    min_order_value = config.trading.total_investment / config.grid.num_grids
    if min_order_value < 5:
        errors.append(
            f"Capital por orden (${min_order_value:.2f}) es menor al minimo de Binance ($5). "
            f"Reduce num_grids o aumenta total_investment."
        )

    # Validar API keys segun modo
    if config.is_production:
        if not config.exchange.api_key or not config.exchange.api_secret:
            errors.append("API keys de produccion requeridas en modo production")
    elif config.is_testnet:
        if not config.exchange.testnet_api_key or not config.exchange.testnet_api_secret:
            errors.append("API keys de testnet requeridas en modo testnet")

    # Validar Telegram si esta habilitado
    if config.notifications.telegram_enabled:
        if not config.telegram.bot_token or not config.telegram.chat_id:
            logger.warning("Telegram habilitado pero faltan credenciales. Notificaciones desactivadas.")
            config.notifications.telegram_enabled = False

    # Lanzar errores si los hay
    if errors:
        raise ValueError("Errores de configuracion:\n- " + "\n- ".join(errors))

    logger.info(f"Configuracion validada correctamente (modo: {config.mode})")


def print_config_summary(config: BotConfig) -> None:
    """Imprime un resumen de la configuracion."""
    print("\n" + "=" * 50)
    print("GRID TRADING BOT - CONFIGURACION")
    print("=" * 50)
    print(f"Modo:              {config.mode.upper()}")
    print(f"Par:               {config.trading.symbol}")
    print(f"Inversion:         ${config.trading.total_investment}")
    print(f"Rango:             ${config.grid.lower_price:,.0f} - ${config.grid.upper_price:,.0f}")
    print(f"Grids:             {config.grid.num_grids}")
    print(f"$ por orden:       ${config.trading.total_investment / config.grid.num_grids:.2f}")
    print(f"Intervalo check:   {config.bot.check_interval}s")
    print(f"Trailing:          {'SI' if config.trailing.enabled else 'NO'}")
    print(f"Circuit Breaker:   {'SI' if config.circuit_breaker.enabled else 'NO'}")
    print(f"Telegram:          {'SI' if config.notifications.telegram_enabled else 'NO'}")
    print(f"Dashboard:         {'SI (:' + str(config.dashboard.port) + ')' if config.dashboard.enabled else 'NO'}")
    print(f"MySQL:             {config.database.host}:{config.database.port}/{config.database.database}")
    print("=" * 50 + "\n")
