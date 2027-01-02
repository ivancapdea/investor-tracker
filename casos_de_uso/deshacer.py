"""Deshacer una venta, o borrarla del historial sin devolver nada."""

from dataclasses import replace
from decimal import Decimal, localcontext
from typing import NamedTuple

from casos_de_uso.comun import refresh_price
from database import MovementRow, write_session
from dominio.decimales import LOSSLESS
from dominio.errores import Conflict, NotFound
from dominio.libro import Lot, Sale, void
from services.ledger import load_lot, new_id, record, stamp
from services.portfolio_service import asset_name


class Undone(NamedTuple):
    kind: str
    purchase_id: str
    name: str
    amount: Decimal | int


def undo_sale(portfolio_id: int, sale_id: str) -> Undone:
    """Anula la venta: lo vendido vuelve a su compra, tal como está ahora."""
    with write_session(portfolio_id) as session:
        before, sale = _get_sale(session, sale_id)
        lot = record(session, void(sale.data, **stamp()))
    if not before.amount:  # se había vendido entera: su precio puede llevar tiempo sin actualizarse
        refresh_price(lot)
    return Undone(lot.asset_type, lot.id, asset_name(lot), sale.amount)


def forget_sale(portfolio_id: int, sale_id: str) -> None:
    """Quita la venta y también las unidades vendidas: ni la compra ni el beneficio cuentan ya."""
    with write_session(portfolio_id) as session:
        lot, sale = _get_sale(session, sale_id)
        if sale.carried:
            raise Conflict("Esta venta carga con parte de la comisión de un traspaso y no se puede borrar sola: deshazla y corrige o elimina su compra.")
        group = new_id()
        undone = void(sale.data, **stamp(), group_id=group)
        with localcontext(LOSSLESS):
            quantity, fee = lot.data.quantity - sale.data.quantity, lot.data.fee_eur - sale.buy_fee
        if quantity:
            rest = replace(lot.data, **stamp(), kind="correction", target_id=lot.id, group_id=group, origin="user",
                           external_id=None, quantity=quantity, fee_eur=fee)
        else:
            rest = void(lot.data, **stamp(), group_id=group)
        record(session, undone, rest)


def _get_sale(session, sale_id: str) -> tuple[Lot, Sale]:
    found = session.query(MovementRow.lot_id).filter(MovementRow.id == sale_id).first()
    lot = found and load_lot(session, found.lot_id)
    sale = next((s for s in lot.sales if s.id == sale_id), None) if lot else None
    if not sale:
        raise NotFound(f"Operación con ID {sale_id} no encontrada. Puede que ya se haya deshecho o borrado.")
    return lot, sale
