"""Venta de parte o de toda una compra."""

from datetime import date
from decimal import Decimal
from typing import NamedTuple, Optional

from dominio.compras import whole_units
from dominio.decimales import as_text, exact, shown
from dominio.errores import Invalid
from dominio.valoracion import percentage

# Al vender el 100 %, el error de coma flotante puede pedir un poco más de lo que hay…
OVERSELL_TOLERANCE = Decimal("1e-9")
# …o dejar un resto que no es nada
EMPTY = Decimal("1e-8")


class Sale(NamedTuple):
    """Resultado de una venta, en EUR, y lo que quita y deja en la compra."""

    pnl: Decimal
    pnl_percentage: Decimal
    fees: Decimal  # de compra y de venta, ya descontadas del beneficio
    taken_amount: Decimal
    taken_fee: Decimal
    remaining_amount: Decimal
    remaining_fee: Decimal

    @property
    def closes(self) -> bool:
        return self.remaining_amount == 0


def check_sale(
    kind: str, amount: Decimal, held: Decimal | int, sold_on: Optional[date] = None, bought_on: Optional[str] = None
) -> Decimal | int:
    """Unidades que se venden de verdad, o Invalid si la compra no lo permite. bought_on es 'YYYY-MM-DD'."""
    if amount > held + (OVERSELL_TOLERANCE if kind == "crypto" else 0):
        raise Invalid(f"La cantidad a vender ({_units(amount)}) supera la posición disponible ({_units(held)}).")
    if sold_on and bought_on and sold_on.isoformat() < bought_on:
        raise Invalid(f"La fecha de venta no puede ser anterior a la de compra ({bought_on}).")
    return min(amount, held) if kind == "crypto" else whole_units(amount)


def sell(
    *, held: Decimal | int, lot_fee: Decimal, unit_cost: Decimal, amount: Decimal | int, unit_price: Decimal, sell_fee: Decimal
) -> Sale:
    # La comisión de compra se reparte en proporción a las unidades vendidas. Con los decimales con que se
    # guarda: así lo que se lleva la venta y lo que queda suman siempre el total
    buy_fee = exact(lot_fee * amount / held)
    cost = unit_cost * amount + buy_fee
    pnl = unit_price * amount - sell_fee - cost
    remaining = held - amount
    closes = remaining <= EMPTY
    return Sale(
        pnl=shown(pnl),
        pnl_percentage=shown(percentage(pnl, cost)),
        fees=shown(buy_fee + sell_fee, 4),
        taken_amount=held if closes else amount,
        taken_fee=lot_fee if closes else buy_fee,
        remaining_amount=0 if closes else remaining,
        remaining_fee=0 if closes else lot_fee - buy_fee,
    )


def amount_received(unit_price: Decimal, amount: Decimal) -> Decimal:
    """Importe de la venta antes de descontar comisiones."""
    return unit_price * amount


def _units(amount: Decimal | int) -> str:
    return as_text(exact(amount)).replace(".", ",")
