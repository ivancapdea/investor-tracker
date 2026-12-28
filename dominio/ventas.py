"""Venta de parte o de toda una compra. Su resultado se calcula en libro.py."""

from datetime import date
from decimal import Decimal
from typing import Optional

from dominio.compras import whole_units
from dominio.decimales import as_text, exact, same_when_sent
from dominio.errores import Invalid


def check_sale(
    kind: str, amount: Decimal, held: Decimal | int, sold_on: Optional[date] = None, bought_on: Optional[str] = None
) -> Decimal | int:
    """Unidades que se venden de verdad, o Invalid si la compra no lo permite. bought_on es 'YYYY-MM-DD'."""
    if kind == "crypto" and same_when_sent(amount, held):
        amount = held  # la página puede recibir la cantidad con menos cifras: es la venta entera
    if amount > held:
        raise Invalid(f"La cantidad a vender ({_units(amount)}) supera la posición disponible ({_units(held)}).")
    if sold_on and bought_on and sold_on.isoformat() < bought_on:
        raise Invalid(f"La fecha de venta no puede ser anterior a la de compra ({bought_on}).")
    return amount if kind == "crypto" else whole_units(amount)


def amount_received(unit_price: Decimal, amount: Decimal) -> Decimal:
    """Importe de la venta antes de descontar comisiones."""
    return unit_price * amount


def _units(amount: Decimal | int) -> str:
    return as_text(exact(amount)).replace(".", ",")
