"""
Dashboard web para el Grid Trading Bot.
Provee una interfaz web con metricas en tiempo real via Flask.
"""
import logging
import threading
from datetime import datetime
from typing import Any, Dict, Optional

from flask import Flask, jsonify, render_template

logger = logging.getLogger(__name__)


class Dashboard:
    """
    Dashboard web que corre Flask en un thread daemon separado.
    Accede al GridBot para obtener metricas en tiempo real.
    """

    def __init__(self, bot_ref: Any, host: str = "0.0.0.0", port: int = 5000):
        """
        Inicializa el dashboard.

        Args:
            bot_ref: Referencia al GridBot para acceder a datos
            host: Host donde correr Flask
            port: Puerto donde correr Flask
        """
        self.bot = bot_ref
        self.host = host
        self.port = port
        self._thread: Optional[threading.Thread] = None

        # Crear app Flask
        self.app = Flask(
            __name__,
            template_folder=str(self._get_template_dir()),
        )
        self.app.logger.setLevel(logging.WARNING)

        # Registrar rutas
        self._register_routes()

    def _get_template_dir(self):
        """Retorna la ruta al directorio de templates."""
        from pathlib import Path
        return Path(__file__).parent.parent / "templates"

    def _register_routes(self) -> None:
        """Registra todas las rutas de la API."""

        @self.app.route("/")
        def index():
            return render_template("index.html")

        @self.app.route("/api/status")
        def api_status():
            try:
                current_price = self.bot.exchange.get_current_price(
                    self.bot.config.trading.symbol
                )
            except Exception:
                current_price = 0

            uptime = datetime.utcnow() - self.bot.metrics.started_at
            uptime_str = str(uptime).split(".")[0]

            return jsonify({
                "running": self.bot.running,
                "paused": self.bot.circuit_breaker.is_paused,
                "mode": self.bot.config.mode,
                "symbol": self.bot.config.trading.symbol,
                "current_price": current_price,
                "uptime": uptime_str,
                "active_orders": len(self.bot.order_map),
            })

        @self.app.route("/api/metrics")
        def api_metrics():
            return jsonify(self.bot.metrics.get_summary())

        @self.app.route("/api/trades")
        def api_trades():
            recent = self.bot.metrics.get_recent_trades(24)
            trades = []
            for t in recent[-20:]:
                trades.append({
                    "timestamp": t.timestamp.isoformat(),
                    "buy_price": round(t.buy_price, 2),
                    "sell_price": round(t.sell_price, 2),
                    "quantity": round(t.quantity, 6),
                    "profit_usdt": round(t.profit_usdt, 4),
                    "profit_pct": round(t.profit_pct, 2),
                })
            return jsonify(trades)

        @self.app.route("/api/grid")
        def api_grid():
            try:
                current_price = self.bot.exchange.get_current_price(
                    self.bot.config.trading.symbol
                )
            except Exception:
                current_price = 0

            # Obtener ordenes activas por nivel
            active_levels = {}
            for order_id, info in self.bot.order_map.items():
                level = info["grid_level"]
                active_levels[level] = {
                    "order_id": order_id,
                    "side": info["side"],
                    "price": info["price"],
                }

            levels = []
            for i, price in enumerate(self.bot.grid_levels):
                level_info = {
                    "index": i,
                    "price": round(price, 2),
                    "has_order": i in active_levels,
                }
                if i in active_levels:
                    level_info["side"] = active_levels[i]["side"]
                levels.append(level_info)

            return jsonify({
                "current_price": current_price,
                "lower_price": self.bot.config.grid.lower_price,
                "upper_price": self.bot.config.grid.upper_price,
                "num_grids": self.bot.config.grid.num_grids,
                "levels": levels,
            })

        @self.app.route("/api/hourly")
        def api_hourly():
            return jsonify(self.bot.metrics.get_hourly_profit(24))

        @self.app.route("/api/config")
        def api_config():
            c = self.bot.config
            return jsonify({
                "mode": c.mode,
                "symbol": c.trading.symbol,
                "total_investment": c.trading.total_investment,
                "grid_type": c.grid.type,
                "lower_price": c.grid.lower_price,
                "upper_price": c.grid.upper_price,
                "num_grids": c.grid.num_grids,
                "check_interval": c.bot.check_interval,
                "trailing_enabled": c.trailing.enabled,
                "circuit_breaker_enabled": c.circuit_breaker.enabled,
                "daily_summary": c.notifications.daily_summary,
                "daily_summary_hour": c.notifications.daily_summary_hour,
            })

    def start(self) -> None:
        """Inicia el dashboard en un thread daemon."""
        self._thread = threading.Thread(
            target=self._run_flask,
            daemon=True,
            name="dashboard-thread",
        )
        self._thread.start()
        logger.info(f"Dashboard iniciado en http://{self.host}:{self.port}")

    def _run_flask(self) -> None:
        """Ejecuta el servidor Flask."""
        # Deshabilitar logs de werkzeug
        log = logging.getLogger("werkzeug")
        log.setLevel(logging.WARNING)

        self.app.run(
            host=self.host,
            port=self.port,
            debug=False,
            use_reloader=False,
        )

    def stop(self) -> None:
        """Detiene el dashboard."""
        logger.info("Dashboard detenido")
