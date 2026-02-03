"""
Circuit Breaker - Pausa el bot en condiciones de mercado extremas.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Tuple
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class PauseReason(Enum):
    """Razones por las que el circuit breaker puede pausar el bot."""
    HIGH_VOLATILITY = "high_volatility"
    MAX_DAILY_LOSS = "max_daily_loss"
    API_ERROR = "api_error"
    MANUAL = "manual"
    UNKNOWN = "unknown"


@dataclass
class PauseEvent:
    """Evento de pausa registrado."""
    timestamp: datetime
    reason: PauseReason
    details: str
    volatility: Optional[float] = None
    daily_loss: Optional[float] = None


@dataclass
class ResumeEvent:
    """Evento de reactivacion registrado."""
    timestamp: datetime
    pause_duration_minutes: float
    auto_resumed: bool


class CircuitBreaker:
    """
    Circuit Breaker para proteger el bot en condiciones extremas.

    Pausa el bot automaticamente cuando:
    - La volatilidad supera un umbral
    - La perdida diaria supera un limite
    - Hay errores repetidos de API
    """

    def __init__(
        self,
        enabled: bool = True,
        volatility_threshold: float = 10.0,
        cooldown_minutes: int = 60,
        max_daily_loss_pct: float = 5.0,
        max_api_errors: int = 5
    ):
        """
        Inicializa el CircuitBreaker.

        Args:
            enabled: Si el circuit breaker esta activado
            volatility_threshold: % de volatilidad para activar pausa
            cooldown_minutes: Minutos de espera antes de reactivar
            max_daily_loss_pct: % de perdida diaria maxima
            max_api_errors: Cantidad de errores API consecutivos para pausar
        """
        self.enabled = enabled
        self.volatility_threshold = volatility_threshold
        self.cooldown_minutes = cooldown_minutes
        self.max_daily_loss_pct = max_daily_loss_pct
        self.max_api_errors = max_api_errors

        # Estado
        self.is_paused = False
        self.pause_reason: Optional[PauseReason] = None
        self.paused_at: Optional[datetime] = None

        # Contadores
        self.api_error_count = 0
        self.daily_loss_pct = 0.0

        # Historial
        self.pause_events: List[PauseEvent] = []
        self.resume_events: List[ResumeEvent] = []

        logger.info(
            f"CircuitBreaker inicializado: enabled={enabled}, "
            f"volatility_threshold={volatility_threshold}%, "
            f"cooldown={cooldown_minutes}min"
        )

    def check(
        self,
        volatility: Optional[float] = None,
        daily_loss_pct: Optional[float] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Verifica las condiciones y decide si pausar el bot.

        Args:
            volatility: Volatilidad actual (% cambio en 1 hora)
            daily_loss_pct: Perdida diaria actual (%)

        Returns:
            Tupla de (debe_pausar, razon)
        """
        if not self.enabled:
            return False, None

        # Si ya esta pausado, verificar si puede reactivar
        if self.is_paused:
            if self._should_resume():
                self._resume(auto_resumed=True)
            return self.is_paused, str(self.pause_reason.value) if self.pause_reason else None

        # Verificar volatilidad
        if volatility is not None and volatility >= self.volatility_threshold:
            self._pause(
                PauseReason.HIGH_VOLATILITY,
                f"Volatilidad {volatility:.1f}% >= umbral {self.volatility_threshold}%",
                volatility=volatility
            )
            return True, PauseReason.HIGH_VOLATILITY.value

        # Verificar perdida diaria
        if daily_loss_pct is not None:
            self.daily_loss_pct = daily_loss_pct
            if daily_loss_pct >= self.max_daily_loss_pct:
                self._pause(
                    PauseReason.MAX_DAILY_LOSS,
                    f"Perdida diaria {daily_loss_pct:.1f}% >= limite {self.max_daily_loss_pct}%",
                    daily_loss=daily_loss_pct
                )
                return True, PauseReason.MAX_DAILY_LOSS.value

        return False, None

    def record_api_error(self) -> bool:
        """
        Registra un error de API.

        Returns:
            True si se debe pausar por errores excesivos
        """
        self.api_error_count += 1

        if self.api_error_count >= self.max_api_errors:
            self._pause(
                PauseReason.API_ERROR,
                f"{self.api_error_count} errores de API consecutivos"
            )
            return True

        return False

    def reset_api_errors(self) -> None:
        """Reinicia el contador de errores de API."""
        self.api_error_count = 0

    def manual_pause(self, reason: str = "Pausa manual") -> None:
        """Pausa el bot manualmente."""
        self._pause(PauseReason.MANUAL, reason)

    def manual_resume(self) -> bool:
        """
        Reactiva el bot manualmente.

        Returns:
            True si se reactivo exitosamente
        """
        if not self.is_paused:
            return False

        self._resume(auto_resumed=False)
        return True

    def _pause(
        self,
        reason: PauseReason,
        details: str,
        volatility: Optional[float] = None,
        daily_loss: Optional[float] = None
    ) -> None:
        """Pausa el bot."""
        self.is_paused = True
        self.pause_reason = reason
        self.paused_at = datetime.utcnow()

        event = PauseEvent(
            timestamp=datetime.utcnow(),
            reason=reason,
            details=details,
            volatility=volatility,
            daily_loss=daily_loss,
        )
        self.pause_events.append(event)

        logger.warning(f"CIRCUIT BREAKER ACTIVADO: {reason.value} - {details}")

    def _resume(self, auto_resumed: bool) -> None:
        """Reactiva el bot."""
        if not self.is_paused or self.paused_at is None:
            return

        pause_duration = (datetime.utcnow() - self.paused_at).total_seconds() / 60

        event = ResumeEvent(
            timestamp=datetime.utcnow(),
            pause_duration_minutes=pause_duration,
            auto_resumed=auto_resumed,
        )
        self.resume_events.append(event)

        logger.info(
            f"CIRCUIT BREAKER DESACTIVADO: "
            f"Pausa de {pause_duration:.1f} minutos "
            f"({'auto' if auto_resumed else 'manual'})"
        )

        self.is_paused = False
        self.pause_reason = None
        self.paused_at = None
        self.api_error_count = 0

    def _should_resume(self) -> bool:
        """Verifica si se deberia reactivar automaticamente."""
        if not self.is_paused or self.paused_at is None:
            return False

        elapsed_minutes = (datetime.utcnow() - self.paused_at).total_seconds() / 60
        return elapsed_minutes >= self.cooldown_minutes

    def get_status(self) -> dict:
        """Retorna el estado actual del circuit breaker."""
        remaining_cooldown = 0
        if self.is_paused and self.paused_at:
            elapsed = (datetime.utcnow() - self.paused_at).total_seconds() / 60
            remaining_cooldown = max(0, self.cooldown_minutes - elapsed)

        return {
            "enabled": self.enabled,
            "is_paused": self.is_paused,
            "pause_reason": self.pause_reason.value if self.pause_reason else None,
            "paused_at": self.paused_at.isoformat() if self.paused_at else None,
            "remaining_cooldown_minutes": round(remaining_cooldown, 1),
            "api_error_count": self.api_error_count,
            "daily_loss_pct": self.daily_loss_pct,
            "total_pauses": len(self.pause_events),
            "volatility_threshold": self.volatility_threshold,
            "max_daily_loss_pct": self.max_daily_loss_pct,
        }

    def get_pause_history(self, limit: int = 10) -> List[dict]:
        """Retorna el historial de pausas."""
        return [
            {
                "timestamp": e.timestamp.isoformat(),
                "reason": e.reason.value,
                "details": e.details,
                "volatility": e.volatility,
                "daily_loss": e.daily_loss,
            }
            for e in self.pause_events[-limit:]
        ]

    def reset_daily_loss(self) -> None:
        """Reinicia el contador de perdida diaria (llamar a medianoche)."""
        self.daily_loss_pct = 0.0
        logger.debug("Perdida diaria reiniciada")
