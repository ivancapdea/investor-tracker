"""Corregir una compra, y poner fecha a varias."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Iterable, NamedTuple, Optional

from casos_de_uso.comun import Fx, fx_rate_for, fx_warning, get_purchase, past_fx_rates, refresh_price
from database import portfolio_session, write_session
from dominio.activos import asset_key
from dominio.compras import whole_units
from dominio.decimales import same_when_sent
from dominio.errores import Conflict, NeedsConfirmation, NotFound
from dominio.libro import Lot, Movement, SalesChange, sales_change, whole_purchase
from schemas import EditarInversion, FechasCompra
from services.exchange import usd_to_eur
from services.ledger import held, load_lots, preview, record, stamp


class DatesSaved(NamedTuple):
    count: int
    without_rate: int  # compras que siguen con un cambio estimado
    cost_change_eur: Decimal


def edit_purchase(portfolio_id: int, kind: str, lot_id: str, changes: EditarInversion) -> Optional[str]:
    """
    Aplica los cambios. Retorna un aviso si no se pudo consultar el cambio de la nueva fecha. Si cambia el beneficio de
    sus ventas y changes no lo confirma, no guarda nada y lanza NeedsConfirmation.
    """
    fx = None
    with portfolio_session(portfolio_id) as session:
        current_fx = usd_to_eur(session)
        if kind == "crypto" and changes.buy_date:
            # Antes de bloquear la base: puede consultar la red
            if _dates_differ(get_purchase(session, kind, lot_id, changes.version), changes):
                fx = fx_rate_for(session, changes.buy_date)

    with write_session(portfolio_id) as session:
        before = get_purchase(session, kind, lot_id, changes.version)
        edited, warning = _edited_coin(before, changes, fx, current_fx) if kind == "crypto" else (_edited_skin(before, changes), None)
        if before.paid_transfer and asset_key(edited) != asset_key(before):
            raise Conflict("Un traspaso se llevó parte de esta compra como comisión: deshazlo antes de cambiar la moneda.")
        edited = _edited_units(before, edited, changes)
        if edited == before.data:
            return warning
        correction = _correction(edited)
        if not changes.confirm_sales_change:
            _confirm([sales_change(before, preview(session, correction), current_fx)])
        after = record(session, correction)
    if asset_key(after) != asset_key(before):
        refresh_price(after)
    return warning


def set_buy_dates(portfolio_id: int, changes: FechasCompra) -> DatesSaved:
    """Pone fecha a varias compras de cripto y recalcula su coste en EUR con el cambio de cada día."""
    wanted = {change.id: change for change in changes.fechas}
    days = {change.buy_date for change in wanted.values()}
    # Antes de bloquear la base: puede consultar la red
    rates = past_fx_rates(days)
    with portfolio_session(portfolio_id) as session:
        fx = {day: fx_rate_for(session, day, rates) for day in days}
        current_fx = usd_to_eur(session)

    with write_session(portfolio_id) as session:
        lots = [lot for lot in held(load_lots(session)) if lot.id in wanted and lot.asset_type == "crypto"]
        if len(lots) != len(wanted):
            raise NotFound("Alguna de las compras ya no existe. Recarga la página e inténtalo de nuevo.")
        if any(lot.version != wanted[lot.id].version for lot in lots):
            raise Conflict(
                "Alguna de las compras ha cambiado desde que se cargó la página. "
                "No se ha guardado ninguna fecha: revisa la lista e inténtalo de nuevo."
            )
        corrections = [_correction(_dated(lot.data, wanted[lot.id].buy_date, fx[wanted[lot.id].buy_date])) for lot in lots]
        dated = [preview(session, correction) for correction in corrections]
        if not changes.confirm_sales_change:
            _confirm(sales_change(before, after, current_fx) for before, after in zip(lots, dated))
        for correction in corrections:
            record(session, correction)
    return DatesSaved(
        count=len(lots),
        without_rate=sum(lot.buy_fx_estimated for lot in dated),
        cost_change_eur=sum(((after.cost_eur(current_fx) - before.cost_eur(current_fx)) * (before.amount + before.carried)
                             for before, after in zip(lots, dated)), Decimal(0)),
    )


def _confirm(changes: Iterable[Optional[SalesChange]]) -> None:
    changes = [change for change in changes if change]
    if not changes:
        return
    raise NeedsConfirmation(
        "Este cambio modifica el beneficio de ventas ya registradas. No se ha guardado: hay que confirmarlo.",
        code="confirm_sales_change",
        sales=sum(c.count for c in changes),
        pnl_before_eur=sum((c.before for c in changes), Decimal(0)),
        pnl_after_eur=sum((c.after for c in changes), Decimal(0)),
    )


def _correction(edited: Movement) -> Movement:
    return replace(edited, **stamp(), kind="correction", target_id=edited.id, origin="user", external_id=None)


def _edited_units(lot: Lot, edited: Movement, changes: EditarInversion) -> Movement:
    """El formulario enseña lo que queda de la compra; el libro guarda la compra entera."""
    if lot.asset_type == "skin":
        whole_units(changes.amount)
    fee_eur = (changes.fee_eur or Decimal(0)) if "fee_eur" in changes.model_fields_set else lot.fee_eur
    quantity, fee_eur = whole_purchase(lot, changes.amount, fee_eur)
    return replace(edited, quantity=quantity, fee_eur=fee_eur)


def _dated(data: Movement, day: date, fx: Fx) -> Movement:
    """La compra con esa fecha y el cambio de ese día. Si no se pudo consultar, mantiene el que ya tenía."""
    rate = data.fx_rate if fx.estimated and data.fx_rate else fx.rate
    return replace(data, operation_on=day.isoformat(), fx_rate=rate, fx_source=fx.source)


def _dates_differ(lot: Lot, changes: EditarInversion) -> bool:
    """True si hay que guardar la fecha: es otra o el cambio de ese día quedó pendiente."""
    new_date = changes.buy_date.isoformat() if changes.buy_date else None
    return new_date != lot.buy_date or (new_date is not None and lot.buy_fx_estimated)


def _edited_coin(lot: Lot, changes: EditarInversion, fx: Optional[Fx], current_fx: Decimal) -> tuple[Movement, Optional[str]]:
    """La compra con los cambios y un aviso. fx es el cambio de la nueva fecha, si la hay."""
    data = replace(
        lot.data,
        symbol=(changes.symbol or "").strip().upper() or lot.symbol,
        coin_id=(changes.coin_id or "").strip().lower() or lot.coin_id,
    )
    if changes.new_money is not None:
        data = replace(data, counterparty="bank" if changes.new_money else None)
    # El formulario reenvía el precio en USD aunque no se haya tocado
    if not same_when_sent(changes.buy_price, lot.buy_price_at(current_fx)):
        data = replace(data, unit_price=changes.buy_price, currency="USD")
    if "buy_date" not in changes.model_fields_set or not _dates_differ(lot, changes):
        return data, None
    if changes.buy_date is None:
        # Se conserva el último cambio, pero pasa a ser una estimación
        return replace(data, operation_on=None, fx_source="estimated"), None
    warning = fx_warning(fx, changes.buy_date)
    if warning and data.fx_rate:
        warning = "No se pudo consultar el cambio USD/EUR de esa fecha: se mantiene el anterior."
    return _dated(data, changes.buy_date, fx), warning


def _edited_skin(lot: Lot, changes: EditarInversion) -> Movement:
    sent = changes.model_fields_set
    data = lot.data
    if not same_when_sent(changes.buy_price, lot.buy_price):
        data = replace(data, unit_price=changes.buy_price)
    if changes.market_hash_name and changes.market_hash_name.strip():
        data = replace(data, market_hash_name=changes.market_hash_name.strip())
    if "wear" in sent:
        data = replace(data, wear=(changes.wear or "").strip() or None)
    if "float_value" in sent:
        data = replace(data, float_value=changes.float_value)
    if "buy_date" in sent:
        data = replace(data, operation_on=changes.buy_date.isoformat() if changes.buy_date else None)
    return data
