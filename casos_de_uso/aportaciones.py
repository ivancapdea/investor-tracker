"""Apuntar el dinero que entra en las cuentas que sigue la aplicación y el que sale de ellas."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Iterable, NamedTuple, Optional

from casos_de_uso.comun import Fx, check_version, fx_rate_for, fx_warning, past_fx_rates
from database import MovementRow, portfolio_session, write_session
from dominio.decimales import same_when_sent
from dominio.errores import Invalid, NotFound
from dominio.libro import CashFlow, Movement, void
from schemas import Aportacion, EditarAportacion
from services.ledger import load_flow, record, stamp


class Registered(NamedTuple):
    id: str
    warning: Optional[str]


class Imported(NamedTuple):
    added: int
    repeated: int  # ya estaban, aunque sea en la papelera


def add_flow(portfolio_id: int, item: Aportacion) -> Registered:
    fx, warning = _fx(portfolio_id, item)
    flow = _movement(item, fx)
    with write_session(portfolio_id) as session:
        record(session, flow)
    return Registered(flow.id, warning)


def edit_flow(portfolio_id: int, flow_id: str, changes: EditarAportacion) -> Optional[str]:
    fx, warning = _fx(portfolio_id, changes)
    with write_session(portfolio_id) as session:
        flow = _get_flow(session, flow_id, changes.version)
        if changes.kind != flow.data.kind:
            raise Invalid("Una aportación no se puede convertir en retirada, ni al revés: elimínala y apunta la otra.")
        old = flow.data
        same_day = (old.currency, old.operation_on) == (changes.price_currency, changes.day and changes.day.isoformat())
        if fx and same_day and old.fx_rate and fx.source != "historical":
            # Lo que valía no cambia por corregir otra cosa sin poder consultar el cambio de ese día
            fx, warning = Fx(old.fx_rate, old.fx_source), warning if old.fx_source == "estimated" else None
        values = _values(changes, fx)
        for field in ("quantity", "unit_price"):
            if same_when_sent(values[field], getattr(old, field)):
                values[field] = getattr(old, field)  # la página las recibe con menos cifras: no se han tocado
        record(session, replace(old, **stamp(), **values, kind="correction", target_id=flow.id, origin="user", external_id=None))
    return warning


def delete_flow(portfolio_id: int, flow_id: str, version: str) -> None:
    """La manda a la papelera."""
    with write_session(portfolio_id) as session:
        record(session, void(_get_flow(session, flow_id, version).data, **stamp()))


def import_flows(portfolio_id: int, rows: Iterable[tuple[str, Aportacion]], origin: str) -> Imported:
    """
    Apunta varias a la vez: o todas o ninguna. Cada una lleva su identificador en el archivo de origen, y las que ya
    se importaron no se repiten.
    """
    with portfolio_session(portfolio_id) as session:
        saved = _imported(session, origin)
    rows = list(rows)
    total = len(rows)
    rows = [(external_id, item) for external_id, item in rows if external_id not in saved]
    rates = past_fx_rates({item.day for _, item in rows if item.day and item.price_currency == "USD"})
    movements = []
    for external_id, item in rows:
        fx = None
        if item.price_currency == "USD":
            rate = rates.get(item.day.isoformat()) if item.day else None
            if not rate:
                raise Invalid(f"No se conoce el cambio USD/EUR del día de «{external_id}». No se ha guardado nada.")
            fx = Fx(rate, "historical")
        movements.append(replace(_movement(item, fx), origin=origin, external_id=external_id))
    with write_session(portfolio_id) as session:
        saved = _imported(session, origin)
        new = [m for m in movements if m.external_id not in saved]
        for movement in new:
            record(session, movement)
    return Imported(len(new), total - len(new))


def record_difference(session, difference: Decimal, symbol: str, currency: str, location: Optional[str], fx: Fx) -> None:
    """Apunta como dinero que entra o sale lo que cambia hoy un saldo. Dentro de write_session."""
    if not difference:
        return
    item = Aportacion(kind="deposit" if difference > 0 else "withdrawal", day=date.today(), amount=abs(difference), symbol=symbol,
                      price_currency=currency, counterparty="bank", location=location)
    record(session, _movement(item, fx))


def _fx(portfolio_id: int, item: Aportacion) -> tuple[Optional[Fx], Optional[str]]:
    if item.price_currency == "EUR":
        return None, None
    # Antes de bloquear la base: puede consultar la red
    with portfolio_session(portfolio_id) as session:
        fx = fx_rate_for(session, item.day)
    return fx, fx_warning(fx, item.day)


def _movement(item: Aportacion, fx: Optional[Fx]) -> Movement:
    new = stamp()
    return Movement(**new, **_values(item, fx), kind=item.kind, lot_id=new["id"], asset_type="cash")


def _values(item: Aportacion, fx: Optional[Fx]) -> dict:
    in_usd = fx if item.price_currency == "USD" else None
    return dict(
        operation_on=item.day.isoformat() if item.day else None, symbol=item.symbol, quantity=item.amount, unit_price=item.price,
        currency=item.price_currency, fx_rate=in_usd and in_usd.rate, fx_source=in_usd and in_usd.source,
        counterparty=item.counterparty, location=item.location, note=item.note,
    )


def _imported(session, origin: str) -> set[str]:
    return {external_id for (external_id,) in session.query(MovementRow.external_id).filter(MovementRow.origin == origin)}


def _get_flow(session, flow_id: str, version: str) -> CashFlow:
    flow = load_flow(session, flow_id)
    if not flow or flow.trashed:
        raise NotFound("Esa aportación o retirada ya no existe.")
    check_version(flow, version, "Este movimiento")
    return flow
