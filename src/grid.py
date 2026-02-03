"""
Logica de calculo del Grid Trading.
Calcula niveles de precio, cantidades de ordenes y profit esperado.
"""
import logging
from dataclasses import dataclass
from typing import List, Tuple, Optional
from enum import Enum

logger = logging.getLogger(__name__)


class GridType(Enum):
    """Tipos de grid disponibles."""
    ARITHMETIC = "arithmetic"  # Espaciado uniforme en $
    GEOMETRIC = "geometric"    # Espaciado uniforme en %


@dataclass
class GridLevel:
    """Representa un nivel del grid."""
    index: int              # Indice del nivel (0 = mas bajo)
    price: float            # Precio del nivel
    quantity: float         # Cantidad de BTC por orden
    side: Optional[str]     # 'buy', 'sell', o None (nivel actual)

    def __str__(self) -> str:
        return f"Level {self.index}: ${self.price:,.2f} ({self.side or 'current'}) - {self.quantity:.6f} BTC"


@dataclass
class GridSetup:
    """Configuracion completa del grid."""
    levels: List[float]           # Precios de cada nivel
    quantity_per_order: float     # BTC por orden
    step_size: float              # Diferencia entre niveles
    profit_per_cycle: float       # Profit neto por ciclo (%)
    total_orders: int             # Total de ordenes a colocar
    buy_orders_count: int         # Ordenes de compra
    sell_orders_count: int        # Ordenes de venta


def calculate_arithmetic_grid(
    lower_price: float,
    upper_price: float,
    num_grids: int
) -> List[float]:
    """
    Calcula niveles de grid con espaciado aritmetico (uniforme en $).

    El espaciado aritmetico significa que la diferencia en dolares
    entre cada nivel es la misma.

    Ejemplo: Rango $90,000 - $100,000 con 10 grids
    Resultado: [90000, 91111, 92222, 93333, ..., 100000]
    Step: $1,111 entre cada nivel

    Args:
        lower_price: Precio minimo del rango
        upper_price: Precio maximo del rango
        num_grids: Numero de niveles de grid

    Returns:
        Lista de precios de grid ordenados de menor a mayor

    Raises:
        ValueError: Si los parametros son invalidos
    """
    _validate_grid_params(lower_price, upper_price, num_grids)

    step = (upper_price - lower_price) / (num_grids - 1)
    levels = [round(lower_price + (step * i), 2) for i in range(num_grids)]

    logger.debug(
        f"Grid aritmetico creado: {num_grids} niveles, "
        f"step=${step:,.2f}, rango=${lower_price:,.0f}-${upper_price:,.0f}"
    )

    return levels


def calculate_geometric_grid(
    lower_price: float,
    upper_price: float,
    num_grids: int
) -> List[float]:
    """
    Calcula niveles de grid con espaciado geometrico (uniforme en %).

    El espaciado geometrico significa que el porcentaje de cambio
    entre cada nivel es el mismo.

    Ejemplo: Rango $90,000 - $100,000 con 10 grids
    Ratio: 1.0116 (1.16% entre cada nivel)

    Args:
        lower_price: Precio minimo del rango
        upper_price: Precio maximo del rango
        num_grids: Numero de niveles de grid

    Returns:
        Lista de precios de grid ordenados de menor a mayor

    Raises:
        ValueError: Si los parametros son invalidos
    """
    _validate_grid_params(lower_price, upper_price, num_grids)

    ratio = (upper_price / lower_price) ** (1 / (num_grids - 1))
    levels = [round(lower_price * (ratio ** i), 2) for i in range(num_grids)]

    logger.debug(
        f"Grid geometrico creado: {num_grids} niveles, "
        f"ratio={ratio:.4f} ({(ratio - 1) * 100:.2f}%)"
    )

    return levels


def calculate_order_quantity(
    total_investment: float,
    num_grids: int,
    reference_price: float,
    min_notional: float = 5.0
) -> float:
    """
    Calcula la cantidad de BTC por orden.

    Args:
        total_investment: Capital total en USDT
        num_grids: Numero de niveles de grid
        reference_price: Precio de referencia (actual) de BTC
        min_notional: Valor minimo por orden en Binance (default: $5)

    Returns:
        Cantidad de BTC por orden (redondeada a 6 decimales)

    Raises:
        ValueError: Si el capital es insuficiente
    """
    usdt_per_grid = total_investment / num_grids

    if usdt_per_grid < min_notional:
        raise ValueError(
            f"Capital insuficiente. Cada orden seria ${usdt_per_grid:.2f} "
            f"pero Binance requiere minimo ${min_notional}. "
            f"Opciones: reduce num_grids a {int(total_investment / min_notional)} "
            f"o aumenta total_investment a ${min_notional * num_grids:.0f}"
        )

    # Calcular cantidad de BTC
    quantity = usdt_per_grid / reference_price

    # Redondear a 6 decimales (precision de Binance para BTC)
    quantity = round(quantity, 6)

    logger.debug(
        f"Cantidad calculada: {quantity:.6f} BTC por orden "
        f"(${usdt_per_grid:.2f} USDT @ ${reference_price:,.2f})"
    )

    return quantity


def create_grid_setup(
    lower_price: float,
    upper_price: float,
    num_grids: int,
    total_investment: float,
    current_price: float,
    grid_type: str = "arithmetic",
    trading_fee: float = 0.001  # 0.1% fee de Binance
) -> GridSetup:
    """
    Crea la configuracion completa del grid.

    Args:
        lower_price: Precio minimo del rango
        upper_price: Precio maximo del rango
        num_grids: Numero de niveles
        total_investment: Capital total en USDT
        current_price: Precio actual del mercado
        grid_type: "arithmetic" o "geometric"
        trading_fee: Fee por operacion (default: 0.1%)

    Returns:
        GridSetup con toda la configuracion
    """
    # Calcular niveles
    if grid_type == "geometric":
        levels = calculate_geometric_grid(lower_price, upper_price, num_grids)
    else:
        levels = calculate_arithmetic_grid(lower_price, upper_price, num_grids)

    # Calcular cantidad por orden
    quantity = calculate_order_quantity(total_investment, num_grids, current_price)

    # Calcular step size promedio
    step_size = (upper_price - lower_price) / (num_grids - 1)

    # Calcular profit por ciclo
    profit_info = calculate_profit_per_cycle(
        lower_price, upper_price, num_grids, trading_fee
    )

    # Contar ordenes buy/sell basado en precio actual
    buy_count = sum(1 for level in levels if level < current_price)
    sell_count = sum(1 for level in levels if level > current_price)

    return GridSetup(
        levels=levels,
        quantity_per_order=quantity,
        step_size=step_size,
        profit_per_cycle=profit_info["net_profit_pct"],
        total_orders=buy_count + sell_count,
        buy_orders_count=buy_count,
        sell_orders_count=sell_count,
    )


def create_initial_orders(
    grid_levels: List[float],
    current_price: float,
    quantity_per_order: float
) -> Tuple[List[GridLevel], List[GridLevel]]:
    """
    Crea las ordenes iniciales del grid basadas en el precio actual.

    - Niveles debajo del precio actual -> ordenes BUY
    - Niveles arriba del precio actual -> ordenes SELL
    - Nivel igual al precio actual -> se ignora

    Args:
        grid_levels: Lista de precios del grid
        current_price: Precio actual del mercado
        quantity_per_order: Cantidad de BTC por orden

    Returns:
        Tupla de (buy_orders, sell_orders)
    """
    buy_orders = []
    sell_orders = []

    for i, price in enumerate(grid_levels):
        level = GridLevel(
            index=i,
            price=price,
            quantity=quantity_per_order,
            side=None  # Se asignara abajo
        )

        if price < current_price:
            level.side = "buy"
            buy_orders.append(level)
        elif price > current_price:
            level.side = "sell"
            sell_orders.append(level)
        # Si price == current_price, no colocamos orden

    logger.info(
        f"Ordenes iniciales: {len(buy_orders)} BUY, {len(sell_orders)} SELL "
        f"(precio actual: ${current_price:,.2f})"
    )

    return buy_orders, sell_orders


def calculate_profit_per_cycle(
    lower_price: float,
    upper_price: float,
    num_grids: int,
    trading_fee: float = 0.001
) -> dict:
    """
    Calcula el profit esperado por cada ciclo buy-sell.

    Un ciclo es: BUY en nivel N -> SELL en nivel N+1

    Args:
        lower_price: Precio minimo del rango
        upper_price: Precio maximo del rango
        num_grids: Numero de niveles
        trading_fee: Fee por operacion (default: 0.1%)

    Returns:
        Dict con metricas de profit:
        - step_size: Diferencia en $ entre niveles
        - gross_profit_pct: Profit bruto por ciclo (%)
        - fee_cost_pct: Costo de fees por ciclo (%)
        - net_profit_pct: Profit neto por ciclo (%)
        - is_profitable: True si es rentable
        - cycles_to_1pct: Ciclos necesarios para 1% de profit
    """
    step = (upper_price - lower_price) / (num_grids - 1)
    avg_price = (upper_price + lower_price) / 2

    gross_profit_pct = (step / avg_price) * 100
    fee_cost_pct = trading_fee * 2 * 100  # Buy + Sell
    net_profit_pct = gross_profit_pct - fee_cost_pct

    # Ciclos necesarios para 1% de profit total
    cycles_to_1pct = 1 / net_profit_pct if net_profit_pct > 0 else float('inf')

    result = {
        "step_size": round(step, 2),
        "gross_profit_pct": round(gross_profit_pct, 4),
        "fee_cost_pct": round(fee_cost_pct, 4),
        "net_profit_pct": round(net_profit_pct, 4),
        "is_profitable": net_profit_pct > 0,
        "cycles_to_1pct": round(cycles_to_1pct, 1),
    }

    if not result["is_profitable"]:
        logger.warning(
            f"Grid NO es rentable! Profit neto: {net_profit_pct:.4f}%. "
            f"Considera aumentar el rango o reducir el numero de grids."
        )

    return result


def get_inverse_order(
    filled_order: GridLevel,
    grid_levels: List[float],
    quantity: float
) -> Optional[GridLevel]:
    """
    Obtiene la orden inversa despues de que una orden se ejecuta.

    - Si se ejecuto BUY en nivel N -> crear SELL en nivel N+1
    - Si se ejecuto SELL en nivel N -> crear BUY en nivel N-1

    Args:
        filled_order: Orden que fue ejecutada
        grid_levels: Lista de precios del grid
        quantity: Cantidad por orden

    Returns:
        GridLevel con la orden inversa, o None si no hay nivel disponible
    """
    if filled_order.side == "buy":
        # Crear SELL en nivel superior
        next_index = filled_order.index + 1
        if next_index >= len(grid_levels):
            logger.warning(f"No hay nivel superior para SELL despues de BUY en {filled_order.index}")
            return None

        return GridLevel(
            index=next_index,
            price=grid_levels[next_index],
            quantity=quantity,
            side="sell"
        )

    elif filled_order.side == "sell":
        # Crear BUY en nivel inferior
        prev_index = filled_order.index - 1
        if prev_index < 0:
            logger.warning(f"No hay nivel inferior para BUY despues de SELL en {filled_order.index}")
            return None

        return GridLevel(
            index=prev_index,
            price=grid_levels[prev_index],
            quantity=quantity,
            side="buy"
        )

    return None


def calculate_position_value(
    btc_balance: float,
    usdt_balance: float,
    current_price: float
) -> dict:
    """
    Calcula el valor total de la posicion.

    Args:
        btc_balance: Balance en BTC
        usdt_balance: Balance en USDT
        current_price: Precio actual de BTC

    Returns:
        Dict con valores de posicion
    """
    btc_value = btc_balance * current_price
    total_value = btc_value + usdt_balance

    return {
        "btc_balance": btc_balance,
        "usdt_balance": usdt_balance,
        "btc_value_usdt": round(btc_value, 2),
        "total_value_usdt": round(total_value, 2),
        "btc_percentage": round((btc_value / total_value) * 100, 1) if total_value > 0 else 0,
        "usdt_percentage": round((usdt_balance / total_value) * 100, 1) if total_value > 0 else 0,
    }


def is_price_in_range(
    current_price: float,
    lower_price: float,
    upper_price: float
) -> Tuple[bool, str]:
    """
    Verifica si el precio actual esta dentro del rango del grid.

    Args:
        current_price: Precio actual
        lower_price: Limite inferior
        upper_price: Limite superior

    Returns:
        Tupla de (esta_en_rango, estado)
        estado puede ser: "in_range", "below_range", "above_range"
    """
    if current_price < lower_price:
        return False, "below_range"
    elif current_price > upper_price:
        return False, "above_range"
    else:
        return True, "in_range"


def _validate_grid_params(lower_price: float, upper_price: float, num_grids: int) -> None:
    """Valida parametros del grid."""
    if num_grids < 2:
        raise ValueError("num_grids debe ser al menos 2")
    if lower_price <= 0:
        raise ValueError("lower_price debe ser positivo")
    if upper_price <= 0:
        raise ValueError("upper_price debe ser positivo")
    if lower_price >= upper_price:
        raise ValueError("lower_price debe ser menor que upper_price")


def print_grid_summary(setup: GridSetup, current_price: float) -> None:
    """Imprime un resumen visual del grid."""
    print("\n" + "=" * 60)
    print("GRID TRADING - RESUMEN")
    print("=" * 60)

    for level in reversed(setup.levels):
        marker = ""
        if level > current_price:
            marker = " <- SELL"
        elif level < current_price:
            marker = " <- BUY"
        else:
            marker = " <- CURRENT PRICE"

        # Barra visual de precio
        position = (level - setup.levels[0]) / (setup.levels[-1] - setup.levels[0])
        bar = "=" * int(position * 30)

        print(f"${level:>10,.2f} |{bar:<30}|{marker}")

    print("=" * 60)
    print(f"Cantidad por orden: {setup.quantity_per_order:.6f} BTC")
    print(f"Step size:          ${setup.step_size:,.2f}")
    print(f"Profit por ciclo:   {setup.profit_per_cycle:.3f}%")
    print(f"Ordenes totales:    {setup.total_orders} ({setup.buy_orders_count} BUY, {setup.sell_orders_count} SELL)")
    print("=" * 60 + "\n")
