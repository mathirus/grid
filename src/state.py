"""
Manejo de estado persistente usando MySQL.
Guarda ordenes, trades completados y metricas.
"""
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any
from contextlib import contextmanager

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Float,
    DateTime,
    Boolean,
    Text,
    Index,
    func,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

logger = logging.getLogger(__name__)

Base = declarative_base()


# ==================== MODELOS ====================

class ActiveOrder(Base):
    """Ordenes activas en el exchange."""
    __tablename__ = "active_orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(100), unique=True, nullable=False, index=True)
    symbol = Column(String(20), nullable=False)
    side = Column(String(10), nullable=False)  # 'buy' o 'sell'
    price = Column(Float, nullable=False)
    quantity = Column(Float, nullable=False)
    grid_level = Column(Integer, nullable=False)
    status = Column(String(20), default="open")  # 'open', 'filled', 'canceled'
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Index compuesto para busquedas frecuentes
    __table_args__ = (
        Index("idx_status_symbol", "status", "symbol"),
    )

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side,
            "price": self.price,
            "quantity": self.quantity,
            "grid_level": self.grid_level,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class CompletedTrade(Base):
    """Trades completados (ciclos buy-sell)."""
    __tablename__ = "completed_trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False)
    buy_order_id = Column(String(100), nullable=False)
    sell_order_id = Column(String(100), nullable=False)
    buy_price = Column(Float, nullable=False)
    sell_price = Column(Float, nullable=False)
    quantity = Column(Float, nullable=False)
    profit_usdt = Column(Float, nullable=False)
    profit_pct = Column(Float, nullable=False)
    fees_usdt = Column(Float, default=0)
    grid_level = Column(Integer)
    completed_at = Column(DateTime, default=datetime.utcnow, index=True)

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "buy_order_id": self.buy_order_id,
            "sell_order_id": self.sell_order_id,
            "buy_price": self.buy_price,
            "sell_price": self.sell_price,
            "quantity": self.quantity,
            "profit_usdt": self.profit_usdt,
            "profit_pct": self.profit_pct,
            "fees_usdt": self.fees_usdt,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }


class BotState(Base):
    """Estado general del bot (key-value store)."""
    __tablename__ = "bot_state"

    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MetricsSnapshot(Base):
    """Snapshots periodicos de metricas."""
    __tablename__ = "metrics_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    # Metricas de trading
    total_trades = Column(Integer, default=0)
    total_profit_usdt = Column(Float, default=0)
    total_profit_pct = Column(Float, default=0)
    win_rate = Column(Float, default=0)

    # Metricas de riesgo
    max_drawdown_pct = Column(Float, default=0)
    current_drawdown_pct = Column(Float, default=0)

    # Estado del portfolio
    btc_balance = Column(Float, default=0)
    usdt_balance = Column(Float, default=0)
    total_value_usdt = Column(Float, default=0)
    btc_price = Column(Float, default=0)

    # Estado del bot
    active_orders = Column(Integer, default=0)
    is_paused = Column(Boolean, default=False)
    pause_reason = Column(String(200))

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "total_trades": self.total_trades,
            "total_profit_usdt": self.total_profit_usdt,
            "total_profit_pct": self.total_profit_pct,
            "win_rate": self.win_rate,
            "max_drawdown_pct": self.max_drawdown_pct,
            "btc_balance": self.btc_balance,
            "usdt_balance": self.usdt_balance,
            "total_value_usdt": self.total_value_usdt,
            "active_orders": self.active_orders,
            "is_paused": self.is_paused,
        }


class EventLog(Base):
    """Log de eventos importantes."""
    __tablename__ = "event_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    event_type = Column(String(50), nullable=False, index=True)  # 'order_placed', 'order_filled', 'error', etc
    severity = Column(String(20), default="info")  # 'info', 'warning', 'error'
    message = Column(Text, nullable=False)
    data = Column(Text)  # JSON con datos adicionales

    __table_args__ = (
        Index("idx_type_timestamp", "event_type", "timestamp"),
    )


# ==================== STATE MANAGER ====================

class StateManager:
    """
    Maneja la persistencia del estado del bot en MySQL.
    """

    def __init__(self, connection_string: str):
        """
        Inicializa el StateManager.

        Args:
            connection_string: String de conexion MySQL
                Ejemplo: mysql+pymysql://user:pass@host:port/database
        """
        self.engine = create_engine(
            connection_string,
            pool_size=5,
            pool_recycle=3600,
            echo=False  # Cambiar a True para debug SQL
        )
        self.SessionLocal = sessionmaker(bind=self.engine)

        # Crear tablas si no existen
        self._create_tables()

        logger.info("StateManager inicializado con MySQL")

    def _create_tables(self) -> None:
        """Crea las tablas si no existen."""
        Base.metadata.create_all(self.engine)
        logger.debug("Tablas de base de datos verificadas/creadas")

    @contextmanager
    def get_session(self) -> Session:
        """Context manager para obtener una sesion."""
        session = self.SessionLocal()
        try:
            yield session
            session.commit()
        except Exception as e:
            session.rollback()
            logger.error(f"Error en sesion DB: {e}")
            raise
        finally:
            session.close()

    # ==================== ORDENES ====================

    def save_order(
        self,
        order_id: str,
        symbol: str,
        side: str,
        price: float,
        quantity: float,
        grid_level: int
    ) -> None:
        """Guarda una orden activa."""
        with self.get_session() as session:
            order = ActiveOrder(
                order_id=order_id,
                symbol=symbol,
                side=side,
                price=price,
                quantity=quantity,
                grid_level=grid_level,
                status="open"
            )
            session.merge(order)  # merge permite update si existe
            logger.debug(f"Orden guardada: {order_id}")

    def mark_order_filled(self, order_id: str) -> None:
        """Marca una orden como ejecutada."""
        with self.get_session() as session:
            order = session.query(ActiveOrder).filter_by(order_id=order_id).first()
            if order:
                order.status = "filled"
                logger.debug(f"Orden {order_id} marcada como filled")

    def mark_order_canceled(self, order_id: str) -> None:
        """Marca una orden como cancelada."""
        with self.get_session() as session:
            order = session.query(ActiveOrder).filter_by(order_id=order_id).first()
            if order:
                order.status = "canceled"
                logger.debug(f"Orden {order_id} marcada como canceled")

    def remove_order(self, order_id: str) -> None:
        """Elimina una orden del registro."""
        with self.get_session() as session:
            session.query(ActiveOrder).filter_by(order_id=order_id).delete()
            logger.debug(f"Orden {order_id} eliminada")

    def get_active_orders(self, symbol: Optional[str] = None) -> List[Dict]:
        """Obtiene todas las ordenes activas."""
        with self.get_session() as session:
            query = session.query(ActiveOrder).filter_by(status="open")
            if symbol:
                query = query.filter_by(symbol=symbol)
            orders = query.all()
            return [o.to_dict() for o in orders]

    def get_order_by_id(self, order_id: str) -> Optional[Dict]:
        """Obtiene una orden por su ID."""
        with self.get_session() as session:
            order = session.query(ActiveOrder).filter_by(order_id=order_id).first()
            return order.to_dict() if order else None

    def get_order_by_grid_level(self, grid_level: int, status: str = "open") -> Optional[Dict]:
        """Obtiene una orden por su nivel de grid."""
        with self.get_session() as session:
            order = session.query(ActiveOrder).filter_by(
                grid_level=grid_level,
                status=status
            ).first()
            return order.to_dict() if order else None

    def clear_all_orders(self) -> int:
        """Elimina todas las ordenes. Retorna cantidad eliminada."""
        with self.get_session() as session:
            count = session.query(ActiveOrder).delete()
            logger.warning(f"Eliminadas {count} ordenes de la DB")
            return count

    # ==================== TRADES ====================

    def save_completed_trade(
        self,
        symbol: str,
        buy_order_id: str,
        sell_order_id: str,
        buy_price: float,
        sell_price: float,
        quantity: float,
        grid_level: Optional[int] = None,
        fees_usdt: float = 0
    ) -> Dict:
        """
        Registra un trade completado (ciclo buy-sell).

        Returns:
            Dict con info del trade incluyendo profit
        """
        profit_usdt = (sell_price - buy_price) * quantity - fees_usdt
        profit_pct = ((sell_price - buy_price) / buy_price) * 100

        with self.get_session() as session:
            trade = CompletedTrade(
                symbol=symbol,
                buy_order_id=buy_order_id,
                sell_order_id=sell_order_id,
                buy_price=buy_price,
                sell_price=sell_price,
                quantity=quantity,
                profit_usdt=profit_usdt,
                profit_pct=profit_pct,
                fees_usdt=fees_usdt,
                grid_level=grid_level
            )
            session.add(trade)

        logger.info(
            f"Trade completado: BUY ${buy_price:,.2f} -> SELL ${sell_price:,.2f} "
            f"| Profit: ${profit_usdt:.4f} ({profit_pct:.2f}%)"
        )

        return {
            "buy_price": buy_price,
            "sell_price": sell_price,
            "quantity": quantity,
            "profit_usdt": profit_usdt,
            "profit_pct": profit_pct,
        }

    def get_trades_summary(self, days: Optional[int] = None) -> Dict:
        """
        Obtiene resumen de todos los trades.

        Args:
            days: Si se especifica, solo incluye trades de los ultimos N dias
        """
        with self.get_session() as session:
            query = session.query(CompletedTrade)

            if days:
                since = datetime.utcnow() - timedelta(days=days)
                query = query.filter(CompletedTrade.completed_at >= since)

            trades = query.all()

            if not trades:
                return {
                    "total_trades": 0,
                    "total_profit_usdt": 0,
                    "total_profit_pct": 0,
                    "avg_profit_usdt": 0,
                    "avg_profit_pct": 0,
                    "win_rate": 0,
                    "best_trade_usdt": 0,
                    "worst_trade_usdt": 0,
                }

            profits = [t.profit_usdt for t in trades]
            winning = sum(1 for p in profits if p > 0)

            return {
                "total_trades": len(trades),
                "total_profit_usdt": round(sum(profits), 4),
                "total_profit_pct": round(sum(t.profit_pct for t in trades), 4),
                "avg_profit_usdt": round(sum(profits) / len(profits), 4),
                "avg_profit_pct": round(sum(t.profit_pct for t in trades) / len(trades), 4),
                "win_rate": round((winning / len(trades)) * 100, 1),
                "best_trade_usdt": round(max(profits), 4),
                "worst_trade_usdt": round(min(profits), 4),
            }

    def get_recent_trades(self, limit: int = 10) -> List[Dict]:
        """Obtiene los trades mas recientes."""
        with self.get_session() as session:
            trades = session.query(CompletedTrade)\
                .order_by(CompletedTrade.completed_at.desc())\
                .limit(limit)\
                .all()
            return [t.to_dict() for t in trades]

    def get_daily_profit(self, days: int = 7) -> List[Dict]:
        """Obtiene profit diario de los ultimos N dias."""
        with self.get_session() as session:
            since = datetime.utcnow() - timedelta(days=days)

            results = session.query(
                func.date(CompletedTrade.completed_at).label("date"),
                func.count(CompletedTrade.id).label("trades"),
                func.sum(CompletedTrade.profit_usdt).label("profit_usdt"),
            ).filter(
                CompletedTrade.completed_at >= since
            ).group_by(
                func.date(CompletedTrade.completed_at)
            ).order_by(
                func.date(CompletedTrade.completed_at)
            ).all()

            return [
                {
                    "date": str(r.date),
                    "trades": r.trades,
                    "profit_usdt": round(r.profit_usdt or 0, 4),
                }
                for r in results
            ]

    # ==================== STATE KEY-VALUE ====================

    def save_state(self, key: str, value: str) -> None:
        """Guarda un valor de estado."""
        with self.get_session() as session:
            state = BotState(key=key, value=value)
            session.merge(state)

    def get_state(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """Obtiene un valor de estado."""
        with self.get_session() as session:
            state = session.query(BotState).filter_by(key=key).first()
            return state.value if state else default

    def delete_state(self, key: str) -> None:
        """Elimina un valor de estado."""
        with self.get_session() as session:
            session.query(BotState).filter_by(key=key).delete()

    # ==================== METRICS ====================

    def save_metrics_snapshot(
        self,
        total_trades: int,
        total_profit_usdt: float,
        total_profit_pct: float,
        win_rate: float,
        max_drawdown_pct: float,
        btc_balance: float,
        usdt_balance: float,
        total_value_usdt: float,
        btc_price: float,
        active_orders: int,
        is_paused: bool = False,
        pause_reason: Optional[str] = None
    ) -> None:
        """Guarda un snapshot de metricas."""
        with self.get_session() as session:
            snapshot = MetricsSnapshot(
                total_trades=total_trades,
                total_profit_usdt=total_profit_usdt,
                total_profit_pct=total_profit_pct,
                win_rate=win_rate,
                max_drawdown_pct=max_drawdown_pct,
                btc_balance=btc_balance,
                usdt_balance=usdt_balance,
                total_value_usdt=total_value_usdt,
                btc_price=btc_price,
                active_orders=active_orders,
                is_paused=is_paused,
                pause_reason=pause_reason,
            )
            session.add(snapshot)
            logger.debug("Metrics snapshot guardado")

    def get_latest_metrics(self) -> Optional[Dict]:
        """Obtiene el ultimo snapshot de metricas."""
        with self.get_session() as session:
            snapshot = session.query(MetricsSnapshot)\
                .order_by(MetricsSnapshot.timestamp.desc())\
                .first()
            return snapshot.to_dict() if snapshot else None

    def get_metrics_history(self, hours: int = 24) -> List[Dict]:
        """Obtiene historial de metricas de las ultimas N horas."""
        with self.get_session() as session:
            since = datetime.utcnow() - timedelta(hours=hours)
            snapshots = session.query(MetricsSnapshot)\
                .filter(MetricsSnapshot.timestamp >= since)\
                .order_by(MetricsSnapshot.timestamp)\
                .all()
            return [s.to_dict() for s in snapshots]

    # ==================== EVENT LOGS ====================

    def log_event(
        self,
        event_type: str,
        message: str,
        severity: str = "info",
        data: Optional[str] = None
    ) -> None:
        """Registra un evento en la DB."""
        with self.get_session() as session:
            event = EventLog(
                event_type=event_type,
                severity=severity,
                message=message,
                data=data
            )
            session.add(event)

    def get_recent_events(
        self,
        event_type: Optional[str] = None,
        severity: Optional[str] = None,
        limit: int = 50
    ) -> List[Dict]:
        """Obtiene eventos recientes."""
        with self.get_session() as session:
            query = session.query(EventLog)

            if event_type:
                query = query.filter_by(event_type=event_type)
            if severity:
                query = query.filter_by(severity=severity)

            events = query.order_by(EventLog.timestamp.desc()).limit(limit).all()

            return [
                {
                    "timestamp": e.timestamp.isoformat(),
                    "event_type": e.event_type,
                    "severity": e.severity,
                    "message": e.message,
                    "data": e.data,
                }
                for e in events
            ]

    # ==================== CLEANUP ====================

    def cleanup_old_data(self, days: int = 30) -> Dict[str, int]:
        """
        Limpia datos antiguos.

        Args:
            days: Eliminar datos mas antiguos que N dias

        Returns:
            Dict con cantidad de registros eliminados por tabla
        """
        cutoff = datetime.utcnow() - timedelta(days=days)

        with self.get_session() as session:
            # Limpiar event logs
            events_deleted = session.query(EventLog)\
                .filter(EventLog.timestamp < cutoff)\
                .delete()

            # Limpiar metrics snapshots (mantener menos)
            metrics_cutoff = datetime.utcnow() - timedelta(days=7)
            metrics_deleted = session.query(MetricsSnapshot)\
                .filter(MetricsSnapshot.timestamp < metrics_cutoff)\
                .delete()

            # No eliminar trades completados (son el historial importante)

        result = {
            "events_deleted": events_deleted,
            "metrics_deleted": metrics_deleted,
        }

        logger.info(f"Cleanup completado: {result}")
        return result
