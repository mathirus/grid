"""
Sistema de metricas y estadisticas del bot.
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, Optional, List
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class TradeMetrics:
    """Metricas de un trade individual."""
    buy_price: float
    sell_price: float
    quantity: float
    profit_usdt: float
    profit_pct: float
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class PortfolioSnapshot:
    """Snapshot del portfolio en un momento dado."""
    timestamp: datetime
    btc_balance: float
    usdt_balance: float
    btc_price: float
    total_value_usdt: float


class MetricsCollector:
    """
    Recolector de metricas del bot.
    Trackea profit, drawdown, win rate, etc.
    """

    def __init__(self, initial_value: float = 0):
        """
        Inicializa el collector.

        Args:
            initial_value: Valor inicial del portfolio en USDT
        """
        self.initial_value = initial_value
        self.peak_value = initial_value
        self.current_value = initial_value

        # Historial
        self.trades: List[TradeMetrics] = []
        self.portfolio_history: List[PortfolioSnapshot] = []

        # Contadores
        self.total_trades = 0
        self.winning_trades = 0
        self.losing_trades = 0

        # Acumulados
        self.total_profit_usdt = 0.0
        self.total_fees_usdt = 0.0
        self.max_drawdown_pct = 0.0

        # Timestamps
        self.started_at = datetime.utcnow()
        self.last_trade_at: Optional[datetime] = None

    def record_trade(
        self,
        buy_price: float,
        sell_price: float,
        quantity: float,
        fees: float = 0
    ) -> TradeMetrics:
        """
        Registra un trade completado.

        Args:
            buy_price: Precio de compra
            sell_price: Precio de venta
            quantity: Cantidad de BTC
            fees: Fees totales del trade

        Returns:
            TradeMetrics con los datos del trade
        """
        profit_usdt = (sell_price - buy_price) * quantity - fees
        profit_pct = ((sell_price - buy_price) / buy_price) * 100

        trade = TradeMetrics(
            buy_price=buy_price,
            sell_price=sell_price,
            quantity=quantity,
            profit_usdt=profit_usdt,
            profit_pct=profit_pct,
        )

        # Actualizar contadores
        self.trades.append(trade)
        self.total_trades += 1
        self.total_profit_usdt += profit_usdt
        self.total_fees_usdt += fees
        self.last_trade_at = datetime.utcnow()

        if profit_usdt > 0:
            self.winning_trades += 1
        else:
            self.losing_trades += 1

        logger.debug(
            f"Trade registrado: ${profit_usdt:.4f} ({profit_pct:.2f}%) "
            f"| Total: ${self.total_profit_usdt:.4f}"
        )

        return trade

    def update_portfolio(
        self,
        btc_balance: float,
        usdt_balance: float,
        btc_price: float
    ) -> None:
        """
        Actualiza el valor del portfolio y calcula drawdown.

        Args:
            btc_balance: Balance en BTC
            usdt_balance: Balance en USDT
            btc_price: Precio actual de BTC
        """
        total_value = (btc_balance * btc_price) + usdt_balance
        self.current_value = total_value

        # Actualizar peak
        if total_value > self.peak_value:
            self.peak_value = total_value

        # Calcular drawdown actual
        if self.peak_value > 0:
            current_drawdown = ((self.peak_value - total_value) / self.peak_value) * 100
            if current_drawdown > self.max_drawdown_pct:
                self.max_drawdown_pct = current_drawdown

        # Guardar snapshot
        snapshot = PortfolioSnapshot(
            timestamp=datetime.utcnow(),
            btc_balance=btc_balance,
            usdt_balance=usdt_balance,
            btc_price=btc_price,
            total_value_usdt=total_value,
        )
        self.portfolio_history.append(snapshot)

        # Mantener solo ultimas 24 horas de historial en memoria
        cutoff = datetime.utcnow() - timedelta(hours=24)
        self.portfolio_history = [
            s for s in self.portfolio_history
            if s.timestamp >= cutoff
        ]

    def get_win_rate(self) -> float:
        """Retorna el win rate como porcentaje."""
        if self.total_trades == 0:
            return 0.0
        return (self.winning_trades / self.total_trades) * 100

    def get_average_profit(self) -> float:
        """Retorna el profit promedio por trade en USDT."""
        if self.total_trades == 0:
            return 0.0
        return self.total_profit_usdt / self.total_trades

    def get_profit_factor(self) -> float:
        """
        Retorna el profit factor (gross profit / gross loss).
        Un valor > 1 indica rentabilidad.
        """
        gross_profit = sum(t.profit_usdt for t in self.trades if t.profit_usdt > 0)
        gross_loss = abs(sum(t.profit_usdt for t in self.trades if t.profit_usdt < 0))

        if gross_loss == 0:
            return float('inf') if gross_profit > 0 else 0

        return gross_profit / gross_loss

    def get_total_return_pct(self) -> float:
        """Retorna el retorno total como porcentaje."""
        if self.initial_value == 0:
            return 0.0
        return ((self.current_value - self.initial_value) / self.initial_value) * 100

    def get_current_drawdown_pct(self) -> float:
        """Retorna el drawdown actual como porcentaje."""
        if self.peak_value == 0:
            return 0.0
        return ((self.peak_value - self.current_value) / self.peak_value) * 100

    def get_trades_per_day(self) -> float:
        """Retorna el promedio de trades por dia."""
        if self.total_trades == 0:
            return 0.0

        days_running = (datetime.utcnow() - self.started_at).total_seconds() / 86400
        if days_running < 1:
            days_running = 1

        return self.total_trades / days_running

    def get_best_trade(self) -> Optional[TradeMetrics]:
        """Retorna el mejor trade."""
        if not self.trades:
            return None
        return max(self.trades, key=lambda t: t.profit_usdt)

    def get_worst_trade(self) -> Optional[TradeMetrics]:
        """Retorna el peor trade."""
        if not self.trades:
            return None
        return min(self.trades, key=lambda t: t.profit_usdt)

    def get_recent_trades(self, hours: int = 24) -> List[TradeMetrics]:
        """Retorna trades de las ultimas N horas."""
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        return [t for t in self.trades if t.timestamp >= cutoff]

    def get_hourly_profit(self, hours: int = 24) -> List[Dict]:
        """Retorna profit por hora de las ultimas N horas."""
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        recent = [t for t in self.trades if t.timestamp >= cutoff]

        # Agrupar por hora
        hourly = {}
        for trade in recent:
            hour_key = trade.timestamp.strftime("%Y-%m-%d %H:00")
            if hour_key not in hourly:
                hourly[hour_key] = {"trades": 0, "profit_usdt": 0}
            hourly[hour_key]["trades"] += 1
            hourly[hour_key]["profit_usdt"] += trade.profit_usdt

        return [
            {"hour": k, **v}
            for k, v in sorted(hourly.items())
        ]

    def get_summary(self) -> Dict:
        """Retorna un resumen completo de metricas."""
        uptime = datetime.utcnow() - self.started_at
        uptime_hours = uptime.total_seconds() / 3600

        return {
            # General
            "started_at": self.started_at.isoformat(),
            "uptime_hours": round(uptime_hours, 1),
            "last_trade_at": self.last_trade_at.isoformat() if self.last_trade_at else None,

            # Trades
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": round(self.get_win_rate(), 1),
            "trades_per_day": round(self.get_trades_per_day(), 1),

            # Profit
            "total_profit_usdt": round(self.total_profit_usdt, 4),
            "total_return_pct": round(self.get_total_return_pct(), 2),
            "average_profit_usdt": round(self.get_average_profit(), 4),
            "profit_factor": round(self.get_profit_factor(), 2),
            "total_fees_usdt": round(self.total_fees_usdt, 4),

            # Riesgo
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "current_drawdown_pct": round(self.get_current_drawdown_pct(), 2),

            # Portfolio
            "initial_value": round(self.initial_value, 2),
            "current_value": round(self.current_value, 2),
            "peak_value": round(self.peak_value, 2),
        }

    def reset(self) -> None:
        """Reinicia todas las metricas."""
        self.trades.clear()
        self.portfolio_history.clear()
        self.total_trades = 0
        self.winning_trades = 0
        self.losing_trades = 0
        self.total_profit_usdt = 0.0
        self.total_fees_usdt = 0.0
        self.max_drawdown_pct = 0.0
        self.started_at = datetime.utcnow()
        self.last_trade_at = None

        logger.info("Metricas reiniciadas")


def print_metrics_summary(metrics: MetricsCollector) -> None:
    """Imprime un resumen de metricas en consola."""
    summary = metrics.get_summary()

    print("\n" + "=" * 50)
    print("METRICAS DEL BOT")
    print("=" * 50)
    print(f"Uptime:            {summary['uptime_hours']:.1f} horas")
    print(f"Trades totales:    {summary['total_trades']}")
    print(f"Win rate:          {summary['win_rate']}%")
    print(f"Trades/dia:        {summary['trades_per_day']:.1f}")
    print("-" * 50)
    print(f"Profit total:      ${summary['total_profit_usdt']:.4f}")
    print(f"Retorno total:     {summary['total_return_pct']}%")
    print(f"Profit promedio:   ${summary['average_profit_usdt']:.4f}")
    print(f"Profit factor:     {summary['profit_factor']:.2f}")
    print("-" * 50)
    print(f"Max drawdown:      {summary['max_drawdown_pct']}%")
    print(f"Drawdown actual:   {summary['current_drawdown_pct']}%")
    print("-" * 50)
    print(f"Valor inicial:     ${summary['initial_value']:.2f}")
    print(f"Valor actual:      ${summary['current_value']:.2f}")
    print(f"Valor pico:        ${summary['peak_value']:.2f}")
    print("=" * 50 + "\n")
