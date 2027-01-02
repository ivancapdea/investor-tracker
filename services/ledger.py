"""Lectura y escritura del libro de movimientos. Las reglas y los cálculos están en dominio/libro.py."""

from dataclasses import asdict, fields
from datetime import datetime
from typing import Iterable, NamedTuple, Optional
from uuid import uuid4

from database import MovementRow, Quote, unlocked_ledger
from dominio.activos import AssetKey, asset_key
from dominio.errores import Invalid
from dominio.libro import CashFlow, Lot, Movement, Sale, Transfer, check, read, read_flows, read_transfers

_COLUMNS = [getattr(MovementRow, field.name) for field in fields(Movement)]


def new_id() -> str:
    return uuid4().hex


def stamp() -> dict:
    """Identificador y hora de un movimiento nuevo."""
    return {"id": new_id(), "recorded_at": datetime.utcnow()}


def load_movements(session, lot_id: Optional[str] = None) -> list[Movement]:
    query = session.query(*_COLUMNS).order_by(MovementRow.seq)
    if lot_id is not None:
        query = query.filter(MovementRow.lot_id == lot_id)
    names = [field.name for field in fields(Movement)]
    return [Movement(**dict(zip(names, row))) for row in query]


def load_lots(session) -> list[Lot]:
    """Todas las compras de la cartera, en el orden en que se registraron. Incluye las vendidas y las de la papelera."""
    return list(read(load_movements(session)).values())


def load_lot(session, lot_id: str) -> Optional[Lot]:
    return read(load_movements(session, lot_id)).get(lot_id)


def load_flows(session) -> list[CashFlow]:
    """Todas las entradas y salidas de dinero, en el orden en que se registraron. Incluye las de la papelera."""
    return list(read_flows(load_movements(session)).values())


def load_flow(session, flow_id: str) -> Optional[CashFlow]:
    return read_flows(load_movements(session, flow_id)).get(flow_id)


def load_transfers(session) -> list[Transfer]:
    """Todos los traspasos entre cuentas, en el orden en que se registraron. Incluye los deshechos."""
    return list(read_transfers(load_movements(session)).values())


def load_transfer(session, transfer_id: str) -> Optional[Transfer]:
    return read_transfers(load_movements(session, transfer_id)).get(transfer_id)


def held(lots: Iterable[Lot]) -> list[Lot]:
    return [lot for lot in lots if lot.amount and not lot.trashed]


def closed_sales(lots: Iterable[Lot]) -> list[tuple[Lot, Sale]]:
    """Las ventas, de la más reciente a la más antigua."""
    found = [(lot, sale) for lot in lots for sale in lot.sales]
    # Al revés antes de ordenar: a igual fecha, primero la última registrada
    return sorted(reversed(found), key=lambda pair: (sold_at(pair[1]) or datetime.min, pair[1].data.recorded_at), reverse=True)


def sold_at(sale: Sale) -> Optional[datetime]:
    """Momento de la venta en UTC. Si solo se sabe el día, el mediodía: se muestra igual en toda Europa."""
    data = sale.data
    if data.operation_at or not data.operation_on:
        return data.operation_at
    return datetime.fromisoformat(f"{data.operation_on}T12:00:00")


def preview(session, *movements: Movement) -> Lot | CashFlow | Transfer:
    """Cómo quedaría una compra, un traspaso o una entrada o salida de dinero con esos movimientos. Rechaza los que incumplen las reglas."""
    lot_id = movements[0].lot_id
    every = [*load_movements(session, lot_id), *movements]
    lot = {**read(every), **read_flows(every), **read_transfers(every)}[lot_id]
    check(lot)
    return lot


def record(session, *movements: Movement) -> Lot | CashFlow | Transfer:
    """Guarda movimientos de una misma compra, traspaso, entrada o salida, y devuelve cómo queda. Dentro de write_session."""
    lot = preview(session, *movements)
    _add(session, movements)
    return lot


def replace_ledger(session, movements: list[Movement]) -> None:
    """Sustituye el libro entero de la cartera por el de una copia."""
    transfers = read_transfers(movements)
    for entry in (*read(movements).values(), *transfers.values()):
        check(entry)
    if any(m.kind == "transfer" and m.id not in transfers and m.group_id not in transfers for m in movements):
        raise Invalid("El libro tiene la comisión de un traspaso que no está.")
    with unlocked_ledger(session):
        session.query(MovementRow).delete()
        _add(session, movements)


def purge(session, lot_ids: Iterable[str]) -> None:
    """Borra del todo unas compras o unas entradas y salidas de dinero, con todos sus movimientos."""
    with unlocked_ledger(session):
        for lot_id in lot_ids:
            session.query(MovementRow).filter(MovementRow.lot_id == lot_id).delete()


def _add(session, movements: Iterable[Movement]) -> None:
    session.add_all(MovementRow(**asdict(m)) for m in movements)
    session.flush()


class Holding(NamedTuple):
    """Una compra con unidades y la cotización de su artículo, vacía si aún no tiene."""

    lot: Lot
    quote: Quote


def load_holdings(session, lots: Optional[list[Lot]] = None) -> list[Holding]:
    lots = held(load_lots(session) if lots is None else lots)
    quotes = load_quotes(session, {asset_key(lot) for lot in lots})
    return [Holding(lot, quotes[asset_key(lot)]) for lot in lots]


def load_quotes(session, keys: Iterable[AssetKey]) -> dict[AssetKey, Quote]:
    """Cotización de cada artículo. La de uno que no tiene está vacía y no se guarda sola."""
    saved = {AssetKey(q.asset_type, q.asset_key): q for q in session.query(Quote)}
    return {key: saved.get(key) or Quote(asset_type=key.asset_type, asset_key=key.asset_key) for key in keys}
