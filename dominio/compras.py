"""Una compra: unidades y coste unitario."""

from decimal import Decimal
from typing import Optional

from dominio.errores import Invalid


def whole_units(amount: Decimal) -> int:
    """Las skins son indivisibles: rechaza decimales en lugar de truncarlos."""
    if amount != int(amount) or amount < 1:
        raise Invalid("La cantidad para skins debe ser un número entero mayor o igual a 1.")
    return int(amount)


def unit_cost_eur(price_usd: Decimal, buy_fx_rate: Optional[Decimal], current_fx_rate: Decimal) -> Decimal:
    """Coste unitario en EUR con el cambio del día de la compra o, si no se guardó, el actual."""
    return price_usd * (buy_fx_rate or current_fx_rate)


def usd_price(paid_eur: Decimal, fx_rate: Decimal) -> Decimal:
    """Equivalente en dólares de un precio pagado en euros."""
    return paid_eur / fx_rate
