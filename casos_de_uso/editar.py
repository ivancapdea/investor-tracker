"""Corregir o borrar una compra, y poner fecha a varias."""

from datetime import date
from decimal import Decimal
from typing import NamedTuple, Optional

from api_manager import get_usd_to_eur_rate
from casos_de_uso.comun import fx_rate_for, fx_warning, get_purchase, past_fx_rates, refresh_price
from database import CryptoInvestment, SessionLocal, SkinInvestment, write_session
from dominio.compras import usd_price, whole_units
from dominio.decimales import Number, same_when_sent
from dominio.errores import Conflict, NotFound
from schemas import EditarInversion, FechaCompra
from services.portfolio_service import crypto_buy_price_eur, resolve_exact_market_hash_name


class DatesSaved(NamedTuple):
    count: int
    without_rate: int  # compras que siguen con un cambio estimado
    cost_change_eur: Decimal


def edit_purchase(kind: str, item_id: int, changes: EditarInversion) -> Optional[str]:
    """Aplica los cambios. Retorna un aviso si no se pudo consultar el cambio de la nueva fecha."""
    fx = None
    if kind == "crypto" and changes.buy_date:
        # Antes de bloquear la base: puede consultar la red
        with SessionLocal() as session:
            if _dates_differ(get_purchase(session, kind, item_id, changes.version), changes):
                fx = fx_rate_for(session, changes.buy_date)

    warning = None
    with write_session() as session:
        record = get_purchase(session, kind, item_id, changes.version)
        if kind == "crypto":
            record.amount = _resent(changes.amount, record.amount)
            asset_changed, warning = _edit_crypto(record, changes, fx)
        else:
            record.amount = whole_units(changes.amount)
            record.buy_price = _resent(changes.buy_price, record.buy_price)
            asset_changed = _edit_skin(record, changes)
        if "fee_eur" in changes.model_fields_set:
            record.fee_eur = _resent(changes.fee_eur or Decimal(0), record.fee_eur)
    if asset_changed:
        refresh_price(kind, item_id)
    return warning


def _resent(sent: Decimal, saved: Optional[Number]) -> Number:
    """El valor guardado si la página devuelve el mismo que recibió, que puede tener menos cifras."""
    return saved if saved is not None and same_when_sent(sent, saved) else sent


def delete_purchase(kind: str, item_id: int, version: str) -> None:
    with write_session() as session:
        session.delete(get_purchase(session, kind, item_id, version))


def set_buy_dates(changes: list[FechaCompra]) -> DatesSaved:
    """Pone fecha a varias compras de cripto y recalcula su coste en EUR con el cambio de cada día."""
    wanted = {change.id: change for change in changes}
    days = {change.buy_date for change in wanted.values()}
    # Antes de bloquear la base: puede consultar la red
    rates = past_fx_rates(days)
    with SessionLocal() as session:
        fx = {day: fx_rate_for(session, day, rates) for day in days}
        current_rate = get_usd_to_eur_rate(session)

    with write_session() as session:
        records = session.query(CryptoInvestment).filter(CryptoInvestment.id.in_(wanted)).all()
        if len(records) != len(wanted):
            raise NotFound("Alguna de las compras ya no existe. Recarga la página e inténtalo de nuevo.")
        if any(c.version != wanted[c.id].version for c in records):
            raise Conflict(
                "Alguna de las compras ha cambiado desde que se cargó la página. "
                "No se ha guardado ninguna fecha: revisa la lista e inténtalo de nuevo."
            )

        def cost() -> Decimal:
            return sum((crypto_buy_price_eur(c, current_rate) * c.amount for c in records), Decimal(0))

        before = cost()
        without_rate = 0
        for c in records:
            day = wanted[c.id].buy_date
            if _set_buy_date(c, day, *fx[day]):
                without_rate += 1
        return DatesSaved(len(wanted), without_rate, cost() - before)


def _set_buy_date(record: CryptoInvestment, day: date, fx_rate: Decimal, estimated: bool) -> Optional[str]:
    """Guarda la fecha de compra y el cambio de ese día. Retorna un aviso si no se pudo consultar."""
    warning = fx_warning(estimated, day)
    # Sin cambio histórico disponible se mantiene el que ya tenía la posición
    if not estimated or record.buy_fx_rate is None:
        record.buy_fx_rate = fx_rate
    else:
        warning = "No se pudo consultar el cambio USD/EUR de esa fecha: se mantiene el anterior."
    # Lo pagado en euros no cambia con la fecha: se ajusta su equivalente en dólares
    if record.paid_price_eur is not None:
        record.buy_price = usd_price(record.paid_price_eur, record.buy_fx_rate)
    record.buy_fx_estimated = estimated
    record.buy_date = day.isoformat()
    return warning


def _dates_differ(record: CryptoInvestment, changes: EditarInversion) -> bool:
    """True si hay que guardar la fecha: es otra o el cambio de ese día quedó pendiente."""
    new_date = changes.buy_date.isoformat() if changes.buy_date else None
    return new_date != record.buy_date or (new_date is not None and bool(record.buy_fx_estimated))


def _edit_crypto(
    record: CryptoInvestment, changes: EditarInversion, fx: Optional[tuple[Decimal, bool]]
) -> tuple[bool, Optional[str]]:
    """Aplica los cambios y retorna (cambió_el_activo, aviso). fx es el cambio de la nueva fecha, si la hay."""
    asset_changed = False
    symbol = (changes.symbol or "").strip().upper()
    if symbol and symbol != record.symbol:
        record.symbol = symbol
        asset_changed = True
    coin_id = (changes.coin_id or "").strip().lower()
    if coin_id and coin_id != record.coin_id:
        record.coin_id = coin_id
        asset_changed = True

    # El formulario reenvía el precio en USD aunque no se haya tocado
    if not same_when_sent(changes.buy_price, record.buy_price):
        record.buy_price = changes.buy_price
        record.paid_price_eur = None

    warning = None
    if "buy_date" in changes.model_fields_set and _dates_differ(record, changes):
        if changes.buy_date is None:
            # Se conserva el último cambio, pero pasa a ser una estimación
            record.buy_date = None
            record.buy_fx_estimated = True
        else:
            warning = _set_buy_date(record, changes.buy_date, *fx)

    if asset_changed:
        record.coingecko_id = None
        record.last_price_usd = None
        record.last_price_eur = None
        record.prices_updated_at = None
    return asset_changed, warning


def _edit_skin(record: SkinInvestment, changes: EditarInversion) -> bool:
    """Aplica los cambios y retorna si el artículo es otro."""
    previous = resolve_exact_market_hash_name(record)
    sent = changes.model_fields_set

    if changes.market_hash_name and changes.market_hash_name.strip():
        record.market_hash_name = changes.market_hash_name.strip()
    if "wear" in sent:
        record.wear = (changes.wear or "").strip() or None
    if "float_value" in sent:
        record.float_value = changes.float_value
    if "buy_date" in sent:
        record.buy_date = changes.buy_date.isoformat() if changes.buy_date else None

    if resolve_exact_market_hash_name(record) == previous:
        return False
    record.last_csfloat_price = None
    record.last_steam_price = None
    record.last_skinport_price = None
    record.external_prices_json = None
    record.pending_prices_json = None
    record.price_dates_json = None
    record.prices_updated_at = None
    return True
