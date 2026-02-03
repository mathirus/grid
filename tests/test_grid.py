"""
Tests para el modulo grid.py
"""
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.grid import (
    calculate_arithmetic_grid,
    calculate_geometric_grid,
    calculate_order_quantity,
    calculate_profit_per_cycle,
    create_initial_orders,
    get_inverse_order,
    is_price_in_range,
    GridLevel,
)


class TestArithmeticGrid:
    """Tests para grid aritmetico."""

    def test_basic_grid(self):
        """Test basico de grid aritmetico."""
        levels = calculate_arithmetic_grid(90000, 100000, 11)

        assert len(levels) == 11
        assert levels[0] == 90000
        assert levels[-1] == 100000

    def test_uniform_spacing(self):
        """Verifica que el espaciado es uniforme."""
        levels = calculate_arithmetic_grid(90000, 100000, 11)

        # Step deberia ser 1000
        expected_step = 1000
        for i in range(1, len(levels)):
            actual_step = levels[i] - levels[i - 1]
            assert abs(actual_step - expected_step) < 0.01

    def test_minimum_grids(self):
        """Test con minimo de grids (2)."""
        levels = calculate_arithmetic_grid(90000, 100000, 2)

        assert len(levels) == 2
        assert levels[0] == 90000
        assert levels[1] == 100000

    def test_invalid_params(self):
        """Test con parametros invalidos."""
        with pytest.raises(ValueError):
            calculate_arithmetic_grid(100000, 90000, 10)  # lower > upper

        with pytest.raises(ValueError):
            calculate_arithmetic_grid(90000, 100000, 1)  # num_grids < 2


class TestGeometricGrid:
    """Tests para grid geometrico."""

    def test_basic_grid(self):
        """Test basico de grid geometrico."""
        levels = calculate_geometric_grid(90000, 100000, 11)

        assert len(levels) == 11
        assert levels[0] == 90000
        assert abs(levels[-1] - 100000) < 1  # Tolerancia por redondeo

    def test_percentage_spacing(self):
        """Verifica que el espaciado porcentual es uniforme."""
        levels = calculate_geometric_grid(90000, 100000, 11)

        # Calcular ratios
        ratios = [levels[i] / levels[i - 1] for i in range(1, len(levels))]

        # Todos los ratios deberian ser iguales
        for ratio in ratios:
            assert abs(ratio - ratios[0]) < 0.001


class TestOrderQuantity:
    """Tests para calculo de cantidad por orden."""

    def test_basic_calculation(self):
        """Test basico de calculo."""
        quantity = calculate_order_quantity(
            total_investment=200,
            num_grids=10,
            reference_price=100000,
        )

        # $200 / 10 = $20 por grid
        # $20 / $100,000 = 0.0002 BTC
        assert abs(quantity - 0.0002) < 0.00001

    def test_insufficient_capital(self):
        """Test con capital insuficiente."""
        with pytest.raises(ValueError):
            calculate_order_quantity(
                total_investment=10,  # Muy poco
                num_grids=10,
                reference_price=100000,
                min_notional=5,  # $10/10 = $1 < $5
            )

    def test_precision(self):
        """Verifica que la cantidad tiene 6 decimales."""
        quantity = calculate_order_quantity(
            total_investment=200,
            num_grids=7,
            reference_price=95432.17,
        )

        # Deberia estar redondeado a 6 decimales
        assert quantity == round(quantity, 6)


class TestProfitCalculation:
    """Tests para calculo de profit."""

    def test_profitable_grid(self):
        """Test de grid rentable."""
        result = calculate_profit_per_cycle(
            lower_price=90000,
            upper_price=100000,
            num_grids=10,
            trading_fee=0.001,  # 0.1%
        )

        assert result["is_profitable"] == True
        assert result["net_profit_pct"] > 0
        assert result["gross_profit_pct"] > result["fee_cost_pct"]

    def test_unprofitable_grid(self):
        """Test de grid no rentable (rango muy pequeno)."""
        result = calculate_profit_per_cycle(
            lower_price=99000,
            upper_price=100000,
            num_grids=100,  # Muchos grids en rango pequeno
            trading_fee=0.001,
        )

        assert result["is_profitable"] == False

    def test_fee_calculation(self):
        """Verifica calculo de fees."""
        result = calculate_profit_per_cycle(
            lower_price=90000,
            upper_price=100000,
            num_grids=10,
            trading_fee=0.001,
        )

        # Fee = 0.1% * 2 (buy + sell) = 0.2%
        assert result["fee_cost_pct"] == 0.2


class TestInitialOrders:
    """Tests para creacion de ordenes iniciales."""

    def test_order_split(self):
        """Test de division de ordenes buy/sell."""
        grid_levels = [90000, 92000, 94000, 96000, 98000, 100000]
        current_price = 95000
        quantity = 0.001

        buy_orders, sell_orders = create_initial_orders(
            grid_levels, current_price, quantity
        )

        # Ordenes debajo de 95000: 90000, 92000, 94000 = 3 BUY
        # Ordenes arriba de 95000: 96000, 98000, 100000 = 3 SELL
        assert len(buy_orders) == 3
        assert len(sell_orders) == 3

        # Verificar sides
        for order in buy_orders:
            assert order.side == "buy"
        for order in sell_orders:
            assert order.side == "sell"

    def test_price_at_level(self):
        """Test cuando precio esta exactamente en un nivel."""
        grid_levels = [90000, 95000, 100000]
        current_price = 95000  # Exactamente en un nivel
        quantity = 0.001

        buy_orders, sell_orders = create_initial_orders(
            grid_levels, current_price, quantity
        )

        # 90000 = BUY, 95000 = skip, 100000 = SELL
        assert len(buy_orders) == 1
        assert len(sell_orders) == 1


class TestInverseOrder:
    """Tests para ordenes inversas."""

    def test_buy_to_sell(self):
        """Test: BUY ejecutada -> crear SELL."""
        grid_levels = [90000, 92000, 94000, 96000, 98000, 100000]

        filled_order = GridLevel(
            index=2, price=94000, quantity=0.001, side="buy"
        )

        inverse = get_inverse_order(filled_order, grid_levels, 0.001)

        assert inverse is not None
        assert inverse.side == "sell"
        assert inverse.index == 3
        assert inverse.price == 96000

    def test_sell_to_buy(self):
        """Test: SELL ejecutada -> crear BUY."""
        grid_levels = [90000, 92000, 94000, 96000, 98000, 100000]

        filled_order = GridLevel(
            index=3, price=96000, quantity=0.001, side="sell"
        )

        inverse = get_inverse_order(filled_order, grid_levels, 0.001)

        assert inverse is not None
        assert inverse.side == "buy"
        assert inverse.index == 2
        assert inverse.price == 94000

    def test_no_inverse_at_boundary(self):
        """Test: No hay inversa en los bordes."""
        grid_levels = [90000, 92000, 94000]

        # BUY en nivel maximo -> no hay nivel superior para SELL
        filled_buy = GridLevel(
            index=2, price=94000, quantity=0.001, side="buy"
        )
        inverse = get_inverse_order(filled_buy, grid_levels, 0.001)
        assert inverse is None

        # SELL en nivel minimo -> no hay nivel inferior para BUY
        filled_sell = GridLevel(
            index=0, price=90000, quantity=0.001, side="sell"
        )
        inverse = get_inverse_order(filled_sell, grid_levels, 0.001)
        assert inverse is None


class TestPriceInRange:
    """Tests para verificacion de precio en rango."""

    def test_in_range(self):
        """Test precio dentro del rango."""
        in_range, status = is_price_in_range(95000, 90000, 100000)
        assert in_range == True
        assert status == "in_range"

    def test_below_range(self):
        """Test precio debajo del rango."""
        in_range, status = is_price_in_range(85000, 90000, 100000)
        assert in_range == False
        assert status == "below_range"

    def test_above_range(self):
        """Test precio arriba del rango."""
        in_range, status = is_price_in_range(105000, 90000, 100000)
        assert in_range == False
        assert status == "above_range"

    def test_at_boundary(self):
        """Test precio en los limites."""
        # En el limite inferior
        in_range, status = is_price_in_range(90000, 90000, 100000)
        assert in_range == True

        # En el limite superior
        in_range, status = is_price_in_range(100000, 90000, 100000)
        assert in_range == True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
