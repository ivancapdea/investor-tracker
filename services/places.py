"""Dónde está cada moneda y qué traspasos ha habido, para enseñarlo."""

from decimal import Decimal
from typing import Iterable, Optional

from database import StablecoinBalance
from dominio.activos import asset_key
from dominio.comisiones import MODES
from dominio.libro import Lot, Transfer
from dominio.ubicacion import balances, same_place
from dominio.valoracion import ZERO, Valuation
from services.ledger import load_lots, load_quotes, load_transfers
from services.portfolio_service import EURO_STABLECOINS, coin_price_eur, history_key
from services.portfolio_view import figures

type Coin = tuple[list[Lot], list[Transfer]]


def known_places(lots: Iterable[Lot], transfers: Iterable[Transfer], stablecoins: Iterable[Optional[str]]) -> list[str]:
    """Los lugares con nombre, en el orden en que aparecieron. Dos que solo cambian en mayúsculas son el mismo."""
    seen = [(lot.data.recorded_at, lot.data.location) for lot in lots if not lot.trashed]
    seen += [(t.data.recorded_at, t.data.destination) for t in transfers if not t.undone]
    names = [name for _, name in sorted(seen, key=lambda item: item[0])] + list(stablecoins)
    found: dict[str, str] = {}
    for name in names:
        if name:
            found.setdefault(name.casefold(), name)
    return list(found.values())


def spelled(session, name: Optional[str]) -> Optional[str]:
    """El nombre de un lugar como está escrito ya en la cartera, si lo está."""
    balances_in = [place for (place,) in session.query(StablecoinBalance.location).order_by(StablecoinBalance.id)]
    return next((known for known in known_places(load_lots(session), load_transfers(session), balances_in) if same_place(known, name)), name)


def coins_by_key(session, lots: Iterable[Lot], transfers: Iterable[Transfer]) -> dict[str, Coin]:
    """Las compras y los traspasos de cada criptomoneda, con la clave que recibe la página."""
    lots = [lot for lot in lots if lot.asset_type == "crypto"]
    transfers = [t for t in transfers if t.data.asset_type == "crypto"]
    quotes = load_quotes(session, {asset_key(item) for item in (*lots, *(t.data for t in transfers))})
    coins: dict[str, Coin] = {}
    for index, items in enumerate((lots, transfers)):
        for item in items:
            named = item if index == 0 else item.data
            coins.setdefault(history_key(named, quotes[asset_key(named)]), ([], []))[index].append(item)
    return coins


def build_places(session, lots: list[Lot], transfers: list[Transfer], assets: list[dict], stablecoins: list[dict]) -> dict:
    """Lo que hay en cada lugar, de más a menos valor y sin ubicar al final, y los nombres de todos los conocidos."""
    known = known_places(lots, transfers, (coin["location"] for coin in sorted(stablecoins, key=lambda coin: coin["id"])))
    found: dict[Optional[str], dict] = {}

    def at(name: Optional[str]) -> dict:
        name = next((place for place in known if same_place(place, name)), None)
        return found.setdefault(name, {"name": name, "coins": [], "stablecoins": {}})

    coins = coins_by_key(session, lots, transfers)
    for asset in assets:
        if asset["asset_type"] == "crypto":
            for name, amount in balances(*coins[asset["asset_key"]]).items():
                at(name)["coins"].append(_part(asset, amount))
    for coin in stablecoins:
        here = at(coin["location"])["stablecoins"].setdefault(coin["symbol"], {"symbol": coin["symbol"], "amount": ZERO, "value_eur": ZERO})
        here["amount"] += coin["amount"]
        here["value_eur"] += coin["value_eur"]

    places = []
    for place in found.values():
        stable = sorted(place["stablecoins"].values(), key=lambda coin: coin["value_eur"], reverse=True)
        value = sum((coin["value_eur"] for coin in stable), ZERO)
        totals = {mode: {"value_eur": sum((coin[mode]["value_eur"] for coin in place["coins"]), value)} for mode in MODES}
        place["coins"].sort(key=lambda coin: coin["gross"]["value_eur"], reverse=True)
        places.append({**place, "stablecoins": stable, **totals})
    places.sort(key=lambda place: (place["name"] is None, -place["gross"]["value_eur"]))
    return {"places": places, "known_places": known}


def _part(asset: dict, amount: Decimal) -> dict:
    """La parte de un activo que hay en un lugar: le toca lo mismo del coste y del valor."""
    def share(total: Decimal) -> Decimal:
        return total * amount / asset["amount"]

    invested = share(asset["total_invested_eur"])
    return {
        "asset_key": asset["asset_key"], "asset_name": asset["asset_name"], "amount": amount, "total_invested_eur": invested,
        **{mode: figures(Valuation(invested, share(asset[mode]["value_eur"]))) for mode in MODES},
    }


def build_transfers(session, transfers: Iterable[Transfer], fx_rate: Decimal) -> list[dict]:
    """Los traspasos sin deshacer, del más reciente al más antiguo. La comisión se valora al precio de ahora."""
    standing = [t for t in transfers if not t.undone]
    quotes = load_quotes(session, {asset_key(t.data) for t in standing if t.data.asset_type == "crypto"})

    def price(transfer: Transfer) -> Optional[Decimal]:
        if transfer.data.asset_type == "cash":
            return Decimal(1) if transfer.data.symbol in EURO_STABLECOINS else fx_rate
        return coin_price_eur(quotes[asset_key(transfer.data)], fx_rate) or None

    found = [
        {
            "id": t.id, "asset_type": t.data.asset_type, "symbol": t.data.symbol, "day": t.data.operation_on, "sent": t.data.quantity,
            "received": t.data.received, "fee": t.fee, "fee_eur": None if (now := price(t)) is None else t.fee * now,
            "origin": t.data.location, "destination": t.data.destination,
        }
        for t in standing
    ]
    # Al revés antes de ordenar: en un mismo día, primero el último registrado
    return sorted(reversed(found), key=lambda transfer: transfer["day"], reverse=True)


def places_of(lots: Iterable[Lot], transfers: Iterable[Transfer], name: Optional[str]) -> Decimal:
    """Cuánto hay de una moneda en un lugar."""
    return next((amount for place, amount in balances(lots, transfers).items() if same_place(place, name)), ZERO)
