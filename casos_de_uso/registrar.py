"""Registrar una compra."""

from typing import NamedTuple, Optional

from casos_de_uso.comun import fx_rate_for, fx_warning, refresh_price
from database import CryptoInvestment, SessionLocal, SkinInvestment
from dominio.compras import usd_price, whole_units
from dominio.errores import MissingData
from schemas import NuevaInversion


class Registered(NamedTuple):
    id: int
    warning: Optional[str]


def register_purchase(item: NuevaInversion) -> Registered:
    with SessionLocal() as session:
        if item.tipo == "crypto":
            record, warning = _new_crypto(session, item)
        else:
            record, warning = _new_skin(item), None
        session.add(record)
        session.commit()
        record_id = record.id
    refresh_price(item.tipo, record_id)
    return Registered(record_id, warning)


def _new_crypto(session, item: NuevaInversion) -> tuple[CryptoInvestment, Optional[str]]:
    coin_id = (item.coin_id or "").strip().lower()
    symbol = (item.symbol or "").strip().upper()
    if not coin_id or not symbol:
        raise MissingData("Para activos 'crypto' son obligatorios 'coin_id' y 'symbol'.")
    fx_rate, estimated = fx_rate_for(session, item.buy_date)
    paid_in_eur = item.buy_currency == "EUR"
    record = CryptoInvestment(
        coin_id=coin_id,
        symbol=symbol,
        amount=item.amount,
        buy_price=usd_price(item.buy_price, fx_rate) if paid_in_eur else item.buy_price,
        paid_price_eur=item.buy_price if paid_in_eur else None,
        buy_fx_rate=fx_rate,
        buy_fx_estimated=estimated,
        buy_date=item.buy_date.isoformat() if item.buy_date else None,
        fee_eur=item.fee_eur,
    )
    return record, fx_warning(estimated, item.buy_date)


def _new_skin(item: NuevaInversion) -> SkinInvestment:
    name = (item.market_hash_name or "").strip()
    if not name:
        raise MissingData("Para activos 'skin' es obligatorio 'market_hash_name'.")
    return SkinInvestment(
        market_hash_name=name,
        wear=(item.wear or "").strip() or None,
        float_value=item.float_value,
        amount=whole_units(item.amount),
        buy_price=item.buy_price,
        buy_date=item.buy_date.isoformat() if item.buy_date else None,
        fee_eur=item.fee_eur,
    )
