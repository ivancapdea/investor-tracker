"""Saldos de monedas estables. Lo que cambian puede ser dinero que entra o sale, y entonces se apunta a la vez."""

from datetime import date
from decimal import Decimal
from typing import Optional

from casos_de_uso.aportaciones import record_difference
from casos_de_uso.comun import Fx, check_version, fx_rate_for
from database import StablecoinBalance, portfolio_session, write_session
from dominio.errores import Invalid, NotFound
from schemas import EditarSaldoEstable, SaldoEstable
from services.portfolio_service import EURO_STABLECOINS

_FIELDS = ("symbol", "amount", "location")


def add_balance(portfolio_id: int, item: SaldoEstable) -> int:
    fx = _today_fx(portfolio_id, item.external)
    with write_session(portfolio_id) as session:
        record = StablecoinBalance(**item.model_dump(include=_FIELDS))
        session.add(record)
        session.flush()
        if fx:
            _record_change(session, record, record.amount, fx)
        return record.id


def edit_balance(portfolio_id: int, balance_id: int, changes: EditarSaldoEstable) -> None:
    fx = _today_fx(portfolio_id, changes.external)
    with write_session(portfolio_id) as session:
        record = _get_balance(session, balance_id, changes.version)
        if fx and changes.symbol != record.symbol:
            raise Invalid("Cambiar de moneda no es meter ni sacar dinero: guarda primero el cambio de moneda.")
        difference = changes.amount - record.amount
        for field, value in changes.model_dump(include=_FIELDS).items():
            setattr(record, field, value)
        if fx:
            _record_change(session, record, difference, fx)


def delete_balance(portfolio_id: int, balance_id: int, version: str, external: bool) -> str:
    """Retorna la moneda del saldo eliminado."""
    fx = _today_fx(portfolio_id, external)
    with write_session(portfolio_id) as session:
        record = _get_balance(session, balance_id, version)
        if fx:
            _record_change(session, record, -record.amount, fx)
        session.delete(record)
        return record.symbol


def _today_fx(portfolio_id: int, external: bool) -> Optional[Fx]:
    """El cambio de hoy, si hay algo que apuntar. Antes de bloquear la base: puede consultar la red."""
    if not external:
        return None
    with portfolio_session(portfolio_id) as session:
        return fx_rate_for(session, date.today())


def _record_change(session, record: StablecoinBalance, difference: Decimal, fx: Fx) -> None:
    currency = "EUR" if record.symbol in EURO_STABLECOINS else "USD"
    record_difference(session, difference, record.symbol, currency, record.location, fx)


def _get_balance(session, balance_id: int, version: str) -> StablecoinBalance:
    record = session.get(StablecoinBalance, balance_id)
    if not record:
        raise NotFound("Ese saldo de moneda estable ya no existe.")
    check_version(record, version, "Este saldo")
    return record
