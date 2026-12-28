"""Comisión que se queda cada mercado al vender."""

from decimal import Decimal

# Valoración bruta y neta, la que descuenta la comisión de venta
MODES = ("gross", "net")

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


def valued(price: Decimal, market: str, mode: str) -> Decimal:
    """El precio según la valoración, una de MODES."""
    return after_fee(price, market) if mode == "net" else price
