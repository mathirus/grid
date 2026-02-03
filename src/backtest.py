"""
Backtesting para Grid Trading.
Simula la estrategia con datos historicos.
"""
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field

import ccxt
import pandas as pd

from .grid import (
    calculate_arithmetic_grid,
    calculate_geometric_grid,
    calculate_order_quantity,
)

logger = logging.getLogger(__name__)


@dataclass
class BacktestTrade:
    """Un trade en el backtest."""
    timestamp: datetime
    side: str
    price: float
    quantity: float
    grid_level: int


@dataclass
class BacktestResult:
    """Resultado del backtest."""
    # Parametros
    symbol: str
    start_date: datetime
    end_date: datetime
    initial_capital: float
    lower_price: float
    upper_price: float
    num_grids: int

    # Resultados
    final_value: float = 0
    total_return_pct: float = 0
    total_trades: int = 0
    total_profit_usdt: float = 0
    avg_profit_per_trade: float = 0
    win_rate: float = 0
    max_drawdown_pct: float = 0

    # Comparacion
    buy_hold_return_pct: float = 0

    # Detalle
    trades: List[BacktestTrade] = field(default_factory=list)
    equity_curve: List[Tuple[datetime, float]] = field(default_factory=list)


class GridBacktester:
    """
    Backtester para estrategia de Grid Trading.
    """

    def __init__(self, exchange_id: str = "binance"):
        """
        Inicializa el backtester.

        Args:
            exchange_id: ID del exchange para obtener datos (default: binance)
        """
        self.exchange = getattr(ccxt, exchange_id)({
            "enableRateLimit": True,
        })

    def fetch_historical_data(
        self,
        symbol: str = "BTC/USDT",
        timeframe: str = "1h",
        days: int = 30
    ) -> pd.DataFrame:
        """
        Obtiene datos historicos.

        Args:
            symbol: Par de trading
            timeframe: Intervalo de tiempo
            days: Cantidad de dias de datos

        Returns:
            DataFrame con OHLCV
        """
        logger.info(f"Descargando {days} dias de datos para {symbol}...")

        since = int((datetime.utcnow() - timedelta(days=days)).timestamp() * 1000)
        ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)

        df = pd.DataFrame(
            ohlcv,
            columns=["timestamp", "open", "high", "low", "close", "volume"]
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        df.set_index("timestamp", inplace=True)

        logger.info(f"Descargados {len(df)} registros")
        return df

    def run_backtest(
        self,
        symbol: str = "BTC/USDT",
        initial_capital: float = 200,
        lower_price: float = 90000,
        upper_price: float = 100000,
        num_grids: int = 10,
        grid_type: str = "arithmetic",
        days: int = 30,
        trading_fee: float = 0.001
    ) -> BacktestResult:
        """
        Ejecuta el backtest.

        Args:
            symbol: Par de trading
            initial_capital: Capital inicial en USDT
            lower_price: Precio minimo del grid
            upper_price: Precio maximo del grid
            num_grids: Numero de niveles
            grid_type: "arithmetic" o "geometric"
            days: Dias de datos historicos
            trading_fee: Fee por trade (0.001 = 0.1%)

        Returns:
            BacktestResult con los resultados
        """
        # Obtener datos
        df = self.fetch_historical_data(symbol, "1h", days)

        if df.empty:
            raise ValueError("No se pudieron obtener datos historicos")

        # Calcular grid
        if grid_type == "geometric":
            grid_levels = calculate_geometric_grid(lower_price, upper_price, num_grids)
        else:
            grid_levels = calculate_arithmetic_grid(lower_price, upper_price, num_grids)

        # Calcular cantidad por orden
        initial_price = df["close"].iloc[0]
        quantity_per_order = calculate_order_quantity(
            initial_capital, num_grids, initial_price
        )

        # Estado inicial
        usdt_balance = initial_capital / 2  # Mitad en USDT
        btc_balance = (initial_capital / 2) / initial_price  # Mitad en BTC

        # Ordenes activas: {grid_level: {"side": "buy"|"sell", "price": float}}
        active_orders: Dict[int, Dict] = {}

        # Colocar ordenes iniciales
        for i, level_price in enumerate(grid_levels):
            if level_price < initial_price:
                active_orders[i] = {"side": "buy", "price": level_price}
            elif level_price > initial_price:
                active_orders[i] = {"side": "sell", "price": level_price}

        # Tracking
        trades: List[BacktestTrade] = []
        equity_curve: List[Tuple[datetime, float]] = []
        completed_cycles = []  # [{buy_price, sell_price, profit}]
        pending_buys: Dict[int, float] = {}  # grid_level -> buy_price

        peak_value = initial_capital
        max_drawdown = 0

        # Simular
        for timestamp, row in df.iterrows():
            current_price = row["close"]
            high = row["high"]
            low = row["low"]

            # Verificar fills
            for grid_level, order in list(active_orders.items()):
                filled = False

                if order["side"] == "buy" and low <= order["price"]:
                    # BUY filled
                    filled = True
                    fill_price = order["price"]
                    cost = fill_price * quantity_per_order * (1 + trading_fee)

                    if usdt_balance >= cost:
                        usdt_balance -= cost
                        btc_balance += quantity_per_order

                        trades.append(BacktestTrade(
                            timestamp=timestamp,
                            side="buy",
                            price=fill_price,
                            quantity=quantity_per_order,
                            grid_level=grid_level,
                        ))

                        # Guardar para calcular profit
                        pending_buys[grid_level] = fill_price

                        # Crear SELL en nivel superior
                        if grid_level + 1 < len(grid_levels):
                            active_orders[grid_level + 1] = {
                                "side": "sell",
                                "price": grid_levels[grid_level + 1],
                            }

                        del active_orders[grid_level]

                elif order["side"] == "sell" and high >= order["price"]:
                    # SELL filled
                    filled = True
                    fill_price = order["price"]
                    revenue = fill_price * quantity_per_order * (1 - trading_fee)

                    if btc_balance >= quantity_per_order:
                        btc_balance -= quantity_per_order
                        usdt_balance += revenue

                        trades.append(BacktestTrade(
                            timestamp=timestamp,
                            side="sell",
                            price=fill_price,
                            quantity=quantity_per_order,
                            grid_level=grid_level,
                        ))

                        # Calcular profit si hay buy pendiente
                        buy_level = grid_level - 1
                        if buy_level in pending_buys:
                            buy_price = pending_buys.pop(buy_level)
                            profit = (fill_price - buy_price) * quantity_per_order
                            profit -= (buy_price + fill_price) * quantity_per_order * trading_fee
                            completed_cycles.append({
                                "buy_price": buy_price,
                                "sell_price": fill_price,
                                "profit": profit,
                            })

                        # Crear BUY en nivel inferior
                        if grid_level - 1 >= 0:
                            active_orders[grid_level - 1] = {
                                "side": "buy",
                                "price": grid_levels[grid_level - 1],
                            }

                        del active_orders[grid_level]

            # Calcular equity
            total_value = usdt_balance + (btc_balance * current_price)
            equity_curve.append((timestamp, total_value))

            # Actualizar drawdown
            if total_value > peak_value:
                peak_value = total_value
            drawdown = ((peak_value - total_value) / peak_value) * 100
            if drawdown > max_drawdown:
                max_drawdown = drawdown

        # Calcular resultados
        final_price = df["close"].iloc[-1]
        final_value = usdt_balance + (btc_balance * final_price)
        total_return = ((final_value - initial_capital) / initial_capital) * 100

        # Buy & Hold comparison
        buy_hold_btc = initial_capital / initial_price
        buy_hold_final = buy_hold_btc * final_price
        buy_hold_return = ((buy_hold_final - initial_capital) / initial_capital) * 100

        # Estadisticas de trades
        total_profit = sum(c["profit"] for c in completed_cycles)
        winning = sum(1 for c in completed_cycles if c["profit"] > 0)
        win_rate = (winning / len(completed_cycles) * 100) if completed_cycles else 0
        avg_profit = total_profit / len(completed_cycles) if completed_cycles else 0

        return BacktestResult(
            symbol=symbol,
            start_date=df.index[0],
            end_date=df.index[-1],
            initial_capital=initial_capital,
            lower_price=lower_price,
            upper_price=upper_price,
            num_grids=num_grids,
            final_value=round(final_value, 2),
            total_return_pct=round(total_return, 2),
            total_trades=len(trades),
            total_profit_usdt=round(total_profit, 4),
            avg_profit_per_trade=round(avg_profit, 4),
            win_rate=round(win_rate, 1),
            max_drawdown_pct=round(max_drawdown, 2),
            buy_hold_return_pct=round(buy_hold_return, 2),
            trades=trades,
            equity_curve=equity_curve,
        )


def print_backtest_result(result: BacktestResult) -> None:
    """Imprime los resultados del backtest."""
    print("\n" + "=" * 60)
    print("RESULTADOS DEL BACKTEST")
    print("=" * 60)
    print(f"Periodo:           {result.start_date.date()} - {result.end_date.date()}")
    print(f"Par:               {result.symbol}")
    print(f"Capital inicial:   ${result.initial_capital:,.2f}")
    print(f"Rango:             ${result.lower_price:,.0f} - ${result.upper_price:,.0f}")
    print(f"Grids:             {result.num_grids}")
    print("-" * 60)
    print(f"Valor final:       ${result.final_value:,.2f}")
    print(f"Retorno total:     {result.total_return_pct:+.2f}%")
    print(f"Trades totales:    {result.total_trades}")
    print(f"Ciclos completos:  {len([t for t in result.trades if t.side == 'sell'])}")
    print(f"Profit total:      ${result.total_profit_usdt:,.4f}")
    print(f"Profit promedio:   ${result.avg_profit_per_trade:,.4f}")
    print(f"Win rate:          {result.win_rate:.1f}%")
    print(f"Max drawdown:      {result.max_drawdown_pct:.2f}%")
    print("-" * 60)
    print(f"Buy & Hold:        {result.buy_hold_return_pct:+.2f}%")
    print(f"Diferencia:        {result.total_return_pct - result.buy_hold_return_pct:+.2f}%")
    print("=" * 60)

    if result.total_return_pct > result.buy_hold_return_pct:
        print("Grid trading SUPERO a buy & hold")
    else:
        print("Buy & hold SUPERO a grid trading")
    print("=" * 60 + "\n")
