"""
Comisión que se queda cada mercado al vender. La página hace la misma cuenta en frontend/src/utils/formatters.ts:
los dos lados se comprueban con los casos de tests/comisiones.json.
"""

# Parte del precio que recibe quien vende
_NET = {
    "crypto": 0.998,
    "csfloat": 0.98,
    "steam": 1 / 1.15,  # Steam suma su 15 % al precio del vendedor
    "external": 0.95,
}


def after_fee(price: float, market: str) -> float:
    """Lo que se recibe al vender a ese precio. Sin comisión conocida, el precio completo."""
    return price * _NET.get(market, 1.0)
