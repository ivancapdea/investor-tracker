"""Registrar una compra."""

from dataclasses import replace
from typing import NamedTuple, Optional

from casos_de_uso.comun import fx_rate_for, fx_warning, refresh_price
from casos_de_uso.estables import spend
from database import portfolio_session, write_session
from dominio.compras import whole_units
from dominio.errores import MissingData
from dominio.libro import Movement
from schemas import NuevaInversion
from services.ledger import record, stamp
from services.places import spelled


class Registered(NamedTuple):
    id: str
    warning: Optional[str]


def register_purchase(portfolio_id: int, item: NuevaInversion) -> Registered:
    data, warning = _coin(portfolio_id, item) if item.tipo == "crypto" else (_skin(item), None)
    new = stamp()
    purchase = Movement(
        **new, **data, kind="purchase", lot_id=new["id"], asset_type=item.tipo, unit_price=item.buy_price, fee_eur=item.fee_eur,
        operation_on=item.buy_date.isoformat() if item.buy_date else None,
    )
    with write_session(portfolio_id) as session:
        lot = record(session, replace(purchase, location=spelled(session, item.location)))
        if item.balance:
            spend(session, item.balance)
    refresh_price(lot)
    return Registered(lot.id, warning)


def _coin(portfolio_id: int, item: NuevaInversion) -> tuple[dict, Optional[str]]:
    coin_id = (item.coin_id or "").strip().lower()
    symbol = (item.symbol or "").strip().upper()
    if not coin_id or not symbol:
        raise MissingData("Para activos 'crypto' son obligatorios 'coin_id' y 'symbol'.")
    # Antes de bloquear la base: puede consultar la red
    with portfolio_session(portfolio_id) as session:
        fx = fx_rate_for(session, item.buy_date)
    data = dict(coin_id=coin_id, symbol=symbol, quantity=item.amount, currency=item.buy_currency, fx_rate=fx.rate, fx_source=fx.source,
                counterparty="bank" if item.new_money else None)
    return data, fx_warning(fx, item.buy_date)


def _skin(item: NuevaInversion) -> dict:
    name = (item.market_hash_name or "").strip()
    if not name:
        raise MissingData("Para activos 'skin' es obligatorio 'market_hash_name'.")
    whole_units(item.amount)
    return dict(market_hash_name=name, wear=(item.wear or "").strip() or None, float_value=item.float_value, quantity=item.amount,
                currency="EUR")
