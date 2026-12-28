"""Eliminar una compra: primero va a la papelera, de donde se puede restaurar o eliminar definitivamente."""

from datetime import datetime, timedelta

from casos_de_uso.comun import get_purchase, refresh_price
from database import portfolio_ids, portfolio_session, write_session
from dominio.errores import NotFound
from dominio.libro import Lot, check_disposable, void
from registro import log
from services.ledger import load_lot, load_lots, load_movements, new_id, purge, record, stamp

# Tiempo en la papelera antes de eliminarse sola
TRASH_KEPT = timedelta(days=30)


def delete_purchase(portfolio_id: int, kind: str, lot_id: str, version: str) -> None:
    with write_session(portfolio_id) as session:
        lot = get_purchase(session, kind, lot_id, version)
        check_disposable(lot)
        record(session, void(lot.data, **stamp()))


def restore_purchase(portfolio_id: int, lot_id: str) -> Lot:
    """La deja como estaba, junto con lo que se anuló a la vez que ella."""
    with write_session(portfolio_id) as session:
        trash = _get_trashed(session, lot_id).trashed
        together = [m for m in load_movements(session, lot_id) if m.kind == "void" and trash.group_id and m.group_id == trash.group_id]
        group = new_id()
        lot = record(session, *(void(m, **stamp(), group_id=group) for m in together or [trash]))
    if lot.amount:
        refresh_price(lot)
    return lot


def purge_purchase(portfolio_id: int, lot_id: str) -> Lot:
    """La borra de la base con todos sus movimientos. No se puede deshacer."""
    with write_session(portfolio_id) as session:
        lot = _get_trashed(session, lot_id)
        purge(session, [lot.id])
    return lot


def trashed(lots: list[Lot]) -> list[Lot]:
    """Lo que hay en la papelera, lo último eliminado primero."""
    return sorted((lot for lot in lots if lot.trashed), key=lambda lot: lot.trashed.recorded_at, reverse=True)


def purge_date(lot: Lot) -> datetime:
    return lot.trashed.recorded_at + TRASH_KEPT


def empty_old_trash() -> None:
    """Elimina de cada cartera lo que ya ha cumplido su plazo. Un fallo no detiene la app."""
    try:
        for portfolio_id in portfolio_ids():
            if not _expired(portfolio_id):
                continue
            with write_session(portfolio_id) as session:
                old = [lot.id for lot in trashed(load_lots(session)) if purge_date(lot) <= datetime.utcnow()]
                purge(session, old)
            log.info("[Papelera] %s compras eliminadas al cumplir %s días.", len(old), TRASH_KEPT.days)
    except Exception:
        log.exception("[Papelera] No se pudo vaciar")


def _expired(portfolio_id: int) -> bool:
    with portfolio_session(portfolio_id) as session:
        return any(purge_date(lot) <= datetime.utcnow() for lot in trashed(load_lots(session)))


def _get_trashed(session, lot_id: str) -> Lot:
    lot = load_lot(session, lot_id)
    if not lot or not lot.trashed:
        raise NotFound("Esa compra ya no está en la papelera. Puede que se haya restaurado o eliminado.")
    return lot
