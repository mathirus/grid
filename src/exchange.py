"""
Wrapper para interactuar con Binance via CCXT.
Maneja conexion, ordenes, rate limits y reconexion automatica.
"""
import ccxt
import time
import logging
from typing import Optional, Dict, List, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

logger = logging.getLogger(__name__)


class OrderStatus(Enum):
    """Estados posibles de una orden."""
    OPEN = "open"
    FILLED = "filled"
    PARTIALLY_FILLED = "partial"
    CANCELED = "canceled"
    EXPIRED = "expired"
    NOT_FOUND = "not_found"
    ERROR = "error"


@dataclass
class OrderResult:
    """Resultado de una operacion de orden."""
    success: bool
    order_id: Optional[str] = None
    symbol: Optional[str] = None
    side: Optional[str] = None
    price: Optional[float] = None
    quantity: Optional[float] = None
    status: Optional[str] = None
    filled: Optional[float] = None
    timestamp: Optional[int] = None
    error: Optional[str] = None
    raw_response: Optional[Dict] = None


@dataclass
class BalanceInfo:
    """Informacion de balance."""
    currency: str
    free: float
    used: float
    total: float


@dataclass
class PriceHistory:
    """Historial de precios para calcular volatilidad."""
    prices: List[float] = field(default_factory=list)
    timestamps: List[datetime] = field(default_factory=list)
    max_size: int = 60  # Mantener 60 datos (1 hora si es cada minuto)

    def add(self, price: float) -> None:
        """Agrega un precio al historial."""
        self.prices.append(price)
        self.timestamps.append(datetime.now())

        # Mantener solo max_size elementos
        if len(self.prices) > self.max_size:
            self.prices.pop(0)
            self.timestamps.pop(0)

    def get_volatility_1h(self) -> Optional[float]:
        """Calcula la volatilidad en la ultima hora."""
        if len(self.prices) < 2:
            return None

        # Filtrar precios de la ultima hora
        one_hour_ago = datetime.now() - timedelta(hours=1)
        recent_prices = [
            p for p, t in zip(self.prices, self.timestamps)
            if t >= one_hour_ago
        ]

        if len(recent_prices) < 2:
            return None

        min_price = min(recent_prices)
        max_price = max(recent_prices)

        volatility = ((max_price - min_price) / min_price) * 100
        return round(volatility, 2)


class BinanceExchange:
    """
    Wrapper para Binance exchange con manejo de errores,
    rate limits y reconexion automatica.
    """

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        testnet: bool = False,
        paper_trading: bool = False
    ):
        """
        Inicializa la conexion con Binance.

        Args:
            api_key: API Key de Binance
            api_secret: API Secret de Binance
            testnet: True para usar Binance Testnet
            paper_trading: True para modo paper (simular sin ejecutar)
        """
        self.testnet = testnet
        self.paper_trading = paper_trading
        self.api_key = api_key
        self.api_secret = api_secret

        # Estado
        self.connected = False
        self.last_price: Optional[float] = None
        self.price_history = PriceHistory()

        # Paper trading state
        self._paper_orders: Dict[str, Dict] = {}
        self._paper_order_counter = 0
        self._paper_balance = {"USDT": 1000.0, "BTC": 0.0}

        # Inicializar exchange
        self._init_exchange()

    def _init_exchange(self) -> None:
        """Inicializa la conexion con el exchange."""
        try:
            self.exchange = ccxt.binance({
                "apiKey": self.api_key,
                "secret": self.api_secret,
                "enableRateLimit": True,  # CCXT maneja rate limits automaticamente
                "options": {
                    "defaultType": "spot",
                    "adjustForTimeDifference": True,
                    "recvWindow": 60000,
                }
            })

            if self.testnet:
                self.exchange.set_sandbox_mode(True)
                logger.info("Modo TESTNET activado")

            if self.paper_trading:
                logger.info("Modo PAPER TRADING activado (simulacion)")
            else:
                # Verificar conexion solo si no es paper trading
                self._verify_connection()

            self.connected = True

        except Exception as e:
            logger.error(f"Error inicializando exchange: {e}")
            raise

    def _verify_connection(self) -> None:
        """Verifica que las credenciales sean validas."""
        try:
            self.exchange.fetch_balance()
            logger.info("Conexion con Binance verificada exitosamente")
        except ccxt.AuthenticationError as e:
            raise ValueError(f"Error de autenticacion: API keys invalidas. {e}")
        except ccxt.NetworkError as e:
            raise ConnectionError(f"Error de red conectando a Binance: {e}")
        except Exception as e:
            raise RuntimeError(f"Error verificando conexion: {e}")

    def reconnect(self) -> bool:
        """Intenta reconectar al exchange."""
        logger.info("Intentando reconectar...")
        try:
            self._init_exchange()
            return True
        except Exception as e:
            logger.error(f"Error reconectando: {e}")
            return False

    # ==================== PRECIOS ====================

    def get_current_price(self, symbol: str = "BTC/USDT") -> float:
        """
        Obtiene el precio actual del par.

        Args:
            symbol: Par de trading (default: BTC/USDT)

        Returns:
            Precio actual
        """
        try:
            ticker = self.exchange.fetch_ticker(symbol)
            price = ticker["last"]

            # Guardar en historial
            self.last_price = price
            self.price_history.add(price)

            logger.debug(f"Precio actual {symbol}: ${price:,.2f}")
            return price

        except ccxt.NetworkError as e:
            logger.error(f"Error de red obteniendo precio: {e}")
            if self.last_price:
                logger.warning(f"Usando ultimo precio conocido: ${self.last_price:,.2f}")
                return self.last_price
            raise
        except Exception as e:
            logger.error(f"Error obteniendo precio: {e}")
            raise

    def get_volatility_1h(self) -> Optional[float]:
        """Retorna la volatilidad calculada de la ultima hora."""
        return self.price_history.get_volatility_1h()

    # ==================== BALANCE ====================

    def get_balance(self, currency: str = "USDT") -> float:
        """
        Obtiene el balance disponible de una moneda.

        Args:
            currency: Moneda (default: USDT)

        Returns:
            Balance disponible (free)
        """
        if self.paper_trading:
            return self._paper_balance.get(currency, 0.0)

        try:
            balance = self.exchange.fetch_balance()
            free = balance["free"].get(currency, 0)
            logger.debug(f"Balance {currency}: {free}")
            return free

        except Exception as e:
            logger.error(f"Error obteniendo balance: {e}")
            raise

    def get_all_balances(self) -> Dict[str, BalanceInfo]:
        """
        Obtiene todos los balances no-cero.

        Returns:
            Dict con balances por moneda
        """
        if self.paper_trading:
            return {
                curr: BalanceInfo(
                    currency=curr,
                    free=amount,
                    used=0,
                    total=amount
                )
                for curr, amount in self._paper_balance.items()
                if amount > 0
            }

        try:
            balance = self.exchange.fetch_balance()
            result = {}

            for currency, data in balance.items():
                if isinstance(data, dict) and data.get("total", 0) > 0:
                    result[currency] = BalanceInfo(
                        currency=currency,
                        free=data.get("free", 0),
                        used=data.get("used", 0),
                        total=data.get("total", 0)
                    )

            return result

        except Exception as e:
            logger.error(f"Error obteniendo balances: {e}")
            raise

    # ==================== ORDENES ====================

    def place_limit_order(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: float
    ) -> OrderResult:
        """
        Coloca una orden limit.

        Args:
            symbol: Par de trading (ej: 'BTC/USDT')
            side: 'buy' o 'sell'
            price: Precio de la orden
            quantity: Cantidad a comprar/vender

        Returns:
            OrderResult con detalles de la orden
        """
        # Paper trading
        if self.paper_trading:
            return self._paper_place_order(symbol, side, price, quantity)

        try:
            order = self.exchange.create_limit_order(
                symbol=symbol,
                side=side,
                amount=quantity,
                price=price
            )

            result = OrderResult(
                success=True,
                order_id=order["id"],
                symbol=symbol,
                side=side,
                price=price,
                quantity=quantity,
                status=order["status"],
                filled=order.get("filled", 0),
                timestamp=order.get("timestamp"),
                raw_response=order
            )

            logger.info(
                f"Orden {side.upper()} colocada: {quantity:.6f} {symbol.split('/')[0]} "
                f"@ ${price:,.2f} (ID: {order['id']})"
            )

            return result

        except ccxt.InsufficientFunds as e:
            logger.error(f"Fondos insuficientes para orden {side}: {e}")
            return OrderResult(success=False, error=f"Fondos insuficientes: {e}")

        except ccxt.InvalidOrder as e:
            logger.error(f"Orden invalida: {e}")
            return OrderResult(success=False, error=f"Orden invalida: {e}")

        except ccxt.RateLimitExceeded:
            logger.warning("Rate limit alcanzado, esperando 60s...")
            time.sleep(60)
            return self.place_limit_order(symbol, side, price, quantity)

        except ccxt.NetworkError as e:
            logger.error(f"Error de red colocando orden: {e}")
            return OrderResult(success=False, error=f"Error de red: {e}")

        except Exception as e:
            logger.error(f"Error colocando orden: {e}")
            return OrderResult(success=False, error=str(e))

    def cancel_order(self, order_id: str, symbol: str) -> bool:
        """
        Cancela una orden.

        Args:
            order_id: ID de la orden
            symbol: Par de trading

        Returns:
            True si se cancelo exitosamente
        """
        if self.paper_trading:
            return self._paper_cancel_order(order_id)

        try:
            self.exchange.cancel_order(order_id, symbol)
            logger.info(f"Orden {order_id} cancelada")
            return True

        except ccxt.OrderNotFound:
            logger.warning(f"Orden {order_id} no encontrada (posiblemente ya ejecutada)")
            return False

        except Exception as e:
            logger.error(f"Error cancelando orden {order_id}: {e}")
            return False

    def get_order_status(self, order_id: str, symbol: str) -> OrderStatus:
        """
        Obtiene el estado de una orden.

        Args:
            order_id: ID de la orden
            symbol: Par de trading

        Returns:
            OrderStatus enum
        """
        if self.paper_trading:
            return self._paper_get_order_status(order_id)

        try:
            order = self.exchange.fetch_order(order_id, symbol)

            if order["status"] == "closed":
                return OrderStatus.FILLED
            elif order["status"] == "open":
                if order.get("filled", 0) > 0:
                    return OrderStatus.PARTIALLY_FILLED
                return OrderStatus.OPEN
            elif order["status"] == "canceled":
                return OrderStatus.CANCELED
            elif order["status"] == "expired":
                return OrderStatus.EXPIRED
            else:
                logger.warning(f"Estado desconocido de orden: {order['status']}")
                return OrderStatus.ERROR

        except ccxt.OrderNotFound:
            return OrderStatus.NOT_FOUND

        except Exception as e:
            logger.error(f"Error obteniendo estado de orden {order_id}: {e}")
            return OrderStatus.ERROR

    def get_order_details(self, order_id: str, symbol: str) -> Optional[Dict]:
        """
        Obtiene los detalles completos de una orden.

        Args:
            order_id: ID de la orden
            symbol: Par de trading

        Returns:
            Dict con detalles o None si no se encuentra
        """
        if self.paper_trading:
            return self._paper_orders.get(order_id)

        try:
            return self.exchange.fetch_order(order_id, symbol)
        except ccxt.OrderNotFound:
            return None
        except Exception as e:
            logger.error(f"Error obteniendo detalles de orden: {e}")
            return None

    def get_open_orders(self, symbol: str) -> List[Dict]:
        """
        Obtiene todas las ordenes abiertas para un par.

        Args:
            symbol: Par de trading

        Returns:
            Lista de ordenes abiertas
        """
        if self.paper_trading:
            return [
                o for o in self._paper_orders.values()
                if o.get("status") == "open"
            ]

        try:
            return self.exchange.fetch_open_orders(symbol)
        except Exception as e:
            logger.error(f"Error obteniendo ordenes abiertas: {e}")
            return []

    def cancel_all_orders(self, symbol: str) -> int:
        """
        Cancela todas las ordenes abiertas.

        Args:
            symbol: Par de trading

        Returns:
            Cantidad de ordenes canceladas
        """
        open_orders = self.get_open_orders(symbol)
        cancelled = 0

        for order in open_orders:
            if self.cancel_order(order["id"], symbol):
                cancelled += 1

        logger.info(f"Canceladas {cancelled} ordenes")
        return cancelled

    # ==================== MARKET INFO ====================

    def get_min_notional(self, symbol: str = "BTC/USDT") -> float:
        """
        Obtiene el valor minimo de orden para el par.

        Args:
            symbol: Par de trading

        Returns:
            Valor minimo en USDT
        """
        try:
            markets = self.exchange.load_markets()
            if symbol in markets:
                limits = markets[symbol].get("limits", {})
                cost = limits.get("cost", {})
                return cost.get("min", 5.0)
            return 5.0
        except Exception:
            return 5.0  # Default seguro

    def get_price_precision(self, symbol: str = "BTC/USDT") -> int:
        """Obtiene la precision de precio para el par."""
        try:
            markets = self.exchange.load_markets()
            if symbol in markets:
                return markets[symbol].get("precision", {}).get("price", 2)
            return 2
        except Exception:
            return 2

    def get_quantity_precision(self, symbol: str = "BTC/USDT") -> int:
        """Obtiene la precision de cantidad para el par."""
        try:
            markets = self.exchange.load_markets()
            if symbol in markets:
                return markets[symbol].get("precision", {}).get("amount", 6)
            return 6
        except Exception:
            return 6

    # ==================== HISTORICAL DATA ====================

    def get_klines(
        self,
        symbol: str = "BTC/USDT",
        timeframe: str = "1h",
        limit: int = 100
    ) -> List[Dict]:
        """
        Obtiene datos historicos (klines/candlesticks).

        Args:
            symbol: Par de trading
            timeframe: Intervalo ('1m', '5m', '1h', '1d', etc)
            limit: Cantidad de velas

        Returns:
            Lista de klines con formato:
            [timestamp, open, high, low, close, volume]
        """
        try:
            ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            return [
                {
                    "timestamp": candle[0],
                    "open": candle[1],
                    "high": candle[2],
                    "low": candle[3],
                    "close": candle[4],
                    "volume": candle[5],
                }
                for candle in ohlcv
            ]
        except Exception as e:
            logger.error(f"Error obteniendo klines: {e}")
            return []

    # ==================== PAPER TRADING ====================

    def _paper_place_order(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: float
    ) -> OrderResult:
        """Simula colocar una orden en paper trading."""
        self._paper_order_counter += 1
        order_id = f"PAPER_{self._paper_order_counter}"

        order = {
            "id": order_id,
            "symbol": symbol,
            "side": side,
            "price": price,
            "quantity": quantity,
            "status": "open",
            "filled": 0,
            "timestamp": int(time.time() * 1000),
        }

        self._paper_orders[order_id] = order

        logger.info(
            f"[PAPER] Orden {side.upper()} colocada: {quantity:.6f} @ ${price:,.2f} (ID: {order_id})"
        )

        return OrderResult(
            success=True,
            order_id=order_id,
            symbol=symbol,
            side=side,
            price=price,
            quantity=quantity,
            status="open",
            filled=0,
            timestamp=order["timestamp"],
        )

    def _paper_cancel_order(self, order_id: str) -> bool:
        """Simula cancelar una orden en paper trading."""
        if order_id in self._paper_orders:
            self._paper_orders[order_id]["status"] = "canceled"
            logger.info(f"[PAPER] Orden {order_id} cancelada")
            return True
        return False

    def _paper_get_order_status(self, order_id: str) -> OrderStatus:
        """Obtiene estado de orden en paper trading."""
        order = self._paper_orders.get(order_id)
        if not order:
            return OrderStatus.NOT_FOUND

        status = order.get("status", "")
        if status == "open":
            return OrderStatus.OPEN
        elif status == "filled":
            return OrderStatus.FILLED
        elif status == "canceled":
            return OrderStatus.CANCELED
        return OrderStatus.ERROR

    def paper_check_fills(self, current_price: float) -> List[str]:
        """
        En paper trading, verifica si alguna orden deberia ejecutarse.

        Args:
            current_price: Precio actual del mercado

        Returns:
            Lista de order_ids que se ejecutaron
        """
        if not self.paper_trading:
            return []

        filled_orders = []

        for order_id, order in self._paper_orders.items():
            if order["status"] != "open":
                continue

            should_fill = False

            if order["side"] == "buy" and current_price <= order["price"]:
                should_fill = True
            elif order["side"] == "sell" and current_price >= order["price"]:
                should_fill = True

            if should_fill:
                order["status"] = "filled"
                order["filled"] = order["quantity"]

                # Actualizar balance simulado
                if order["side"] == "buy":
                    cost = order["price"] * order["quantity"]
                    self._paper_balance["USDT"] -= cost
                    self._paper_balance["BTC"] += order["quantity"]
                else:
                    revenue = order["price"] * order["quantity"]
                    self._paper_balance["USDT"] += revenue
                    self._paper_balance["BTC"] -= order["quantity"]

                filled_orders.append(order_id)
                logger.info(
                    f"[PAPER] Orden {order_id} ejecutada: {order['side'].upper()} "
                    f"{order['quantity']:.6f} @ ${order['price']:,.2f}"
                )

        return filled_orders

    def paper_set_initial_balance(self, usdt: float, btc: float = 0.0) -> None:
        """Configura el balance inicial para paper trading."""
        self._paper_balance = {"USDT": usdt, "BTC": btc}
        logger.info(f"[PAPER] Balance inicial: {usdt} USDT, {btc} BTC")
