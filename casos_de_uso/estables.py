"""Saldos de monedas estables. Lo que cambian puede ser dinero que entra o sale, y entonces se apunta a la vez."""

from datetime import date
from decimal import Decimal
from typing import Optional

from casos_de_uso.aportaciones import record_difference
from casos_de_uso.comun import Fx, check_version, fx_rate_for
from database import StablecoinBalance, portfolio_session, write_session
from dominio.decimales import LARGEST, LOSSLESS, exact, same_when_sent
from dominio.errores import Invalid, NotFound
from schemas import AjusteSaldo, EditarSaldoEstable, SaldoEstable, SaldoNuevo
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


def spend(session, payment: AjusteSaldo) -> None:
    """Resta de un saldo lo que ha costado una compra. Dentro de write_session."""
    record = _get_balance(session, payment.id, payment.version)
    if same_when_sent(payment.amount, record.amount):
        session.delete(record)  # la página puede recibir la cantidad con menos cifras: es el saldo entero
    elif payment.amount > record.amount:
        raise Invalid(f"El saldo de {record.symbol} es menor que lo que se quiere descontar. No se ha guardado nada.")
    else:
        record.amount = exact(LOSSLESS.subtract(record.amount, payment.amount))


def collect(session, income: AjusteSaldo | SaldoNuevo) -> None:
    """Suma a un saldo, o a uno nuevo, lo cobrado en una venta. Dentro de write_session."""
    if isinstance(income, SaldoNuevo):
        session.add(StablecoinBalance(**income.model_dump(include=_FIELDS)))
        return
    record = _get_balance(session, income.id, income.version)
    total = LOSSLESS.add(record.amount, income.amount)
    if total > LARGEST:
        raise Invalid("El saldo sería demasiado grande. No se ha guardado nada.")
    record.amount = exact(total)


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
