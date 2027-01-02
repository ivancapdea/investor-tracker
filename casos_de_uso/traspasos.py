"""
Mover monedas entre cuentas propias, o indicar dónde están. No es una venta ni una retirada: lo único que se pierde es la
comisión, que quita unidades y conserva lo que costaron. Las monedas estables cambian además sus saldos.
"""

from datetime import date
from decimal import Decimal
from typing import Optional

from database import MovementRow, StablecoinBalance, write_session
from dominio.decimales import LARGEST, LOSSLESS, as_text, exact, same_when_sent
from dominio.errores import Conflict, Invalid, NotFound
from dominio.libro import ZERO, Movement, Transfer, sales_change, void
from dominio.ubicacion import balances, is_clean_undo, same_place, share_fee
from schemas import NuevoTraspaso
from services.exchange import usd_to_eur
from services.ledger import held, load_lot, load_lots, load_movements, load_transfer, load_transfers, new_id, preview, record, stamp
from services.places import coins_by_key, places_of, spelled

_MOVED_SINCE = "Lo que llegó a {place} con este traspaso ya se ha movido o vendido: deshaz antes lo posterior."


def move(portfolio_id: int, order: NuevoTraspaso) -> str:
    """Retorna el id del traspaso."""
    with write_session(portfolio_id) as session:
        origin, destination = spelled(session, order.origin), spelled(session, order.destination)
        if order.asset_type == "cash":
            return _move_stable(session, order, origin, destination)
        return _move_coin(session, order, origin, destination)


def undo_move(portfolio_id: int, transfer_id: str) -> Transfer:
    """Devuelve cada unidad adonde estaba, también las de la comisión."""
    with write_session(portfolio_id) as session:
        transfer = load_transfer(session, transfer_id)
        if not transfer or transfer.undone:
            raise NotFound("Ese traspaso ya no existe. Puede que ya se haya deshecho.")
        if transfer.data.asset_type == "cash":
            _return_stable(session, transfer)
            record(session, void(transfer.data, **stamp()))
        else:
            _return_coin(session, transfer)
    return transfer


def _movement(order: NuevoTraspaso, sent: Decimal, received: Decimal, origin: Optional[str], destination: str, **coin) -> Movement:
    new = stamp()
    return Movement(**new, **coin, kind="transfer", lot_id=new["id"], group_id=new["id"], asset_type=order.asset_type, quantity=sent,
                    received=received, location=origin, destination=destination, operation_on=(order.day or date.today()).isoformat())


def _amounts(order: NuevoTraspaso, there: Decimal, origin: Optional[str]) -> tuple[Decimal, Decimal]:
    """Lo que sale y lo que llega. La página recibe las cantidades con menos cifras: la que coincide con el saldo es todo."""
    sent = there if same_when_sent(order.sent, there) else order.sent
    if sent > there:
        place = f"En {origin}" if origin else "Sin ubicar"
        raise Invalid(f"{place} solo hay {as_text(exact(there)).replace('.', ',')}. No se ha movido nada.")
    return sent, sent if same_when_sent(order.received, order.sent) else order.received


def _move_coin(session, order: NuevoTraspaso, origin: Optional[str], destination: str) -> str:
    lots, transfers = coins_by_key(session, load_lots(session), load_transfers(session)).get(order.asset_key, ([], []))
    left = held(lots)
    if not left:
        raise NotFound("Esa moneda ya no está en la cartera.")
    sent, received = _amounts(order, places_of(lots, transfers, origin), origin)
    moved = _movement(order, sent, received, origin, destination, coin_id=left[0].coin_id, symbol=left[0].symbol)
    fee = record(session, moved).fee
    for lot, units in share_fee(left, fee) if fee else ():
        record(session, Movement(**stamp(), kind="transfer", lot_id=lot.id, group_id=moved.id, asset_type="crypto", quantity=units,
                                 operation_on=moved.operation_on))
    return moved.id


def _return_coin(session, transfer: Transfer) -> None:
    def state():
        every = coins_by_key(session, load_lots(session), load_transfers(session))
        return next((coin for coin in every.values() if any(t.id == transfer.id for t in coin[1])))

    before = balances(*state())
    fees = [
        m for (lot_id,) in session.query(MovementRow.lot_id).filter(MovementRow.group_id == transfer.id, MovementRow.lot_id != transfer.id)
        for m in load_movements(session, lot_id) if m.kind == "transfer" and m.group_id == transfer.id
    ]
    group, fx_rate = new_id(), usd_to_eur(session)
    for lost in fees:
        returned = void(lost, **stamp(), group_id=group)
        if sales_change(load_lot(session, lost.lot_id), preview(session, returned), fx_rate):
            raise Conflict("La comisión de este traspaso ya cuenta en el beneficio de una venta posterior: deshaz antes la venta.")
        record(session, returned)
    record(session, void(transfer.data, **stamp(), group_id=group))
    if not is_clean_undo(before, balances(*state()), transfer):
        raise Conflict(_MOVED_SINCE.format(place=transfer.data.destination))


def _stable_rows(session, symbol: str, place: Optional[str]) -> list[StablecoinBalance]:
    rows = session.query(StablecoinBalance).filter(StablecoinBalance.symbol == symbol).order_by(StablecoinBalance.id)
    return [row for row in rows if same_place(row.location, place)]


def _move_stable(session, order: NuevoTraspaso, origin: Optional[str], destination: str) -> str:
    if not session.query(StablecoinBalance.id).filter(StablecoinBalance.symbol == order.asset_key).first():
        raise NotFound("Ese saldo de moneda estable ya no existe.")
    sent, received = _amounts(order, _total(_stable_rows(session, order.asset_key, origin)), origin)
    moved = _movement(order, sent, received, origin, destination, symbol=order.asset_key)
    record(session, moved)
    _take(session, order.asset_key, origin, sent)
    _put(session, order.asset_key, destination, received)
    return moved.id


def _return_stable(session, transfer: Transfer) -> None:
    data = transfer.data
    if _total(_stable_rows(session, data.symbol, data.destination)) < data.received:
        raise Conflict(_MOVED_SINCE.format(place=data.destination))
    _take(session, data.symbol, data.destination, data.received)
    _put(session, data.symbol, data.location, data.quantity)


def _total(rows: list[StablecoinBalance]) -> Decimal:
    total = ZERO
    for row in rows:
        total = LOSSLESS.add(total, row.amount)
    return total


def _take(session, symbol: str, place: Optional[str], amount: Decimal) -> None:
    for row in _stable_rows(session, symbol, place):
        taken = min(row.amount, amount)
        amount = LOSSLESS.subtract(amount, taken)
        if taken == row.amount:
            session.delete(row)
        else:
            row.amount = exact(LOSSLESS.subtract(row.amount, taken))
        if not amount:
            break
    session.flush()


def _put(session, symbol: str, place: Optional[str], amount: Decimal) -> None:
    rows = _stable_rows(session, symbol, place)
    if not rows:
        session.add(StablecoinBalance(symbol=symbol, amount=amount, location=place))
        return
    total = LOSSLESS.add(rows[0].amount, amount)
    if total > LARGEST:
        raise Invalid("El saldo sería demasiado grande. No se ha movido nada.")
    rows[0].amount = exact(total)
