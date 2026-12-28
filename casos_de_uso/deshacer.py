"""Deshacer una venta, o borrarla del historial sin devolver nada."""

import hashlib
import json
from decimal import Decimal, localcontext
from typing import Literal, NamedTuple, Optional

from casos_de_uso.comun import MODELS, refresh_price
from database import CryptoInvestment, RealizedTrade, SkinInvestment, write_session
from dominio.compras import CONDITIONS, same_purchase
from dominio.decimales import LOSSLESS
from dominio.errores import Conflict, NotFound
from services.portfolio_service import resolve_exact_market_hash_name


class Undone(NamedTuple):
    # Sumada a su compra, compra creada de nuevo, o añadida aparte porque la compra se había editado
    result: Literal["merged", "recreated", "separate"]
    kind: str
    purchase_id: int
    name: str
    amount: Decimal | int


def sale_ref(trade: RealizedTrade) -> str:
    """Identifica la venta que muestra la página: SQLite reutiliza los ID."""
    uid = json.loads(trade.undo_json)["sale_uid"] if trade.undo_json else None
    if uid:
        return uid
    # Una huella y no los datos: al borrar viaja en la URL, que el servidor escribe en su registro
    fields = (trade.sold_at, trade.asset_name, trade.amount_sold, trade.sell_price_eur, trade.pnl_eur)
    return hashlib.sha256("|".join(map(str, fields)).encode()).hexdigest()[:32]


def undo_sale(trade_id: int, ref: str) -> Undone:
    """Quita la venta y devuelve lo vendido a su compra o, si ya no está o se ha editado, a una nueva."""
    with write_session() as session:
        trade = _get_trade(session, trade_id, ref)
        if not trade.undo_json:
            raise Conflict(
                "Esta venta se registró antes de que la app pudiera deshacerlas. "
                "Si fue un error, añade las unidades a mano y borra la venta del historial."
            )
        kind = trade.asset_type
        model = MODELS[kind]
        # La parte de la compra que se vendió, como otra compra
        sold = model(**{field: value for field, value in json.loads(trade.undo_json).items() if field != "sale_uid"})
        lots = []
        if sold.lot_uid:  # sin vínculo coincidirían todas las compras que tampoco lo tienen
            lots = session.query(model).filter(model.lot_uid == sold.lot_uid).order_by(model.id).all()
        lot = next((x for x in lots if same_purchase(kind, _conditions(kind, x), _conditions(kind, sold))), None)
        amount = sold.amount
        if lot:
            result = "merged"
            with localcontext(LOSSLESS):
                lot.amount += amount
                lot.fee_eur = (lot.fee_eur or 0) + (sold.fee_eur or 0)
            if kind == "crypto" and not lot.buy_fx_rate:
                lot.buy_fx_rate, lot.buy_fx_estimated = sold.buy_fx_rate, sold.buy_fx_estimated
        else:
            result = "separate" if lots else "recreated"
            lot = sold
            session.add(lot)
        session.delete(trade)
        session.flush()
        name = lot.symbol if kind == "crypto" else resolve_exact_market_hash_name(lot)
        undone = Undone(result, kind, lot.id, name, amount)

    if undone.result != "merged":
        refresh_price(kind, undone.purchase_id)
    return undone


def forget_sale(trade_id: int, ref: Optional[str]) -> None:
    with write_session() as session:
        session.delete(_get_trade(session, trade_id, ref))


def _conditions(kind: str, lot: CryptoInvestment | SkinInvestment) -> dict:
    return {field: getattr(lot, field) for field in CONDITIONS[kind]}


def _get_trade(session, trade_id: int, ref: Optional[str]) -> RealizedTrade:
    trade = session.get(RealizedTrade, trade_id)
    if not trade:
        raise NotFound(f"Operación con ID {trade_id} no encontrada. Puede que ya se haya deshecho o borrado.")
    if ref is not None and ref != sale_ref(trade):
        raise Conflict("Esa venta ya no es la que mostraba la página. Revisa la lista e inténtalo de nuevo.")
    return trade
