"""
Comandos interactivos de Telegram para el Grid Trading Bot.
Usa python-telegram-bot v20+ (async).
"""
import asyncio
import logging
import threading
from datetime import datetime
from typing import Any, Optional

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    filters,
)

logger = logging.getLogger(__name__)


class TelegramCommands:
    """
    Bot de Telegram interactivo con comandos para consultar el estado del bot.
    Corre en un thread separado con su propio event loop.
    Solo responde al chat_id configurado (seguridad).
    """

    def __init__(self, bot_token: str, chat_id: str, bot_ref: Any):
        """
        Inicializa los comandos de Telegram.

        Args:
            bot_token: Token del bot de Telegram
            chat_id: Chat ID autorizado
            bot_ref: Referencia al GridBot
        """
        self.bot_token = bot_token
        self.chat_id = str(chat_id)
        self.bot = bot_ref
        self.enabled = bool(bot_token and chat_id)
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._app: Optional[Application] = None

        if not self.enabled:
            logger.warning("TelegramCommands deshabilitado: faltan credenciales")

    def _is_authorized(self, update: Update) -> bool:
        """Verifica si el mensaje viene del chat autorizado."""
        return str(update.effective_chat.id) == self.chat_id

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /status - Estado rapido del bot."""
        if not self._is_authorized(update):
            return

        try:
            current_price = self.bot.exchange.get_current_price(
                self.bot.config.trading.symbol
            )
        except Exception:
            current_price = 0

        summary = self.bot.metrics.get_summary()
        uptime = datetime.utcnow() - self.bot.metrics.started_at
        uptime_str = str(uptime).split(".")[0]

        paused = self.bot.circuit_breaker.is_paused
        status_icon = "PAUSADO" if paused else "ACTIVO"

        profit_sign = "+" if summary["total_profit_usdt"] >= 0 else ""

        msg = (
            f"<b>GridBot - {status_icon}</b>\n\n"
            f"Modo: {self.bot.config.mode.upper()}\n"
            f"Par: {self.bot.config.trading.symbol}\n"
            f"Precio: ${current_price:,.2f}\n"
            f"P&amp;L: {profit_sign}${summary['total_profit_usdt']:.4f}\n"
            f"Trades hoy: {summary['total_trades']}\n"
            f"Ordenes activas: {len(self.bot.order_map)}\n"
            f"Uptime: {uptime_str}"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /stats - Estadisticas detalladas."""
        if not self._is_authorized(update):
            return

        summary = self.bot.metrics.get_summary()
        profit_sign = "+" if summary["total_profit_usdt"] >= 0 else ""
        return_sign = "+" if summary["total_return_pct"] >= 0 else ""

        msg = (
            f"<b>Estadisticas GridBot</b>\n\n"
            f"<b>Trades:</b>\n"
            f"  Total: {summary['total_trades']}\n"
            f"  Ganados: {summary['winning_trades']}\n"
            f"  Perdidos: {summary['losing_trades']}\n"
            f"  Win rate: {summary['win_rate']}%\n"
            f"  Trades/dia: {summary['trades_per_day']}\n\n"
            f"<b>Profit:</b>\n"
            f"  Total: {profit_sign}${summary['total_profit_usdt']:.4f}\n"
            f"  Retorno: {return_sign}{summary['total_return_pct']}%\n"
            f"  Promedio: ${summary['average_profit_usdt']:.4f}\n"
            f"  Profit factor: {summary['profit_factor']}\n\n"
            f"<b>Riesgo:</b>\n"
            f"  Max drawdown: {summary['max_drawdown_pct']}%\n"
            f"  Drawdown actual: {summary['current_drawdown_pct']}%\n\n"
            f"<b>Portfolio:</b>\n"
            f"  Valor inicial: ${summary['initial_value']:.2f}\n"
            f"  Valor actual: ${summary['current_value']:.2f}\n"
            f"  Valor pico: ${summary['peak_value']:.2f}"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /trades - Ultimos 5 trades."""
        if not self._is_authorized(update):
            return

        recent = self.bot.metrics.get_recent_trades(24)

        if not recent:
            await update.message.reply_text("No hay trades recientes.")
            return

        last_5 = recent[-5:]
        lines = ["<b>Ultimos Trades</b>\n"]

        for t in reversed(last_5):
            profit_sign = "+" if t.profit_usdt >= 0 else ""
            time_str = t.timestamp.strftime("%H:%M")
            lines.append(
                f"{time_str} | "
                f"${t.buy_price:,.2f} -> ${t.sell_price:,.2f} | "
                f"{profit_sign}${t.profit_usdt:.4f}"
            )

        await update.message.reply_text("\n".join(lines), parse_mode="HTML")

    async def _cmd_grid(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /grid - Visualizacion ASCII del grid."""
        if not self._is_authorized(update):
            return

        try:
            current_price = self.bot.exchange.get_current_price(
                self.bot.config.trading.symbol
            )
        except Exception:
            current_price = 0

        # Obtener ordenes activas por nivel
        active_sides = {}
        for order_id, info in self.bot.order_map.items():
            active_sides[info["grid_level"]] = info["side"]

        lines = [
            f"<b>Grid - {self.bot.config.trading.symbol}</b>",
            f"<code>",
        ]

        # Dibujar grid de arriba hacia abajo
        for i in range(len(self.bot.grid_levels) - 1, -1, -1):
            price = self.bot.grid_levels[i]
            is_current = (
                i < len(self.bot.grid_levels) - 1
                and self.bot.grid_levels[i] <= current_price <= self.bot.grid_levels[i + 1]
            ) or (
                i == len(self.bot.grid_levels) - 1
                and current_price >= self.bot.grid_levels[i]
            )

            # Indicador de orden
            if i in active_sides:
                side = active_sides[i]
                marker = "BUY " if side == "buy" else "SELL"
            else:
                marker = "    "

            # Indicador de precio actual
            price_indicator = " <--" if is_current else ""

            lines.append(f"  {i:2d} | ${price:>10,.2f} | {marker}{price_indicator}")

        lines.append(f"</code>")
        lines.append(f"\nPrecio actual: ${current_price:,.2f}")
        lines.append(f"Ordenes activas: {len(self.bot.order_map)}")

        await update.message.reply_text("\n".join(lines), parse_mode="HTML")

    async def _cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /help - Lista de comandos."""
        if not self._is_authorized(update):
            return

        msg = (
            "<b>GridBot - Comandos</b>\n\n"
            "/status - Estado rapido del bot\n"
            "/stats - Estadisticas detalladas\n"
            "/trades - Ultimos 5 trades\n"
            "/grid - Visualizacion del grid\n"
            "/help - Esta ayuda"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    def start(self) -> None:
        """Inicia el bot de Telegram en un thread separado."""
        if not self.enabled:
            return

        self._thread = threading.Thread(
            target=self._run_bot,
            daemon=True,
            name="telegram-commands-thread",
        )
        self._thread.start()
        logger.info("TelegramCommands iniciado")

    def _run_bot(self) -> None:
        """Ejecuta el bot de Telegram con su propio event loop."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        try:
            self._loop.run_until_complete(self._start_polling())
        except Exception as e:
            logger.error(f"Error en TelegramCommands: {e}")
        finally:
            self._loop.close()

    async def _start_polling(self) -> None:
        """Inicia el polling del bot."""
        self._app = (
            Application.builder()
            .token(self.bot_token)
            .build()
        )

        # Registrar handlers
        self._app.add_handler(CommandHandler("status", self._cmd_status))
        self._app.add_handler(CommandHandler("stats", self._cmd_stats))
        self._app.add_handler(CommandHandler("trades", self._cmd_trades))
        self._app.add_handler(CommandHandler("grid", self._cmd_grid))
        self._app.add_handler(CommandHandler("help", self._cmd_help))

        await self._app.initialize()
        await self._app.start()
        await self._app.updater.start_polling(drop_pending_updates=True)

        # Mantener corriendo
        try:
            while True:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            pass
        finally:
            await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()

    def stop(self) -> None:
        """Detiene el bot de Telegram."""
        if not self.enabled or not self._loop:
            return

        # Cancelar todas las tareas del loop
        for task in asyncio.all_tasks(self._loop):
            self._loop.call_soon_threadsafe(task.cancel)

        logger.info("TelegramCommands detenido")
