"""
Trailing Grid - Ajusta el rango del grid cuando el precio sale de los limites.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional, Tuple, List
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class TrailingEvent:
    """Evento de trailing registrado."""
    timestamp: datetime
    direction: str  # 'up' o 'down'
    old_lower: float
    old_upper: float
    new_lower: float
    new_upper: float
    trigger_price: float


class TrailingManager:
    """
    Maneja el trailing del grid.

    Cuando el precio sale del rango por un porcentaje definido,
    el grid se mueve en esa direccion para seguir al precio.
    """

    def __init__(
        self,
        enabled: bool = False,
        distance_pct: float = 2.0,
        cooldown_seconds: int = 300
    ):
        """
        Inicializa el TrailingManager.

        Args:
            enabled: Si el trailing esta activado
            distance_pct: Porcentaje de distancia para activar trailing
            cooldown_seconds: Segundos de espera entre ajustes
        """
        self.enabled = enabled
        self.distance_pct = distance_pct
        self.cooldown_seconds = cooldown_seconds

        # Estado actual del rango
        self.lower_price: float = 0
        self.upper_price: float = 0

        # Historial
        self.events: List[TrailingEvent] = []
        self.last_adjustment: Optional[datetime] = None

        logger.info(
            f"TrailingManager inicializado: enabled={enabled}, "
            f"distance={distance_pct}%, cooldown={cooldown_seconds}s"
        )

    def set_range(self, lower_price: float, upper_price: float) -> None:
        """
        Establece el rango actual del grid.

        Args:
            lower_price: Precio minimo del rango
            upper_price: Precio maximo del rango
        """
        self.lower_price = lower_price
        self.upper_price = upper_price
        logger.debug(f"Rango establecido: ${lower_price:,.0f} - ${upper_price:,.0f}")

    def check_and_adjust(
        self,
        current_price: float
    ) -> Tuple[bool, Optional[Tuple[float, float]]]:
        """
        Verifica si es necesario ajustar el rango y retorna el nuevo rango.

        Args:
            current_price: Precio actual del mercado

        Returns:
            Tupla de (necesita_ajuste, (nuevo_lower, nuevo_upper) o None)
        """
        if not self.enabled:
            return False, None

        # Verificar cooldown
        if not self._can_adjust():
            return False, None

        # Calcular distancias
        range_size = self.upper_price - self.lower_price
        distance_above = ((current_price - self.upper_price) / self.upper_price) * 100
        distance_below = ((self.lower_price - current_price) / self.lower_price) * 100

        # Verificar si el precio salio del rango por el porcentaje definido
        if distance_above >= self.distance_pct:
            # Precio subio -> mover grid hacia arriba
            new_range = self._calculate_new_range("up", current_price, range_size)
            return True, new_range

        elif distance_below >= self.distance_pct:
            # Precio bajo -> mover grid hacia abajo
            new_range = self._calculate_new_range("down", current_price, range_size)
            return True, new_range

        return False, None

    def _calculate_new_range(
        self,
        direction: str,
        current_price: float,
        range_size: float
    ) -> Tuple[float, float]:
        """
        Calcula el nuevo rango basado en la direccion.

        El nuevo rango se centra en el precio actual.
        """
        half_range = range_size / 2

        new_lower = round(current_price - half_range, 2)
        new_upper = round(current_price + half_range, 2)

        # Registrar evento
        event = TrailingEvent(
            timestamp=datetime.utcnow(),
            direction=direction,
            old_lower=self.lower_price,
            old_upper=self.upper_price,
            new_lower=new_lower,
            new_upper=new_upper,
            trigger_price=current_price,
        )
        self.events.append(event)
        self.last_adjustment = datetime.utcnow()

        logger.info(
            f"Trailing {direction.upper()}: "
            f"${self.lower_price:,.0f}-${self.upper_price:,.0f} -> "
            f"${new_lower:,.0f}-${new_upper:,.0f} "
            f"(trigger: ${current_price:,.2f})"
        )

        return new_lower, new_upper

    def _can_adjust(self) -> bool:
        """Verifica si ha pasado el cooldown desde el ultimo ajuste."""
        if self.last_adjustment is None:
            return True

        elapsed = (datetime.utcnow() - self.last_adjustment).total_seconds()
        return elapsed >= self.cooldown_seconds

    def apply_adjustment(self, new_lower: float, new_upper: float) -> None:
        """
        Aplica el ajuste al rango.

        Args:
            new_lower: Nuevo precio minimo
            new_upper: Nuevo precio maximo
        """
        self.lower_price = new_lower
        self.upper_price = new_upper

    def get_status(self) -> dict:
        """Retorna el estado actual del trailing."""
        return {
            "enabled": self.enabled,
            "distance_pct": self.distance_pct,
            "cooldown_seconds": self.cooldown_seconds,
            "current_lower": self.lower_price,
            "current_upper": self.upper_price,
            "total_adjustments": len(self.events),
            "last_adjustment": self.last_adjustment.isoformat() if self.last_adjustment else None,
            "can_adjust": self._can_adjust(),
        }

    def get_recent_events(self, limit: int = 10) -> List[dict]:
        """Retorna los eventos recientes de trailing."""
        return [
            {
                "timestamp": e.timestamp.isoformat(),
                "direction": e.direction,
                "old_range": f"${e.old_lower:,.0f}-${e.old_upper:,.0f}",
                "new_range": f"${e.new_lower:,.0f}-${e.new_upper:,.0f}",
                "trigger_price": e.trigger_price,
            }
            for e in self.events[-limit:]
        ]
