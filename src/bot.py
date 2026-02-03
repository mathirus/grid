"""
Grid Trading Bot - Logica principal.
Integra todos los componentes y ejecuta el loop de trading.
"""
import time
import signal
import logging
import json
from datetime import datetime, timedelta
from typing import Optional, Dict, List

from .config import BotConfig, print_config_summary
from .exchange import BinanceExchange, OrderStatus
from .grid import (
    create_grid_setup,
    create_initial_orders,
    get_inverse_order,
    is_price_in_range,
    calculate_profit_per_cycle,
    GridLevel,
    print_grid_summary,
)
from .state import StateManager
from .metrics import MetricsCollector, print_metrics_summary
from .notifications import TelegramNotifier, TradeLogger, setup_logging, DailySummaryScheduler
from .trailing import TrailingManager
from .circuit_breaker import CircuitBreaker
from .dashboard import Dashboard
from .telegram_commands import TelegramCommands

logger = logging.getLogger(__name__)


class GridBot:
    """
    Grid Trading Bot principal.

    Coordina todos los componentes y ejecuta el loop de trading.
    """

    def __init__(self, config: BotConfig):
        """
        Inicializa el bot.

        Args:
            config: Configuracion completa del bot
        """
        self.config = config
        self.running = False
        self.shutdown_requested = False

        # Configurar logging
        setup_logging(
            log_level=config.logging.level,
            log_to_file=config.logging.log_to_file,
            log_to_console=config.logging.log_to_console,
            json_logging=config.logging.json_logging,
        )

        logger.info("=" * 60)
        logger.info("GRID TRADING BOT - INICIANDO")
        logger.info("=" * 60)

        # Inicializar componentes
        self._init_components()

        # Estado del grid
        self.grid_levels: List[float] = []
        self.quantity_per_order: float = 0
        self.order_map: Dict[str, Dict] = {}  # order_id -> {grid_level, side, price}
        self.pending_sells: Dict[int, Dict] = {}  # grid_level -> {buy_price, buy_order_id}

    def _init_components(self) -> None:
        """Inicializa todos los componentes del bot."""
        # Exchange
        logger.info("Inicializando conexion con exchange...")
        self.exchange = BinanceExchange(
            api_key=self.config.active_api_key,
            api_secret=self.config.active_api_secret,
            testnet=self.config.is_testnet,
            paper_trading=self.config.is_paper,
        )

        # State Manager (MySQL)
        logger.info("Inicializando base de datos...")
        self.state = StateManager(self.config.database.connection_string)

        # Trade Logger
        self.trade_logger = TradeLogger()

        # Metricas
        self.metrics = MetricsCollector(initial_value=self.config.trading.total_investment)

        # Telegram
        self.telegram = TelegramNotifier(
            bot_token=self.config.telegram.bot_token,
            chat_id=self.config.telegram.chat_id,
        )

        # Trailing
        self.trailing = TrailingManager(
            enabled=self.config.trailing.enabled,
            distance_pct=self.config.trailing.distance_pct,
            cooldown_seconds=self.config.trailing.cooldown_seconds,
        )

        # Circuit Breaker
        self.circuit_breaker = CircuitBreaker(
            enabled=self.config.circuit_breaker.enabled,
            volatility_threshold=self.config.circuit_breaker.volatility_threshold,
            cooldown_minutes=self.config.circuit_breaker.cooldown_minutes,
            max_daily_loss_pct=self.config.circuit_breaker.max_daily_loss_pct,
        )

        # Dashboard web
        if self.config.dashboard.enabled:
            self.dashboard = Dashboard(
                bot_ref=self,
                host=self.config.dashboard.host,
                port=self.config.dashboard.port,
            )
        else:
            self.dashboard = None

        # Telegram interactivo (comandos)
        self.telegram_commands = TelegramCommands(
            bot_token=self.config.telegram.bot_token,
            chat_id=self.config.telegram.chat_id,
            bot_ref=self,
        )

        # Resumen diario automatico
        if self.config.notifications.daily_summary:
            self.daily_scheduler = DailySummaryScheduler(
                notifier=self.telegram,
                metrics_ref=self.metrics,
                config_ref=self.config,
                exchange_ref=self.exchange,
                hour=self.config.notifications.daily_summary_hour,
            )
        else:
            self.daily_scheduler = None

        logger.info("Todos los componentes inicializados")

    def run(self) -> None:
        """Ejecuta el bot."""
        self.running = True

        # Registrar handlers de shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        try:
            # Inicializar
            self._initialize()

            # Mostrar configuracion
            print_config_summary(self.config)

            # Verificar estado previo
            if self._has_previous_state():
                logger.info("Recuperando estado previo...")
                self._recover_state()
            else:
                logger.info("Configurando grid inicial...")
                self._setup_initial_grid()

            # Notificar inicio
            self._notify_start()

            # Iniciar dashboard web
            if self.dashboard:
                self.dashboard.start()

            # Iniciar comandos interactivos de Telegram
            self.telegram_commands.start()

            # Loop principal
            self._main_loop()

        except KeyboardInterrupt:
            logger.info("Interrupcion de teclado recibida")
        except Exception as e:
            logger.error(f"Error fatal: {e}", exc_info=True)
            self.telegram.notify_error(str(e))
            self.trade_logger.log_error(str(e))
            raise
        finally:
            self._shutdown()

    def _signal_handler(self, signum, frame) -> None:
        """Maneja senales de shutdown."""
        logger.info(f"Senal {signum} recibida, iniciando shutdown...")
        self.shutdown_requested = True

    def _initialize(self) -> None:
        """Inicializacion del bot."""
        # Obtener precio actual
        current_price = self.exchange.get_current_price(self.config.trading.symbol)
        logger.info(f"Precio actual {self.config.trading.symbol}: ${current_price:,.2f}")

        # Calcular grid
        grid_setup = create_grid_setup(
            lower_price=self.config.grid.lower_price,
            upper_price=self.config.grid.upper_price,
            num_grids=self.config.grid.num_grids,
            total_investment=self.config.trading.total_investment,
            current_price=current_price,
            grid_type=self.config.grid.type,
        )

        self.grid_levels = grid_setup.levels
        self.quantity_per_order = grid_setup.quantity_per_order

        # Configurar trailing con rango inicial
        self.trailing.set_range(
            self.config.grid.lower_price,
            self.config.grid.upper_price
        )

        # Mostrar resumen del grid
        print_grid_summary(grid_setup, current_price)

        # Verificar balance
        usdt_balance = self.exchange.get_balance("USDT")
        btc_balance = self.exchange.get_balance("BTC")
        logger.info(f"Balance: {usdt_balance:.2f} USDT, {btc_balance:.6f} BTC")

        # Verificar profit es positivo
        profit_info = calculate_profit_per_cycle(
            self.config.grid.lower_price,
            self.config.grid.upper_price,
            self.config.grid.num_grids,
        )
        if not profit_info["is_profitable"]:
            logger.warning(
                f"ADVERTENCIA: Grid NO rentable. Profit neto: {profit_info['net_profit_pct']:.3f}%"
            )

    def _has_previous_state(self) -> bool:
        """Verifica si hay estado previo guardado."""
        active_orders = self.state.get_active_orders(self.config.trading.symbol)
        return len(active_orders) > 0

    def _recover_state(self) -> None:
        """Recupera estado previo despues de un reinicio."""
        saved_orders = self.state.get_active_orders(self.config.trading.symbol)
        exchange_orders = self.exchange.get_open_orders(self.config.trading.symbol)
        exchange_order_ids = {o["id"] for o in exchange_orders}

        for order in saved_orders:
            order_id = order["order_id"]

            if order_id in exchange_order_ids:
                # Orden aun activa
                self.order_map[order_id] = {
                    "grid_level": order["grid_level"],
                    "side": order["side"],
                    "price": order["price"],
                }
                logger.debug(f"Orden {order_id} recuperada")
            else:
                # Orden fue ejecutada mientras el bot estaba offline
                logger.info(f"Orden {order_id} fue ejecutada offline")
                self._handle_offline_fill(order)

        logger.info(f"Recuperadas {len(self.order_map)} ordenes activas")

        # Registrar evento
        self.trade_logger.log_bot_event("state_recovered", {
            "active_orders": len(self.order_map),
            "offline_fills": len(saved_orders) - len(self.order_map),
        })

    def _setup_initial_grid(self) -> None:
        """Configura el grid inicial."""
        current_price = self.exchange.get_current_price(self.config.trading.symbol)

        buy_orders, sell_orders = create_initial_orders(
            self.grid_levels,
            current_price,
            self.quantity_per_order,
        )

        logger.info(
            f"Colocando {len(buy_orders)} BUY y {len(sell_orders)} SELL ordenes..."
        )

        # Colocar ordenes
        for order in buy_orders + sell_orders:
            self._place_order(order)

        # Registrar evento
        self.trade_logger.log_bot_event("grid_initialized", {
            "buy_orders": len(buy_orders),
            "sell_orders": len(sell_orders),
            "current_price": current_price,
        })

    def _place_order(self, grid_level: GridLevel) -> Optional[str]:
        """Coloca una orden y la registra."""
        result = self.exchange.place_limit_order(
            symbol=self.config.trading.symbol,
            side=grid_level.side,
            price=grid_level.price,
            quantity=grid_level.quantity,
        )

        if not result.success:
            logger.error(f"Error colocando orden: {result.error}")
            self.trade_logger.log_error(result.error, {
                "side": grid_level.side,
                "price": grid_level.price,
            })
            return None

        # Guardar en base de datos
        self.state.save_order(
            order_id=result.order_id,
            symbol=self.config.trading.symbol,
            side=grid_level.side,
            price=grid_level.price,
            quantity=grid_level.quantity,
            grid_level=grid_level.index,
        )

        # Guardar en memoria
        self.order_map[result.order_id] = {
            "grid_level": grid_level.index,
            "side": grid_level.side,
            "price": grid_level.price,
        }

        # Log
        self.trade_logger.log_order_placed(
            order_id=result.order_id,
            side=grid_level.side,
            price=grid_level.price,
            quantity=grid_level.quantity,
            grid_level=grid_level.index,
        )

        return result.order_id

    def _main_loop(self) -> None:
        """Loop principal del bot."""
        logger.info(f"Iniciando loop principal (intervalo: {self.config.bot.check_interval}s)")

        last_metrics_save = datetime.utcnow()
        metrics_save_interval = timedelta(minutes=15)

        while self.running and not self.shutdown_requested:
            try:
                # Obtener precio actual
                current_price = self.exchange.get_current_price(self.config.trading.symbol)

                # Verificar circuit breaker
                volatility = self.exchange.get_volatility_1h()
                is_paused, pause_reason = self.circuit_breaker.check(volatility=volatility)

                if is_paused:
                    logger.warning(f"Bot pausado: {pause_reason}")
                    time.sleep(self.config.bot.check_interval)
                    continue

                # Paper trading: verificar fills simulados
                if self.config.is_paper:
                    filled = self.exchange.paper_check_fills(current_price)
                    for order_id in filled:
                        if order_id in self.order_map:
                            self._handle_filled_order(order_id)

                # Verificar estado de ordenes
                self._check_orders()

                # Verificar trailing
                self._check_trailing(current_price)

                # Actualizar metricas
                self._update_metrics(current_price)

                # Guardar metricas periodicamente
                if datetime.utcnow() - last_metrics_save > metrics_save_interval:
                    self._save_metrics_snapshot(current_price)
                    last_metrics_save = datetime.utcnow()

                # Log status
                self._log_status(current_price)

                # Ejecutar tareas programadas (resumen diario)
                if self.daily_scheduler:
                    self.daily_scheduler.run_pending()

                # Esperar
                time.sleep(self.config.bot.check_interval)

            except Exception as e:
                logger.error(f"Error en loop: {e}", exc_info=True)

                # Registrar error de API
                if self.circuit_breaker.record_api_error():
                    self.telegram.notify_circuit_breaker("Errores de API repetidos")

                time.sleep(self.config.bot.retry_delay)

    def _check_orders(self) -> None:
        """Verifica el estado de todas las ordenes activas."""
        for order_id in list(self.order_map.keys()):
            status = self.exchange.get_order_status(order_id, self.config.trading.symbol)

            if status == OrderStatus.FILLED:
                self._handle_filled_order(order_id)
            elif status == OrderStatus.CANCELED:
                self._handle_canceled_order(order_id)
            elif status == OrderStatus.NOT_FOUND:
                logger.warning(f"Orden {order_id} no encontrada, removiendo...")
                self._remove_order(order_id)

        # Reset error counter si llegamos aqui sin errores
        self.circuit_breaker.reset_api_errors()

    def _handle_filled_order(self, order_id: str) -> None:
        """Maneja una orden que fue ejecutada."""
        if order_id not in self.order_map:
            return

        order_info = self.order_map.pop(order_id)
        grid_level = order_info["grid_level"]
        side = order_info["side"]
        price = order_info["price"]

        logger.info(f"Orden ejecutada: {side.upper()} @ ${price:,.2f} (level {grid_level})")

        # Log
        self.trade_logger.log_order_filled(
            order_id=order_id,
            side=side,
            price=price,
            quantity=self.quantity_per_order,
        )

        # Marcar como filled en DB
        self.state.mark_order_filled(order_id)

        if side == "buy":
            # BUY ejecutada -> colocar SELL en nivel superior
            self._handle_buy_filled(order_id, grid_level, price)
        else:
            # SELL ejecutada -> colocar BUY en nivel inferior y registrar profit
            self._handle_sell_filled(order_id, grid_level, price)

    def _handle_buy_filled(self, order_id: str, grid_level: int, price: float) -> None:
        """Maneja una orden BUY ejecutada."""
        # Guardar info para calcular profit cuando se venda
        self.pending_sells[grid_level] = {
            "buy_price": price,
            "buy_order_id": order_id,
        }

        # Colocar SELL en nivel superior
        inverse = get_inverse_order(
            GridLevel(index=grid_level, price=price, quantity=self.quantity_per_order, side="buy"),
            self.grid_levels,
            self.quantity_per_order,
        )

        if inverse:
            self._place_order(inverse)

    def _handle_sell_filled(self, order_id: str, grid_level: int, price: float) -> None:
        """Maneja una orden SELL ejecutada."""
        # Colocar BUY en nivel inferior
        inverse = get_inverse_order(
            GridLevel(index=grid_level, price=price, quantity=self.quantity_per_order, side="sell"),
            self.grid_levels,
            self.quantity_per_order,
        )

        if inverse:
            self._place_order(inverse)

        # Calcular profit si hay buy pendiente
        buy_level = grid_level - 1
        if buy_level in self.pending_sells:
            pending = self.pending_sells.pop(buy_level)
            self._record_completed_trade(
                buy_order_id=pending["buy_order_id"],
                sell_order_id=order_id,
                buy_price=pending["buy_price"],
                sell_price=price,
                grid_level=buy_level,
            )

    def _record_completed_trade(
        self,
        buy_order_id: str,
        sell_order_id: str,
        buy_price: float,
        sell_price: float,
        grid_level: int
    ) -> None:
        """Registra un ciclo buy-sell completado."""
        # Guardar en DB
        trade_info = self.state.save_completed_trade(
            symbol=self.config.trading.symbol,
            buy_order_id=buy_order_id,
            sell_order_id=sell_order_id,
            buy_price=buy_price,
            sell_price=sell_price,
            quantity=self.quantity_per_order,
            grid_level=grid_level,
        )

        # Actualizar metricas
        self.metrics.record_trade(
            buy_price=buy_price,
            sell_price=sell_price,
            quantity=self.quantity_per_order,
        )

        # Log
        self.trade_logger.log_trade_completed(
            buy_price=buy_price,
            sell_price=sell_price,
            quantity=self.quantity_per_order,
            profit_usdt=trade_info["profit_usdt"],
            profit_pct=trade_info["profit_pct"],
        )

        # Notificar
        if self.config.notifications.notify_on_trade:
            self.telegram.notify_trade_completed(
                buy_price=buy_price,
                sell_price=sell_price,
                quantity=self.quantity_per_order,
                profit_usdt=trade_info["profit_usdt"],
                profit_pct=trade_info["profit_pct"],
            )

    def _handle_canceled_order(self, order_id: str) -> None:
        """Maneja una orden cancelada."""
        logger.warning(f"Orden {order_id} fue cancelada externamente")
        self._remove_order(order_id)

    def _handle_offline_fill(self, order: Dict) -> None:
        """Maneja una orden que fue ejecutada mientras el bot estaba offline."""
        if order["side"] == "buy":
            self._handle_buy_filled(
                order["order_id"],
                order["grid_level"],
                order["price"],
            )
        else:
            self._handle_sell_filled(
                order["order_id"],
                order["grid_level"],
                order["price"],
            )

        self.state.remove_order(order["order_id"])

    def _remove_order(self, order_id: str) -> None:
        """Remueve una orden de la memoria y DB."""
        self.order_map.pop(order_id, None)
        self.state.remove_order(order_id)

    def _check_trailing(self, current_price: float) -> None:
        """Verifica y aplica trailing si es necesario."""
        if not self.config.trailing.enabled:
            return

        needs_adjust, new_range = self.trailing.check_and_adjust(current_price)

        if needs_adjust and new_range:
            logger.info("Aplicando trailing grid...")

            # Cancelar ordenes actuales
            self.exchange.cancel_all_orders(self.config.trading.symbol)
            self.order_map.clear()
            self.state.clear_all_orders()

            # Actualizar rango
            new_lower, new_upper = new_range
            self.trailing.apply_adjustment(new_lower, new_upper)

            # Recalcular grid
            grid_setup = create_grid_setup(
                lower_price=new_lower,
                upper_price=new_upper,
                num_grids=self.config.grid.num_grids,
                total_investment=self.config.trading.total_investment,
                current_price=current_price,
                grid_type=self.config.grid.type,
            )

            self.grid_levels = grid_setup.levels
            self.quantity_per_order = grid_setup.quantity_per_order

            # Colocar nuevas ordenes
            buy_orders, sell_orders = create_initial_orders(
                self.grid_levels,
                current_price,
                self.quantity_per_order,
            )

            for order in buy_orders + sell_orders:
                self._place_order(order)

            # Log
            self.trade_logger.log_bot_event("trailing_applied", {
                "new_lower": new_lower,
                "new_upper": new_upper,
                "current_price": current_price,
            })

    def _update_metrics(self, current_price: float) -> None:
        """Actualiza las metricas del portfolio."""
        btc_balance = self.exchange.get_balance("BTC")
        usdt_balance = self.exchange.get_balance("USDT")

        self.metrics.update_portfolio(
            btc_balance=btc_balance,
            usdt_balance=usdt_balance,
            btc_price=current_price,
        )

    def _save_metrics_snapshot(self, current_price: float) -> None:
        """Guarda un snapshot de metricas en la DB."""
        summary = self.metrics.get_summary()

        self.state.save_metrics_snapshot(
            total_trades=summary["total_trades"],
            total_profit_usdt=summary["total_profit_usdt"],
            total_profit_pct=summary["total_return_pct"],
            win_rate=summary["win_rate"],
            max_drawdown_pct=summary["max_drawdown_pct"],
            btc_balance=self.exchange.get_balance("BTC"),
            usdt_balance=self.exchange.get_balance("USDT"),
            total_value_usdt=summary["current_value"],
            btc_price=current_price,
            active_orders=len(self.order_map),
            is_paused=self.circuit_breaker.is_paused,
            pause_reason=str(self.circuit_breaker.pause_reason) if self.circuit_breaker.pause_reason else None,
        )

    def _log_status(self, current_price: float) -> None:
        """Registra el estado actual."""
        summary = self.metrics.get_summary()

        logger.debug(
            f"Status: ${current_price:,.2f} | "
            f"Orders: {len(self.order_map)} | "
            f"Trades: {summary['total_trades']} | "
            f"Profit: ${summary['total_profit_usdt']:.4f}"
        )

    def _notify_start(self) -> None:
        """Notifica el inicio del bot."""
        config_summary = (
            f"Par: {self.config.trading.symbol}\n"
            f"Inversion: ${self.config.trading.total_investment}\n"
            f"Rango: ${self.config.grid.lower_price:,.0f} - ${self.config.grid.upper_price:,.0f}\n"
            f"Grids: {self.config.grid.num_grids}\n"
            f"Modo: {self.config.mode.upper()}"
        )

        self.telegram.notify_bot_started(config_summary)

        self.trade_logger.log_bot_event("started", {
            "mode": self.config.mode,
            "symbol": self.config.trading.symbol,
            "investment": self.config.trading.total_investment,
        })

    def _shutdown(self) -> None:
        """Apaga el bot de forma segura."""
        logger.info("Apagando bot...")
        self.running = False

        # Detener dashboard y telegram commands
        if self.dashboard:
            self.dashboard.stop()
        self.telegram_commands.stop()

        # Guardar estado final
        self.state.save_state("last_shutdown", datetime.utcnow().isoformat())

        # Mostrar metricas finales
        print_metrics_summary(self.metrics)

        # Notificar
        summary = self.metrics.get_summary()
        self.telegram.notify_bot_stopped(
            f"Trades: {summary['total_trades']}, Profit: ${summary['total_profit_usdt']:.4f}"
        )

        self.trade_logger.log_bot_event("stopped", {
            "total_trades": summary["total_trades"],
            "total_profit_usdt": summary["total_profit_usdt"],
        })

        logger.info("Bot apagado correctamente")
