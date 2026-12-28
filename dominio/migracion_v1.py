"""
Conversión de las tablas anteriores al libro (una fila por compra y otra por venta) en sus movimientos iniciales.

La usan la migración 0004 y la restauración de copias JSON antiguas. Es la foto de un formato que ya no cambia: solo se
corrige si convierte mal. Lo que se editó o se borró antes de migrar no se puede recuperar.
"""

import json
from datetime import datetime
from decimal import Decimal
from typing import Callable, Iterable, Mapping, Optional

from dominio.activos import AssetKey, skin_name
from dominio.decimales import exact
from dominio.libro import Movement, read

CENT = Decimal("0.01")


class MigrationError(Exception):
    """El libro no da las mismas cifras que las tablas anteriores. No se guarda nada."""


def movements_from_v1(
    cryptos: Iterable[Mapping], skins: Iterable[Mapping], trades: Iterable[Mapping], *, now: datetime, new_id: Callable[[], str],
    fx_rate: Optional[Decimal] = None,
) -> tuple[list[Movement], int]:
    """
    Movimientos iniciales y cuántas ventas cambian de beneficio en más de un céntimo: aquellas cuyas cifras ya no
    cuadraban entre sí. Cada fila lleva los nombres de las columnas antiguas; una venta, además, undo: los datos para
    deshacerla o None. fx_rate es el cambio USD->EUR, estimado, de las compras de monedas que no guardaron el suyo.
    """
    movements, changed = [], 0

    def purchase(kind: str, row: Mapping, **values) -> Movement:
        id = new_id()
        data = {**_purchase(kind, row), **values}
        if kind == "crypto" and not data["fx_rate"] and fx_rate:
            data.update(fx_rate=fx_rate, fx_source="estimated")
        return Movement(id=id, lot_id=id, kind="purchase", asset_type=kind, recorded_at=now, origin="migration", **data)

    for kind, rows in (("crypto", cryptos), ("skin", skins)):
        for row in rows:
            movement = purchase(kind, row)
            _check_purchase(kind, row, movement, fx_rate)
            movements.append(movement)

    # Cada venta, con su propia compra: si la que queda se editó entretanto, el reparto no coincidiría
    for t in trades:
        fees = t["fees_eur"] or Decimal(0)
        pair = None
        amount = t["amount_sold"]
        if amount <= 0 or t["asset_type"] == "skin" and amount != int(amount):
            raise MigrationError("Una venta no tiene unidades o las tiene partidas.")
        if t["undo"]:
            bought = purchase(t["asset_type"], t["undo"], quantity=t["amount_sold"])
            pair = [bought, _sale(t, bought, fees - bought.fee_eur, new_id(), now)]
        if not pair or _without_rate(pair[0]) or not _same_profit(t, pair):
            # Con el coste en euros y las comisiones que mostraba. La parte de compra de esas comisiones no se conoce
            bought = purchase(t["asset_type"], _as_purchase(t), unit_price=t["buy_price_eur"], currency="EUR")
            pair = [bought, _sale(t, bought, fees, new_id(), now)]
            changed += not _same_profit(t, pair)
        movements += pair
    return movements, changed


def _purchase(kind: str, row: Mapping) -> dict:
    common = dict(quantity=exact(row["amount"]), fee_eur=row["fee_eur"] or Decimal(0), operation_on=row["buy_date"] or None)
    if kind == "skin":
        return dict(market_hash_name=row["market_hash_name"], wear=row["wear"] or None, float_value=row["float_value"],
                    unit_price=row["buy_price"], currency="EUR", **common)
    in_eur, rate = row["paid_price_eur"] is not None, row["buy_fx_rate"]
    return dict(coin_id=row["coin_id"], symbol=row["symbol"], unit_price=row["paid_price_eur"] if in_eur else row["buy_price"],
                currency="EUR" if in_eur else "USD", fx_rate=rate,
                fx_source=None if not rate else "estimated" if row["buy_fx_estimated"] else "migration", **common)


def _as_purchase(t: Mapping) -> dict:
    """La compra que se deduce de una venta. El nombre de una skin ya lleva su desgaste."""
    asset = (dict(coin_id=t["detail"] or t["asset_name"].lower(), symbol=t["asset_name"], paid_price_eur=None, buy_fx_rate=None,
                  buy_fx_estimated=None)
             if t["asset_type"] == "crypto" else dict(market_hash_name=t["asset_name"], wear=t["detail"], float_value=None))
    return dict(amount=t["amount_sold"], buy_price=t["buy_price_eur"], fee_eur=None, buy_date=t["buy_date"], **asset)


def _sale(t: Mapping, bought: Movement, fee_eur: Decimal, id: str, now: datetime) -> Movement:
    sold_at = t["sold_at"]
    day = _local_day(sold_at) if sold_at else None
    # Al indicar solo la fecha se guardaba el mediodía UTC
    known_time = sold_at and (sold_at.hour, sold_at.minute, sold_at.second, sold_at.microsecond) != (12, 0, 0, 0)
    return Movement(id=id, lot_id=bought.id, kind="sale", asset_type=t["asset_type"], recorded_at=now, origin="migration",
                    operation_on=day, operation_at=sold_at if known_time else None, quantity=t["amount_sold"],
                    unit_price=t["sell_price_eur"], currency="EUR", fee_eur=fee_eur)


def _local_day(utc: datetime) -> str:
    seconds = (utc - datetime(1970, 1, 1)).total_seconds()
    return datetime.fromtimestamp(seconds).date().isoformat()


def _without_rate(bought: Movement) -> bool:
    return bought.currency == "USD" and not bought.fx_rate


def _same_profit(t: Mapping, pair: list[Movement]) -> bool:
    [lot] = read(pair).values()
    return pair[1].fee_eur >= 0 and abs(lot.sales[0].result(Decimal(1)).pnl - t["pnl_eur"]) <= CENT


def _check_purchase(kind: str, row: Mapping, movement: Movement, fx_rate: Optional[Decimal]) -> None:
    [lot] = read([movement]).values()
    rate = row.get("buy_fx_rate") or fx_rate or Decimal(1)
    cost = row["buy_price"] * (rate if kind == "crypto" else 1) * row["amount"]
    if not (lot.amount == row["amount"] > 0 and lot.fee_eur == (row["fee_eur"] or 0)
            and abs(lot.cost_eur(rate) * lot.amount - cost) <= CENT):
        raise MigrationError("Una compra no conserva sus unidades, su coste o su comisión.")


# ------------------------------------------------------------------------------
# Cotizaciones: antes se guardaban repetidas en cada compra
# ------------------------------------------------------------------------------


def quotes_from_v1(cryptos: Iterable[Mapping], skins: Iterable[Mapping]) -> list[dict]:
    """Una cotización por activo, con el dato más reciente de sus compras. Sin precio no hay cotización."""
    quotes = {}
    for c in sorted(cryptos, key=_updated):
        if c.get("last_price_eur") is None and c.get("last_price_usd") is None and not c.get("coingecko_id"):
            continue
        key = AssetKey("crypto", f"{c['symbol'].strip().upper()}:{c['coin_id'].strip().lower()}")
        quotes[key] = dict(coingecko_id=c.get("coingecko_id"), price_usd=c.get("last_price_usd"), price_eur=c.get("last_price_eur"),
                           price_changes_json=c.get("price_changes_json"), updated_at=c.get("prices_updated_at"))
    lots: dict[AssetKey, list[Mapping]] = {}
    for s in sorted(skins, key=_updated):
        lots.setdefault(AssetKey("skin", skin_name(s["market_hash_name"], s["wear"])), []).append(s)
    for key, same in lots.items():
        if quote := _skin_quote(same):
            quotes[key] = quote
    return [{"asset_type": kind, "asset_key": key, **values} for (kind, key), values in quotes.items()]


def _updated(row: Mapping) -> datetime:
    return row.get("prices_updated_at") or datetime.min


def _skin_quote(lots: list[Mapping]) -> Optional[dict]:
    newest: dict[tuple[str, str], tuple] = {}  # {(columna, mercado): (antigüedad, precio, fecha)}
    pending: dict[str, dict] = {}
    for lot in lots:
        dates = json.loads(lot["price_dates_json"] or "{}")
        prices = {("csfloat_price", "csfloat"): lot["last_csfloat_price"], ("steam_price", "steam"): lot["last_steam_price"],
                  ("skinport_price", "Skinport"): lot["last_skinport_price"]}
        prices |= {("external", market): price for market, price in json.loads(lot["external_prices_json"] or "{}").items()}
        for (column, market), price in prices.items():
            if not price:
                continue
            day = dates.get(market)
            # Sin fecha es un precio guardado antes de anotarla: vale menos que cualquiera que la tenga
            age = (day is not None, datetime.fromisoformat(day) if day else _updated(lot))
            if (column, market) not in newest or age > newest[column, market][0]:
                newest[column, market] = (age, price, day)
        for market, reading in json.loads(lot["pending_prices_json"] or "{}").items():
            if market not in pending or reading["first_seen"] < pending[market]["first_seen"]:
                pending[market] = reading
    if not newest and not pending:
        return None
    external = {market: price for (column, market), (_, price, _) in newest.items() if column == "external"}
    dates = {market: day for (_, market), (_, _, day) in newest.items() if day}
    return dict(
        {column: next((price for (c, _), (_, price, _) in newest.items() if c == column), None)
         for column in ("csfloat_price", "steam_price", "skinport_price")},
        external_prices_json=json.dumps(external) if external else None,
        price_dates_json=json.dumps(dates) if dates else None,
        pending_prices_json=json.dumps(pending) if pending else None,
        updated_at=max((s["prices_updated_at"] for s in lots if s.get("prices_updated_at")), default=None),
    )
