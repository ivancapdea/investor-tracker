"""
Comisión que se queda cada mercado al vender. La página hace la misma cuenta en frontend/src/utils/formatters.ts:
los dos lados se comprueban con los casos de tests/comisiones.json.
"""

from decimal import Decimal

# Parte del precio que recibe quien vende
_NET = {
    "crypto": Decimal("0.998"),
    "csfloat": Decimal("0.98"),
    "steam": 1 / Decimal("1.15"),  # Steam suma su 15 % al precio del vendedor
    "external": Decimal("0.95"),
}


def after_fee(price: Decimal, market: str) -> Decimal:
    """Lo que se recibe al vender a ese precio. Sin comisión conocida, el precio completo."""
    return price * _NET.get(market, 1)
