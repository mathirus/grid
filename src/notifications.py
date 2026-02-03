"""
Sistema de notificaciones (Telegram) y logging avanzado.
"""
import json
import logging
import requests
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any
from logging.handlers import RotatingFileHandler

# ==================== LOGGING SETUP ====================

class JSONFormatter(logging.Formatter):
    """Formatter que produce logs en formato JSON para facil parsing."""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Agregar exception info si existe
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        # Agregar campos extra si existen
        if hasattr(record, "extra_data"):
            log_data["data"] = record.extra_data

        return json.dumps(log_data)


class TradeLogger:
    """
    Logger especializado para trades.
    Escribe en formato JSON Lines (un JSON por linea) para facil analisis.
    """

    def __init__(self, log_path: str = "logs/trades.jsonl"):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event_type: str, data: Dict[str, Any]) -> None:
        """
        Registra un evento de trade.

        Args:
            event_type: Tipo de evento ('order_placed', 'order_filled', 'trade_completed', etc)
            data: Datos del evento
        """
        log_entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "event": event_type,
            **data
        }

        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry) + "\n")

    def log_order_placed(
        self,
        order_id: str,
        side: str,
        price: float,
        quantity: float,
        grid_level: int
    ) -> None:
        """Registra una orden colocada."""
        self.log("order_placed", {
            "order_id": order_id,
            "side": side,
            "price": price,
            "quantity": quantity,
            "grid_level": grid_level,
        })

    def log_order_filled(
        self,
        order_id: str,
        side: str,
        price: float,
        quantity: float,
        fill_price: Optional[float] = None
    ) -> None:
        """Registra una orden ejecutada."""
        self.log("order_filled", {
            "order_id": order_id,
            "side": side,
            "price": price,
            "quantity": quantity,
            "fill_price": fill_price or price,
        })

    def log_trade_completed(
        self,
        buy_price: float,
        sell_price: float,
        quantity: float,
        profit_usdt: float,
        profit_pct: float
    ) -> None:
        """Registra un ciclo buy-sell completado."""
        self.log("trade_completed", {
            "buy_price": buy_price,
            "sell_price": sell_price,
            "quantity": quantity,
            "profit_usdt": profit_usdt,
            "profit_pct": profit_pct,
        })

    def log_bot_event(self, event: str, details: Optional[Dict] = None) -> None:
        """Registra un evento del bot."""
        self.log("bot_event", {
            "event": event,
            "details": details or {},
        })

    def log_error(self, error: str, context: Optional[Dict] = None) -> None:
        """Registra un error."""
        self.log("error", {
            "error": error,
            "context": context or {},
        })


def setup_logging(
    log_level: str = "INFO",
    log_to_file: bool = True,
    log_to_console: bool = True,
    json_logging: bool = False,
    log_dir: str = "logs",
    max_size_mb: int = 50,
    backup_count: int = 5
) -> logging.Logger:
    """
    Configura el sistema de logging.

    Args:
        log_level: Nivel de log (DEBUG, INFO, WARNING, ERROR)
        log_to_file: Guardar logs en archivo
        log_to_console: Mostrar logs en consola
        json_logging: Usar formato JSON
        log_dir: Directorio de logs
        max_size_mb: Tamano maximo de archivo antes de rotar
        backup_count: Cantidad de archivos de backup

    Returns:
        Logger configurado
    """
    # Crear directorio de logs
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    # Obtener logger root
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)

    # Limpiar handlers existentes
    root_logger.handlers.clear()

    # Formatters
    if json_logging:
        formatter = JSONFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )

    simple_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%H:%M:%S"
    )

    # Handler para archivo
    if log_to_file:
        log_file = log_path / f"bot_{datetime.now().strftime('%Y%m%d')}.log"
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=max_size_mb * 1024 * 1024,
            backupCount=backup_count,
            encoding="utf-8"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    # Handler para consola
    if log_to_console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(getattr(logging, log_level.upper()))
        console_handler.setFormatter(simple_formatter)
        root_logger.addHandler(console_handler)

    # Silenciar loggers ruidosos
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("ccxt").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)

    logger = logging.getLogger("GridBot")
    logger.info(f"Logging configurado (nivel: {log_level}, archivo: {log_to_file})")

    return logger


# ==================== TELEGRAM ====================

class TelegramNotifier:
    """Envia notificaciones via Telegram Bot API."""

    def __init__(self, bot_token: str, chat_id: str):
        """
        Inicializa el notificador de Telegram.

        Args:
            bot_token: Token del bot (de @BotFather)
            chat_id: ID del chat donde enviar mensajes
        """
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.enabled = bool(bot_token and chat_id)
        self.base_url = f"https://api.telegram.org/bot{bot_token}"

        if not self.enabled:
            logging.getLogger(__name__).warning(
                "Telegram no configurado. Notificaciones deshabilitadas."
            )

    def send_message(self, message: str, parse_mode: str = "HTML") -> bool:
        """
        Envia un mensaje.

        Args:
            message: Texto del mensaje
            parse_mode: Formato del mensaje (HTML, Markdown)

        Returns:
            True si se envio exitosamente
        """
        if not self.enabled:
            return False

        try:
            response = requests.post(
                f"{self.base_url}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": message,
                    "parse_mode": parse_mode,
                },
                timeout=10
            )
            response.raise_for_status()
            return True

        except requests.RequestException as e:
            logging.getLogger(__name__).error(f"Error enviando mensaje Telegram: {e}")
            return False

    def notify_bot_started(self, config_summary: str) -> bool:
        """Notifica que el bot inicio."""
        message = f"<b>GridBot Iniciado</b>\n\n{config_summary}"
        return self.send_message(message)

    def notify_bot_stopped(self, reason: str = "Manual") -> bool:
        """Notifica que el bot se detuvo."""
        message = f"<b>GridBot Detenido</b>\n\nRazon: {reason}"
        return self.send_message(message)

    def notify_trade_completed(
        self,
        buy_price: float,
        sell_price: float,
        quantity: float,
        profit_usdt: float,
        profit_pct: float
    ) -> bool:
        """Notifica un trade completado."""
        emoji = "+" if profit_usdt > 0 else ""
        message = (
            f"<b>Trade Completado</b>\n\n"
            f"Compra: ${buy_price:,.2f}\n"
            f"Venta: ${sell_price:,.2f}\n"
            f"Cantidad: {quantity:.6f} BTC\n"
            f"<b>Profit: {emoji}${profit_usdt:.4f} ({emoji}{profit_pct:.2f}%)</b>"
        )
        return self.send_message(message)

    def notify_order_placed(self, side: str, price: float, quantity: float) -> bool:
        """Notifica una orden colocada."""
        emoji = "BUY" if side == "buy" else "SELL"
        message = (
            f"<b>Orden Colocada</b>\n\n"
            f"Tipo: {emoji}\n"
            f"Precio: ${price:,.2f}\n"
            f"Cantidad: {quantity:.6f} BTC"
        )
        return self.send_message(message)

    def notify_circuit_breaker(self, reason: str, volatility: Optional[float] = None) -> bool:
        """Notifica que el circuit breaker se activo."""
        message = f"<b>CIRCUIT BREAKER ACTIVADO</b>\n\nRazon: {reason}"
        if volatility:
            message += f"\nVolatilidad: {volatility:.2f}%"
        return self.send_message(message)

    def notify_error(self, error: str) -> bool:
        """Notifica un error."""
        message = f"<b>ERROR</b>\n\n{error}"
        return self.send_message(message)

    def notify_daily_summary(
        self,
        total_trades: int,
        total_profit_usdt: float,
        total_profit_pct: float,
        btc_balance: float,
        usdt_balance: float,
        btc_price: float
    ) -> bool:
        """Envia resumen diario."""
        total_value = (btc_balance * btc_price) + usdt_balance
        emoji = "+" if total_profit_usdt >= 0 else ""

        message = (
            f"<b>Resumen Diario - GridBot</b>\n\n"
            f"Trades: {total_trades}\n"
            f"Profit: {emoji}${total_profit_usdt:.4f} ({emoji}{total_profit_pct:.2f}%)\n\n"
            f"<b>Balance:</b>\n"
            f"BTC: {btc_balance:.6f}\n"
            f"USDT: ${usdt_balance:.2f}\n"
            f"Total: ${total_value:.2f}\n\n"
            f"Precio BTC: ${btc_price:,.2f}"
        )
        return self.send_message(message)

    def notify_out_of_range(self, current_price: float, lower: float, upper: float) -> bool:
        """Notifica que el precio salio del rango."""
        direction = "arriba" if current_price > upper else "abajo"
        message = (
            f"<b>Precio fuera de rango</b>\n\n"
            f"Precio actual: ${current_price:,.2f}\n"
            f"Rango: ${lower:,.0f} - ${upper:,.0f}\n"
            f"Direccion: {direction}\n\n"
            f"El bot esta esperando que el precio vuelva al rango."
        )
        return self.send_message(message)


# ==================== DAILY SUMMARY SCHEDULER ====================

class DailySummaryScheduler:
    """
    Programa el envio automatico del resumen diario via Telegram.
    Usa la libreria schedule para ejecutar a una hora fija.
    """

    def __init__(
        self,
        notifier: TelegramNotifier,
        metrics_ref,
        config_ref,
        exchange_ref,
        hour: int = 20
    ):
        """
        Inicializa el scheduler.

        Args:
            notifier: TelegramNotifier para enviar mensajes
            metrics_ref: Referencia al MetricsCollector
            config_ref: Referencia a BotConfig
            exchange_ref: Referencia a BinanceExchange
            hour: Hora del dia para enviar el resumen (0-23)
        """
        import schedule as _schedule
        self._schedule = _schedule

        self.notifier = notifier
        self.metrics = metrics_ref
        self.config = config_ref
        self.exchange = exchange_ref

        # Programar envio diario
        time_str = f"{hour:02d}:00"
        self._schedule.every().day.at(time_str).do(self._send_summary)
        logging.getLogger(__name__).info(
            f"Resumen diario programado a las {time_str}"
        )

    def _send_summary(self) -> None:
        """Envia el resumen diario."""
        try:
            summary = self.metrics.get_summary()
            symbol = self.config.trading.symbol
            base_currency = symbol.split("/")[0] if "/" in symbol else "BTC"

            btc_balance = self.exchange.get_balance(base_currency)
            usdt_balance = self.exchange.get_balance("USDT")
            btc_price = self.exchange.get_current_price(symbol)

            self.notifier.notify_daily_summary(
                total_trades=summary["total_trades"],
                total_profit_usdt=summary["total_profit_usdt"],
                total_profit_pct=summary["total_return_pct"],
                btc_balance=btc_balance,
                usdt_balance=usdt_balance,
                btc_price=btc_price,
            )
        except Exception as e:
            logging.getLogger(__name__).error(f"Error enviando resumen diario: {e}")

    def run_pending(self) -> None:
        """Ejecuta tareas pendientes del scheduler. Llamar desde el main loop."""
        self._schedule.run_pending()


# ==================== HELPER FUNCTIONS ====================

def send_telegram_message(token: str, chat_id: str, message: str) -> bool:
    """
    Funcion helper para enviar mensajes de Telegram.

    Args:
        token: Bot token
        chat_id: ID del chat
        message: Mensaje a enviar

    Returns:
        True si se envio exitosamente
    """
    notifier = TelegramNotifier(token, chat_id)
    return notifier.send_message(message)
