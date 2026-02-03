#!/usr/bin/env python3
"""
Grid Trading Bot - Backtest Entry Point

Uso:
    python backtest.py                           # Backtest con valores default
    python backtest.py --days 60                 # 60 dias de datos
    python backtest.py --lower 85000 --upper 95000  # Rango personalizado
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.backtest import GridBacktester, print_backtest_result


def parse_args():
    """Parsea argumentos."""
    parser = argparse.ArgumentParser(description="Backtest de Grid Trading")

    parser.add_argument(
        "--symbol",
        type=str,
        default="BTC/USDT",
        help="Par de trading (default: BTC/USDT)"
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=200,
        help="Capital inicial en USDT (default: 200)"
    )
    parser.add_argument(
        "--lower",
        type=float,
        default=90000,
        help="Precio minimo del grid (default: 90000)"
    )
    parser.add_argument(
        "--upper",
        type=float,
        default=100000,
        help="Precio maximo del grid (default: 100000)"
    )
    parser.add_argument(
        "--grids",
        type=int,
        default=10,
        help="Numero de niveles de grid (default: 10)"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Dias de datos historicos (default: 30)"
    )
    parser.add_argument(
        "--type",
        type=str,
        choices=["arithmetic", "geometric"],
        default="arithmetic",
        help="Tipo de grid (default: arithmetic)"
    )

    return parser.parse_args()


def main():
    """Funcion principal."""
    args = parse_args()

    print(f"\nEjecutando backtest para {args.symbol}...")
    print(f"Capital: ${args.capital}, Rango: ${args.lower:,.0f}-${args.upper:,.0f}, Grids: {args.grids}")
    print(f"Periodo: {args.days} dias\n")

    try:
        backtester = GridBacktester()

        result = backtester.run_backtest(
            symbol=args.symbol,
            initial_capital=args.capital,
            lower_price=args.lower,
            upper_price=args.upper,
            num_grids=args.grids,
            grid_type=args.type,
            days=args.days,
        )

        print_backtest_result(result)

    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
