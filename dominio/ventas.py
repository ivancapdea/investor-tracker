"""Venta de parte o de toda una compra."""

from datetime import date
from typing import NamedTuple, Optional

from dominio.compras import whole_units
from dominio.errores import Invalid
from dominio.valoracion import percentage

# Al vender el 100 %, el error de coma flotante puede pedir un poco más de lo que hay…
OVERSELL_TOLERANCE = 1e-9
# …o dejar un resto que no es nada
EMPTY = 1e-8


class Sale(NamedTuple):
    """Resultado de una venta, en EUR, y lo que quita y deja en la compra."""

    pnl: float
    pnl_percentage: float
    fees: float  # de compra y de venta, ya descontadas del beneficio
    taken_amount: float
    taken_fee: float
    remaining_amount: float
    remaining_fee: float

    @property
    def closes(self) -> bool:
        return self.remaining_amount == 0


def check_sale(
    kind: str, amount: float, held: float, sold_on: Optional[date] = None, bought_on: Optional[str] = None
) -> float:
    """Unidades que se venden de verdad, o Invalid si la compra no lo permite. bought_on es 'YYYY-MM-DD'."""
    if amount > held + (OVERSELL_TOLERANCE if kind == "crypto" else 0):
        raise Invalid(f"La cantidad a vender ({amount}) supera la posición disponible ({held}).")
    if sold_on and bought_on and sold_on.isoformat() < bought_on:
        raise Invalid(f"La fecha de venta no puede ser anterior a la de compra ({bought_on}).")
    return min(amount, held) if kind == "crypto" else whole_units(amount)


def sell(
    *, held: float, lot_fee: float, unit_cost: float, amount: float, unit_price: float, sell_fee: float
) -> Sale:
    # La comisión de compra se reparte en proporción a las unidades vendidas
    buy_fee = lot_fee * amount / held
    cost = unit_cost * amount + buy_fee
    pnl = unit_price * amount - sell_fee - cost
    remaining = held - amount
    closes = remaining <= EMPTY
    return Sale(
        pnl=round(pnl, 2),
        pnl_percentage=round(percentage(pnl, cost), 2),
        fees=round(buy_fee + sell_fee, 4),
        taken_amount=held if closes else amount,
        taken_fee=lot_fee if closes else buy_fee,
        remaining_amount=0 if closes else remaining,
        remaining_fee=0 if closes else lot_fee - buy_fee,
    )


def amount_received(unit_price: float, amount: float) -> float:
    """Importe de la venta antes de descontar comisiones."""
    return unit_price * amount
