"""Vender parte o toda una compra."""

import json
from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import NamedTuple, Optional
from uuid import uuid4

from casos_de_uso.comun import fx_rate_for, fx_warning, get_purchase
from database import CryptoInvestment, RealizedTrade, SessionLocal, SkinInvestment, write_session
from dominio.compras import CONDITIONS
from dominio.decimales import exact, json_number
from dominio.ventas import check_sale, sell
from schemas import RegistrarVenta
from services.portfolio_service import crypto_buy_price_eur, resolve_exact_market_hash_name


class Sold(NamedTuple):
    trade_id: int
    pnl_eur: Decimal
    pnl_percentage: Decimal
    remaining_amount: Decimal | int
    warning: Optional[str]


def sell_purchase(kind: str, item_id: int, order: RegistrarVenta) -> Sold:
    fx_rate, warning = Decimal(1), None
    if kind == "crypto":
        # Antes de bloquear la base: puede consultar la red
        sold_on = order.sold_on or date.today()
        with SessionLocal() as session:
            fx_rate, estimated = fx_rate_for(session, sold_on)
        warning = fx_warning(estimated, sold_on)

    with write_session() as session:
        record = get_purchase(session, kind, item_id, order.version)
        amount = check_sale(kind, order.amount_sold, record.amount, order.sold_on, record.buy_date)
        if kind == "crypto":
            unit_cost = crypto_buy_price_eur(record, fx_rate)
            asset_name, detail = record.symbol, record.coin_id
        else:
            unit_cost = record.buy_price
            asset_name, detail = resolve_exact_market_hash_name(record), record.wear
        unit_price = order.sell_price * fx_rate  # las skins se venden en euros

        sale = sell(
            held=record.amount,
            lot_fee=record.fee_eur or Decimal(0),
            unit_cost=unit_cost,
            amount=amount,
            unit_price=unit_price,
            sell_fee=order.fee_eur,
        )
        trade = RealizedTrade(
            asset_type=kind,
            asset_name=asset_name,
            detail=detail,
            amount_sold=amount,
            buy_price_eur=unit_cost,
            sell_price_eur=unit_price,
            pnl_eur=sale.pnl,
            pnl_percentage=sale.pnl_percentage,
            buy_date=record.buy_date,
            fees_eur=sale.fees,
            sold_at=_sold_at(order.sold_on),
            undo_json=undo_data(record, amount, sale.taken_fee),
        )
        session.add(trade)
        if sale.closes:
            session.delete(record)
        else:
            record.amount = sale.remaining_amount
            record.fee_eur = sale.remaining_fee
        session.flush()
        return Sold(trade.id, sale.pnl, sale.pnl_percentage, sale.remaining_amount, warning)


def _sold_at(day: Optional[date]) -> datetime:
    if day and day < date.today():
        # Mediodía UTC: la fecha se muestra igual en cualquier zona horaria europea
        return datetime.combine(day, time(12))
    return datetime.now(timezone.utc).replace(tzinfo=None)


def undo_data(record: CryptoInvestment | SkinInvestment, amount: Decimal | int, fee_eur: Decimal) -> str:
    """Datos para deshacer una venta: las columnas de la compra, con lo que la venta quita de ella."""
    record.lot_uid = record.lot_uid or uuid4().hex
    is_crypto = isinstance(record, CryptoInvestment)
    fields = [*CONDITIONS["crypto" if is_crypto else "skin"], "lot_uid"]
    if is_crypto:
        fields.append("coingecko_id")
    data = {field: getattr(record, field) for field in fields}
    data.update(amount=amount, fee_eur=exact(fee_eur), sale_uid=uuid4().hex)
    return json.dumps(data, default=json_number)
