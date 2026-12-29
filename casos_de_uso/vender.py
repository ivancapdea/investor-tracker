"""Vender parte o toda una compra."""

from datetime import date, datetime
from decimal import Decimal
from typing import NamedTuple, Optional

from casos_de_uso.comun import Fx, fx_rate_for, fx_warning, get_purchase
from casos_de_uso.estables import collect
from database import portfolio_session, write_session
from dominio.errores import Invalid
from dominio.libro import Movement
from dominio.ventas import check_sale
from schemas import RegistrarVenta
from services.ledger import record, stamp
from services.portfolio_service import fix_fx_rate


class Sold(NamedTuple):
    trade_id: str
    pnl_eur: Decimal
    pnl_percentage: Decimal
    remaining_amount: Decimal | int
    warning: Optional[str]


def sell_purchase(portfolio_id: int, kind: str, lot_id: str, order: RegistrarVenta) -> Sold:
    if kind == "skin" and order.balance:
        raise Invalid("Lo que se cobra por una skin ya cuenta como retirado: no aumenta ningún saldo.")
    sold_on = order.sold_on or date.today()
    fx, warning = Fx(Decimal(1), "current"), None
    if kind == "crypto":
        # Antes de bloquear la base: puede consultar la red
        with portfolio_session(portfolio_id) as session:
            fx = fx_rate_for(session, sold_on)
        warning = fx_warning(fx, sold_on)

    with write_session(portfolio_id) as session:
        lot = get_purchase(session, kind, lot_id, order.version)
        amount = check_sale(kind, order.amount_sold, lot.amount, order.sold_on, lot.buy_date)
        if kind == "crypto" and lot.buy_fx_rate is None:
            record(session, fix_fx_rate(lot, fx.rate))  # el beneficio no debe moverse después con el dólar
        sale = Movement(
            **stamp(), kind="sale", lot_id=lot.id, asset_type=kind, quantity=Decimal(amount), unit_price=order.sell_price,
            fee_eur=order.fee_eur, operation_on=sold_on.isoformat(),
            # De un día pasado no se sabe la hora
            operation_at=None if sold_on < date.today() else datetime.utcnow(),
            **(dict(currency="USD", fx_rate=fx.rate, fx_source=fx.source, counterparty="bank" if order.to_bank else None)
               if kind == "crypto" else dict(currency="EUR")),
        )
        lot = record(session, sale)
        if order.balance:
            collect(session, order.balance)
        result = lot.sales[-1].result(fx.rate)
        return Sold(sale.id, result.pnl, result.pnl_percentage, lot.amount, warning)
