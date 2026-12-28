"""
Lo que enseña la página a partir de las posiciones: cada activo con todas sus compras, los totales, el reparto y los
movimientos de precio. Todo sale dos veces, en bruto (gross) y sin la comisión de venta (net); la página solo elige.
"""

from decimal import Decimal
from typing import Iterable, Optional

from dominio.comisiones import MODES, valued
from dominio.decimales import exact, shown
from dominio.valoracion import ZERO, Valuation, break_even, percentage, total

# Activos con nombre propio en el reparto; el resto van juntos
TOP_ASSETS = 6
# Los que más suben y los que más bajan
TOP_MOVERS = 3
# En skins baratas, unos céntimos son un porcentaje enorme: por debajo de esto no cuenta como movimiento
MIN_SKIN_CHANGE_EUR = Decimal("0.1")
# Una variación menor se vería como 0,00 %
MIN_CHANGE_PCT = 0.005
PERIODS = ("1d", "7d", "30d")


def figures(valuation: Valuation) -> dict:
    return {"value_eur": valuation.value, "pnl_eur": valuation.profit, "pnl_percentage": valuation.profit_percentage}


def _totals(valuation: Valuation) -> dict:
    return {
        "total_value_eur": valuation.value,
        "total_invested_eur": valuation.invested,
        "pnl_eur": valuation.profit,
        "pnl_percentage": valuation.profit_percentage,
    }


def _valuation(lots: Iterable[dict], mode: str) -> Valuation:
    return total(Valuation(lot["total_invested_eur"], lot[mode]["value_eur"]) for lot in lots)


def _by_asset(lots: Iterable[dict]) -> dict[str, list[dict]]:
    assets: dict[str, list[dict]] = {}
    for lot in lots:
        assets.setdefault(lot["asset_key"], []).append(lot)
    return assets


def _market(lot: dict) -> str:
    return lot.get("price_source", "crypto")


# ------------------------------------------------------------------------------
# Activos
# ------------------------------------------------------------------------------


def build_assets(cryptos: list[dict], skins: list[dict]) -> list[dict]:
    """Cada activo con la suma de sus compras, en el orden de la primera."""
    return [
        _asset(kind, lots)
        for kind, positions in (("crypto", cryptos), ("skin", skins))
        for lots in _by_asset(positions).values()
    ]


def _asset(kind: str, lots: list[dict]) -> dict:
    quoted = next((lot for lot in lots if lot["gross"]["price_eur"] > 0), lots[0])
    amount = sum(lot["amount"] for lot in lots)
    invested = sum(lot["total_invested_eur"] for lot in lots)

    def average(field: str) -> Decimal:
        return sum(lot["amount"] * lot[field] for lot in lots) / amount

    def valued_in(mode: str) -> dict:
        valuation = _valuation(lots, mode)
        priced = quoted[mode]["price_eur"] > 0
        return {**quoted[mode], **figures(valuation), "break_even_percentage": break_even(valuation) if priced else None}

    return {
        "asset_type": kind,
        "asset_key": quoted["asset_key"],
        "asset_name": quoted["asset_name"],
        "amount": amount,
        "buy_price_eur": average("buy_price_eur"),
        "buy_price_usd": average("buy_price") if kind == "crypto" else None,
        "average_cost_eur": invested / amount,
        "total_invested_eur": invested,
        **{mode: valued_in(mode) for mode in MODES},
    }


# ------------------------------------------------------------------------------
# Totales
# ------------------------------------------------------------------------------


def build_overview(cryptos: list[dict], skins: list[dict], stablecoins: list[dict], trades: list[dict]) -> dict:
    stable = sum((coin["value_eur"] for coin in stablecoins), ZERO)
    return {
        "realized_pnl_eur": sum((trade["pnl_eur"] for trade in trades), ZERO),
        "stablecoins_eur": stable,
        **{mode: _overview(cryptos, skins, stablecoins, stable, mode) for mode in MODES},
    }


def _overview(cryptos: list[dict], skins: list[dict], stablecoins: list[dict], stable: Decimal, mode: str) -> dict:
    coins = _valuation(cryptos, mode)
    # Las monedas estables suman lo mismo al valor y a lo invertido: no generan PnL
    crypto = total([coins, Valuation(stable, stable)])
    items = _valuation(skins, mode)
    whole = total([crypto, items])
    return {
        "total": _totals(whole),
        "crypto": {**_totals(crypto), "allocation_percentage": percentage(crypto.value, whole.value)},
        "skins": {**_totals(items), "allocation_percentage": percentage(items.value, whole.value)},
        "coins": _totals(coins),
        "steam_value_eur": sum((_steam_value(skin, mode) for skin in skins), ZERO),
        "day_change": _day_change(cryptos, skins, mode),
        "allocation": _allocation(cryptos, skins, stablecoins, mode),
    }


def _steam_value(skin: dict, mode: str) -> Decimal:
    """Valor a precio de Steam o, si no lo tiene, el suyo."""
    price = skin["precio_steam"]
    return valued(price, "steam", mode) * skin["amount"] if price else skin[mode]["value_eur"]


def _day_change(cryptos: list[dict], skins: list[dict], mode: str) -> Optional[dict]:
    """Cambio de valor de las posiciones actuales. None si aún no hay con qué comparar ninguna."""
    now, before, counted = ZERO, ZERO, {}
    for kind, lots in (("cryptos", cryptos), ("skins", skins)):
        compared = [lot for lot in lots if lot["previous_price_eur"] is not None and lot["gross"]["price_eur"] > 0]
        counted[kind] = len(compared)
        now += sum((lot[mode]["price_eur"] * lot["amount"] for lot in compared), ZERO)
        before += sum((valued(lot["previous_price_eur"], _market(lot), mode) * lot["amount"] for lot in compared), ZERO)
    if before <= 0:
        return None
    return {
        "eur": now - before,
        "pct": percentage(now - before, before),
        "missing": len(cryptos) + len(skins) - sum(counted.values()),
        **counted,
    }


def _allocation(cryptos: list[dict], skins: list[dict], stablecoins: list[dict], mode: str) -> list[dict]:
    """Reparto por activo, de mayor a menor. El último, sin nombre, junta los que no caben."""
    values: dict[str, Decimal] = {}
    for name, value in (
        *((lot["asset_name"], lot[mode]["value_eur"]) for lot in (*cryptos, *skins)),
        *((coin["symbol"], coin["value_eur"]) for coin in stablecoins),
    ):
        values[name] = values.get(name, ZERO) + value
    ranked = sorted(((name, value) for name, value in values.items() if value > 0), key=lambda item: item[1], reverse=True)
    rest = sum((value for _, value in ranked[TOP_ASSETS:]), ZERO)
    slices = [*ranked[:TOP_ASSETS], *([(None, rest)] if rest else [])]
    whole = sum((value for _, value in slices), ZERO)
    return [{"name": name, "value_eur": value, "percentage": percentage(value, whole)} for name, value in slices]


# ------------------------------------------------------------------------------
# Movimientos de precio
# ------------------------------------------------------------------------------


def is_small_skin_change(unit_change: Decimal) -> bool:
    """Se compara en céntimos, como se muestran los precios."""
    return shown(abs(unit_change)) < MIN_SKIN_CHANGE_EUR


def build_movers(cryptos: list[dict], skins: list[dict]) -> dict:
    """{período: {"crypto", "skins"}}, cada uno con los activos que más suben y bajan."""
    return {period: {"crypto": _movers(cryptos, period, False), "skins": _movers(skins, period, True)} for period in PERIODS}


def _movers(lots: list[dict], period: str, are_skins: bool) -> dict:
    assets = _by_asset(lot for lot in lots if lot["gross"]["price_eur"] > 0 and period in lot["price_changes"])
    movers = []
    for group in assets.values():
        change = group[0]["price_changes"][period]
        pct, steam_pct = change["pct"], change["steam_pct"]
        before = 1 + exact(pct) / 100
        price = group[0]["gross"]["price_eur"]
        if abs(pct) < MIN_CHANGE_PCT or are_skins and is_small_skin_change(price - price / before):
            continue
        movers.append({
            "asset_key": group[0]["asset_key"],
            "asset_name": group[0]["asset_name"],
            "pct": pct,
            "opposing_steam_pct": steam_pct if steam_pct is not None and steam_pct * pct < 0 else None,
            **{mode: _move(group, before, mode) for mode in MODES},
        })
    movers.sort(key=lambda mover: mover["pct"], reverse=True)
    return {
        "up": [m for m in movers if m["pct"] > 0][:TOP_MOVERS],
        "down": [m for m in reversed(movers) if m["pct"] < 0][:TOP_MOVERS],
        "has_data": bool(assets),
    }


def _move(group: list[dict], before: Decimal, mode: str) -> dict:
    """Lo que ha cambiado el valor de las unidades que se tienen ahora, y su resultado desde la compra."""
    valuation = _valuation(group, mode)
    return {
        "price_eur": group[0][mode]["price_eur"],
        "change_eur": valuation.value - valuation.value / before,
        "pnl_eur": valuation.profit,
        "pnl_percentage": valuation.profit_percentage,
    }
