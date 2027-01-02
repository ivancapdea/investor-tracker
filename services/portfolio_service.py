"""
Precios, valoración de posiciones y snapshots.

SQLite es la única caché de cotizaciones. Los refrescos se ejecutan en hilos propios
(start_refresh) para que ninguna petición HTTP espere a las APIs externas.
"""

import json
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable, Iterable, NamedTuple, Optional

from sqlalchemy import and_, func

import proveedores
from database import (
    PortfolioSnapshot,
    PriceHistory,
    Quote,
    SessionLocal,
    StablecoinBalance,
    portfolio_ids,
    portfolio_session,
    write_session,
)
from dominio.activos import AssetKey, asset_key, skin_name, written_skin_name
from dominio.comisiones import MODES, valued
from dominio.decimales import exact, shown
from dominio.libro import Lot, Movement
from dominio.precios import expired_markets, pick_skin_price
from dominio.valoracion import Valuation, percentage, total, value_position
from dominio.ventas import amount_received
from proveedores.coingecko import VERIFIED_CG_MAP
from registro import log
from services import exchange, skin_prices
from services.ledger import closed_sales, held, load_holdings, load_lots, load_quotes, record, sold_at, stamp
from services.portfolio_view import figures

# Antigüedad máxima de un precio antes de refrescarlo
CACHE_TTL_SECONDS = {"crypto": 900, "skins": 3600}
# Antigüedad desde la que se avisa de que un precio no es actual: varios refrescos seguidos sin él
PRICE_STALE_AFTER = {"crypto": timedelta(hours=2), "skins": timedelta(hours=24)}
# Espera entre refrescos automáticos: evita insistir si una API no responde
AUTO_RETRY_SECONDS = {"crypto": 300, "skins": 900}
# Espera mínima entre refrescos manuales
FORCE_COOLDOWN_SECONDS = 10
# Variación de las skins según el histórico: {período: (días, margen si ese día no se guardó precio)}
SKIN_CHANGE_PERIODS = {"7d": (7, 3), "30d": (30, 7)}

# Monedas estables ligadas al euro; el resto lo están al dólar
EURO_STABLECOINS = {"EURC", "EURI"}

# Tipo de activo que actualiza cada refresco
_ASSET_TYPE = {"crypto": "crypto", "skins": "skin"}

snapshot_lock = threading.Lock()
_refresh_locks = {"crypto": threading.Lock(), "skins": threading.Lock()}

# Estado de los refrescos en curso, protegido por _state_lock
_state_lock = threading.Lock()
_running = {"crypto": 0, "skins": 0}
_full_running = {"crypto": False, "skins": False}
_last_full_start = {"crypto": 0.0, "skins": 0.0}

# Funciones que se ejecutan en el hilo del refresco cada vez que terminan de actualizarse precios
after_refresh: list[Callable[[], None]] = []


# ------------------------------------------------------------------------------
# Programación de refrescos
# ------------------------------------------------------------------------------


def is_refreshing() -> bool:
    with _state_lock:
        return any(_running.values())


def start_refresh(kind: str, keys: Optional[Iterable[AssetKey]] = None, force: bool = False) -> bool:
    """
    Lanza un refresco en segundo plano. Con keys actualiza solo esos artículos; sin keys, los caducados
    (o todos si force=True). Retorna False si no hacía falta lanzar nada.
    """
    keys = None if keys is None else list(keys)
    now = time.monotonic()
    with _state_lock:
        if keys is None:
            wait = FORCE_COOLDOWN_SECONDS if force else AUTO_RETRY_SECONDS[kind]
            last = _last_full_start[kind]
            if _full_running[kind] or (last and now - last < wait):
                return False
            _full_running[kind] = True
            _last_full_start[kind] = now
        _running[kind] += 1

    refresh = refresh_crypto_prices if kind == "crypto" else refresh_skin_prices

    def run():
        try:
            exchange.refresh_rate(force)
            refresh(force=force, keys=keys)
            for callback in after_refresh:
                callback()
        finally:
            with _state_lock:
                _running[kind] -= 1
                if keys is None:
                    _full_running[kind] = False
                idle = not any(_running.values())
            if idle:
                record_daily_snapshot()

    threading.Thread(target=run, name=f"refresh-{kind}", daemon=True).start()
    return True


def _is_stale(kind: str, quote: Quote) -> bool:
    """True si el precio falta o ha caducado."""
    limit = datetime.utcnow() - timedelta(seconds=CACHE_TTL_SECONDS[kind])
    # Sin variación: se guardó antes de que existiera la de 24 h
    return quote.updated_at is None or quote.updated_at < limit or (kind == "crypto" and quote.price_changes_json is None)


def has_stale_prices(session, kind: str) -> bool:
    return any(_is_stale(kind, h.quote) for h in load_holdings(session) if h.lot.asset_type == _ASSET_TYPE[kind])


def ensure_fresh_prices(session, force: bool = False) -> None:
    """Programa en segundo plano los refrescos necesarios. Nunca bloquea."""
    # El cambio se actualiza en cualquiera de los dos, aunque no haya ninguna criptomoneda
    stale = {"crypto": exchange.load_rate(session).is_stale, "skins": False}
    for kind in _ASSET_TYPE:
        if force or stale[kind] or has_stale_prices(session, kind):
            start_refresh(kind, force=force)


def _held_assets(kind: str) -> set[AssetKey]:
    """Artículos que hay en alguna cartera."""
    found = set()
    for portfolio_id in portfolio_ids():
        with portfolio_session(portfolio_id) as session:
            found |= {asset_key(lot) for lot in held(load_lots(session)) if lot.asset_type == _ASSET_TYPE[kind]}
    return found


def _quotes_to_refresh(kind: str, force: bool, keys: Optional[list[AssetKey]]) -> dict[AssetKey, Quote]:
    wanted = _held_assets(kind)
    if keys is None:
        _forget_unheld(kind, wanted)
    else:
        wanted &= set(keys)
    with SessionLocal() as session:
        quotes = load_quotes(session, sorted(wanted))
    if keys is not None or force:
        return quotes
    return {key: quote for key, quote in quotes.items() if _is_stale(kind, quote)}


def _forget_unheld(kind: str, wanted: set[AssetKey]) -> None:
    """
    Olvida el precio de lo que ya no está en ninguna cartera: si se vuelve a comprar, uno antiguo no debe servir de
    referencia. De una moneda se conserva el ID verificado, para no confundirla después con otra.
    """
    with write_session(None) as session:
        for quote in session.query(Quote).filter(Quote.asset_type == _ASSET_TYPE[kind]):
            if AssetKey(quote.asset_type, quote.asset_key) in wanted:
                continue
            if quote.coingecko_id:
                quote.price_usd = quote.price_eur = quote.price_changes_json = quote.updated_at = None
            else:
                session.delete(quote)


def resolve_exact_market_hash_name(skin) -> str:
    return skin_name(skin.market_hash_name, skin.wear)


def resolve_coingecko_id(coin, verified_id: Optional[str] = None) -> str:
    """
    ID de CoinGecko de una moneda, por orden: el ya verificado, el que escribió el usuario
    (si no es simplemente el ticker) y el mapa de tickers conocidos.
    """
    if verified_id and verified_id.strip():
        return verified_id.strip()
    symbol = coin.symbol.strip().upper()
    coin_id = coin.coin_id.strip().lower()
    if coin_id != symbol.lower():
        return VERIFIED_CG_MAP.get(coin_id.upper(), coin_id)
    return VERIFIED_CG_MAP.get(symbol, coin_id)


class _Coin(NamedTuple):
    symbol: str
    coin_id: str


def _coin_of(quote: Quote) -> _Coin:
    symbol, _, coin_id = quote.asset_key.partition(":")
    return _Coin(symbol, coin_id)


def refresh_crypto_prices(force: bool = False, keys: Optional[list[AssetKey]] = None):
    """Actualiza en lote las cotizaciones de CoinGecko y las guarda en SQLite."""
    with _refresh_locks["crypto"]:
        try:
            targets = {
                key: {
                    "cg_id": resolve_coingecko_id(_coin_of(quote), quote.coingecko_id),
                    "symbol": _coin_of(quote).symbol,
                    "verified": bool(quote.coingecko_id),
                }
                for key, quote in _quotes_to_refresh("crypto", force, keys).items()
            }
            if not targets:
                return

            coingecko = proveedores.current.coingecko
            prices = coingecko.prices([t["cg_id"] for t in targets.values()])
            if prices is None:
                log.warning("[Crypto Refresh] CoinGecko no disponible: se conservan precios e identificadores.")
                return

            # Solo se busca un ID alternativo si CoinGecko respondió bien y la moneda nunca
            # tuvo un ID verificado. Un fallo temporal no debe cambiar una moneda por otra.
            discovered: dict[str, str] = {}
            for t in targets.values():
                if t["cg_id"] in prices or t["verified"] or t["symbol"] in VERIFIED_CG_MAP:
                    continue
                if t["symbol"] not in discovered:
                    discovered[t["symbol"]] = coingecko.find_id(t["symbol"]) or ""
                if discovered[t["symbol"]]:
                    t["cg_id"] = discovered[t["symbol"]]
            new_ids = [i for i in discovered.values() if i and i not in prices]
            if new_ids:
                prices.update(coingecko.prices(new_ids) or {})
            long_changes = coingecko.long_changes(prices)

            now_dt = datetime.utcnow()
            updated = 0
            history = []
            with write_session(None) as session:
                usd_to_eur = float(exchange.usd_to_eur(session))
                for key, quote in load_quotes(session, targets).items():
                    target = targets[key]
                    price = prices.get(target["cg_id"])
                    if not price:
                        log.warning("[Crypto Refresh] '%s' (ID: %s) sin cotización.", target["symbol"], target["cg_id"])
                        continue
                    quote.coingecko_id = target["cg_id"]
                    quote.price_usd = price.usd.amount if price.usd else price.eur.amount / usd_to_eur
                    quote.price_eur = price.eur.amount if price.eur else price.usd.in_eur(usd_to_eur)
                    changes = {"1d": price.change_24h, **long_changes.get(target["cg_id"], {})}
                    quote.price_changes_json = json.dumps({k: v for k, v in changes.items() if v is not None})
                    quote.updated_at = now_dt
                    session.add(quote)
                    history.append(_crypto_history_row(quote, now_dt.strftime("%Y-%m-%d")))
                    updated += 1
                _save_price_history(session, history)
            log.info("[Crypto Refresh] %s de %s monedas actualizadas.", updated, len(targets))
        except Exception:
            log.exception("[Crypto Refresh] Error al actualizar precios")


def _crypto_history_row(quote: Quote, day: str) -> PriceHistory:
    return PriceHistory(
        asset_type="crypto",
        asset_key=resolve_coingecko_id(_coin_of(quote), quote.coingecko_id),
        day=day,
        price_eur=quote.price_eur,
        price_usd=quote.price_usd,
        source="coingecko",
    )


def _skin_history_row(quote: Quote, day: str) -> PriceHistory:
    price, source = _skin_price(quote)
    return PriceHistory(
        asset_type="skin", asset_key=quote.asset_key, day=day, price_eur=price, steam_price_eur=quote.steam_price, source=source
    )


def _save_price_history(session, rows: Iterable[PriceHistory]) -> None:
    """Guarda una fila por activo y día; una lectura posterior del mismo día la sustituye."""
    unique = {(r.asset_type, r.asset_key, r.day): r for r in rows if r.price_eur and r.price_eur > 0}
    for row in unique.values():
        session.merge(row)


def seed_price_history() -> None:
    """La primera vez, inicia el histórico con los precios que ya tenía guardados la cartera."""
    with SessionLocal.begin() as session:
        if session.query(PriceHistory.day).first():
            return
        build = {"crypto": _crypto_history_row, "skin": _skin_history_row}
        quotes = session.query(Quote).filter(Quote.updated_at.isnot(None))
        _save_price_history(session, [build[q.asset_type](q, q.updated_at.strftime("%Y-%m-%d")) for q in quotes])


class SkinReferences(NamedTuple):
    """Precios anteriores de las skins, que no tienen una API que dé su variación."""

    # Primer día guardado, último anterior a hoy (UTC) y {market_hash_name: fila} en ese último día
    since: Optional[str] = None
    previous_day: Optional[str] = None
    previous: dict[str, PriceHistory] = {}
    # {período: {market_hash_name: fila}}
    periods: dict[str, dict[str, PriceHistory]] = {}


def _latest_skin_prices(session, last_day: str, first_day: str = "") -> dict[str, PriceHistory]:
    """Último precio guardado de cada skin entre dos días, ambos incluidos."""
    # Los días se buscan en el índice: solo se lee una fila por skin, por largo que sea el histórico
    latest = (
        session.query(PriceHistory.asset_key, func.max(PriceHistory.day).label("day"))
        .filter(PriceHistory.asset_type == "skin", PriceHistory.day.between(first_day, last_day))
        .group_by(PriceHistory.asset_key)
        .subquery()
    )
    rows = session.query(PriceHistory).join(
        latest,
        and_(
            PriceHistory.asset_type == "skin",
            PriceHistory.asset_key == latest.c.asset_key,
            PriceHistory.day == latest.c.day,
        ),
    )
    return {r.asset_key: r for r in rows}


def load_skin_references(session) -> SkinReferences:
    now = datetime.utcnow()

    def day(days_ago: int) -> str:
        return (now - timedelta(days=days_ago)).strftime("%Y-%m-%d")

    since, previous_day = (
        session.query(func.min(PriceHistory.day), func.max(PriceHistory.day))
        .filter(PriceHistory.asset_type == "skin", PriceHistory.day < day(0))
        .one()
    )
    if previous_day is None:
        return SkinReferences()
    periods = {
        period: _latest_skin_prices(session, day(days), day(days + margin))
        for period, (days, margin) in SKIN_CHANGE_PERIODS.items()
    }
    # Si una skin no se actualizó ese día se usa su precio anterior, como en su valoración
    previous = _latest_skin_prices(session, previous_day)
    periods["1d"] = {key: r for key, r in previous.items() if r.day == previous_day}
    return SkinReferences(since, previous_day, previous, periods)


def _pct_change(now: Optional[Decimal], before: Optional[Decimal]) -> Optional[float]:
    return float((now / before - 1) * 100) if now and before else None


def _skin_changes(
    key: str, price: Decimal, source: str, steam_price: Optional[Decimal], references: SkinReferences
) -> dict:
    """Variación por período: {"1d": {"pct", "steam_pct"}}. Steam sirve para contrastar la de otro mercado."""
    changes = {}
    for period, rows in references.periods.items():
        before = rows.get(key)
        # Si el precio viene ahora de otro mercado, la diferencia no es una subida ni una bajada
        if not before or before.source != source or not price:
            continue
        steam_pct = None if source == "steam" else _pct_change(steam_price, before.steam_price_eur)
        changes[period] = {"pct": _pct_change(price, before.price_eur), "steam_pct": steam_pct}
    return changes


def _crypto_changes(quote: Quote) -> dict:
    """Variación por período según CoinGecko. Se descarta si el precio lleva más de un día sin actualizarse."""
    if not quote.updated_at or datetime.utcnow() - quote.updated_at > timedelta(days=1):
        return {}
    return {
        period: {"pct": pct, "steam_pct": None}
        for period, pct in _load_json_dict(quote.price_changes_json).items()
        if pct > -100
    }


def _load_json_dict(raw: Optional[str]) -> dict:
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _known_skin_prices(quote: Quote) -> dict:
    """Lo guardado de una skin. Los precios, como float: se contrastan con los que llegan de los mercados."""
    prices = quote.market_prices
    return {
        "prices": {market: float(price) for market, price in prices.items()},
        "dates": {market: day for market, day in quote.price_dates.items() if market in prices},
        "pending": _load_json_dict(quote.pending_prices_json),
        "updated_at": quote.updated_at,
    }


def _keep_newer(prices: dict, saved: dict) -> dict:
    """
    Otro refresco de la misma skin pudo guardar sus precios mientras este consultaba: de cada mercado, vale el
    dato más reciente. prices es lo que devuelve skin_prices.unified_prices; saved, _known_skin_prices.
    """
    newer = {m for m, day in saved["dates"].items() if day > prices["dates"].get(m, datetime.min)}
    if not newer:
        return prices
    kept = {m: saved["prices"][m] for m in newer}
    pending = {m: reading for m, reading in prices["pending"].items() if m not in newer}
    return {
        **prices,
        "precio_csfloat": kept.get("csfloat", prices["precio_csfloat"]),
        "precio_steam": kept.get("steam", prices["precio_steam"]),
        "precio_skinport": kept.get("Skinport", prices["precio_skinport"]),
        "external_prices": prices["external_prices"] | {m: p for m, p in kept.items() if m not in ("csfloat", "steam")},
        "pending": pending | {m: reading for m, reading in saved["pending"].items() if m in newer},
        "dates": prices["dates"] | {m: saved["dates"][m] for m in newer},
    }


def _update_skin_prices(force: bool, keys: Optional[list[AssetKey]]):
    # Primero las que llevan más tiempo sin precio: un mercado puede cortar las consultas a medias
    quotes = sorted(_quotes_to_refresh("skins", force, keys).values(), key=lambda q: q.updated_at or datetime.min)
    known = {quote.asset_key: _known_skin_prices(quote) for quote in quotes}
    if not known:
        return

    with SessionLocal() as session:
        usd_to_eur = float(exchange.usd_to_eur(session))
    prices = skin_prices.unified_prices(list(known), known, usd_to_eur)

    now_dt = datetime.utcnow()
    updated = 0
    history = []
    with write_session(None) as session:
        for (_, name), quote in load_quotes(session, [AssetKey("skin", name) for name in prices]).items():
            data = _keep_newer(prices[name], _known_skin_prices(quote))
            quote.csfloat_price = data["precio_csfloat"] or quote.csfloat_price
            quote.steam_price = data["precio_steam"] or quote.steam_price
            quote.skinport_price = data["precio_skinport"] or quote.skinport_price
            if data["external_prices"]:
                quote.external_prices_json = json.dumps(data["external_prices"])
            quote.pending_prices_json = json.dumps(data["pending"]) if data["pending"] else None
            dates = {market: day.isoformat() for market, day in data["dates"].items()}
            quote.price_dates_json = json.dumps(dates) if dates else None
            session.add(quote)
            # Solo cuenta como actualizado si alguna API confirmó el precio de valoración
            if data["fresh"]:
                quote.updated_at = now_dt
                history.append(_skin_history_row(quote, now_dt.strftime("%Y-%m-%d")))
                updated += 1
        _save_price_history(session, history)
    log.info("[Skins Refresh] %s de %s skins con precio confirmado.", updated, len(prices))


def refresh_skin_prices(force: bool = False, keys: Optional[list[AssetKey]] = None):
    """Actualiza precios de skins. Las altas y ediciones (keys) no esperan al refresco completo."""
    try:
        if keys is not None:
            _update_skin_prices(force, keys)
        else:
            with _refresh_locks["skins"]:
                _update_skin_prices(force, None)
    except Exception:
        log.exception("[Skins Refresh] Error al actualizar precios")


# ------------------------------------------------------------------------------
# Coste y valoración
# ------------------------------------------------------------------------------


def fix_fx_rate(lot: Lot, rate: Decimal) -> Movement:
    """Corrección que fija, como estimado, el cambio de una compra que no lo tiene: su coste deja de moverse con el dólar."""
    return replace(lot.data, **stamp(), kind="correction", target_id=lot.id, origin="user", external_id=None,
                   fx_rate=rate, fx_source="estimated")


def _without_fx_rate(session) -> list[Lot]:
    return [lot for lot in held(load_lots(session)) if lot.asset_type == "crypto" and lot.buy_fx_rate is None]


def backfill_buy_fx_rates() -> None:
    """Fija el cambio USD->EUR de las compras sin él. Al indicar la fecha de compra se usa el real."""
    for portfolio_id in portfolio_ids():
        with portfolio_session(portfolio_id) as session:
            missing = _without_fx_rate(session)
        if not missing:
            continue
        exchange.refresh_rate()
        with SessionLocal() as session:
            rate = exchange.load_rate(session)
        if rate.is_emergency:
            log.warning("[FX Rate] Sin cambio real disponible: el coste histórico se fijará en el próximo arranque.")
            return
        with write_session(portfolio_id) as session:
            missing = _without_fx_rate(session)  # pueden haberse editado mientras se consultaba
            for lot in missing:
                record(session, fix_fx_rate(lot, rate.value))
        log.info("[FX Rate] Coste en EUR fijado para %s posiciones con un cambio estimado.", len(missing))


def _coin_price(quote: Quote, fx_rate: Decimal) -> tuple[Decimal, Decimal]:
    """Precio en USD y en EUR."""
    price_usd = quote.price_usd or Decimal(0)
    return price_usd, quote.price_eur or price_usd * fx_rate


def coin_price_eur(quote: Quote, fx_rate: Decimal) -> Decimal:
    """0 sin cotización."""
    return _coin_price(quote, fx_rate)[1]


def _skin_price(quote: Quote) -> tuple[Decimal, str]:
    """Precio de valoración y mercado del que sale."""
    return pick_skin_price(
        quote.csfloat_price, quote.steam_price, quote.external_prices, quote.skinport_price,
        expired_markets(quote.price_dates, datetime.utcnow()),
    )


def _valuation(lot: Lot, price: Decimal, fx_rate: Decimal) -> Valuation:
    return value_position(price, lot.cost_eur(fx_rate), lot.amount, lot.added_cost_eur(fx_rate))


def _valuations(lot: Lot, price: Decimal, market: str, fx_rate: Decimal, price_usd: Optional[Decimal] = None) -> dict:
    """Coste de una compra y sus cifras en cada valoración."""
    result = {"total_invested_eur": _valuation(lot, price, fx_rate).invested}
    for mode in MODES:
        price_eur = valued(price, market, mode)
        usd = {} if price_usd is None else {"price_usd": valued(price_usd, market, mode)}
        result[mode] = {"price_eur": price_eur, **usd, **figures(_valuation(lot, price_eur, fx_rate))}
    return result


def iso_utc(value: Optional[datetime]) -> Optional[str]:
    """SQLite guarda UTC sin zona: se añade 'Z' para que el navegador lo convierta a hora local."""
    return value.isoformat() + "Z" if value else None


def _is_price_stale(kind: str, price: Decimal, updated_at: Optional[datetime]) -> bool:
    """True si se muestra un precio antiguo. Sin cotización no hay precio que envejezca."""
    if price <= 0:
        return False
    return updated_at is None or datetime.utcnow() - updated_at > PRICE_STALE_AFTER[kind]


def build_active_positions(session, fx_rate: Decimal, references: SkinReferences = SkinReferences(), lots: Optional[list[Lot]] = None):
    """
    Serializa las posiciones activas. Compartido entre GET /api/inversiones y GET /api/export/csv.
    - gross y net: precio, valor y resultado sin y con la comisión de venta. Sin cotización, el precio es 0 y el valor, el coste.
    - price_changes: variación del precio de mercado por período.
    - previous_price_eur: precio de referencia para la variación de hoy. En criptomonedas, el de
      hace 24 h; en skins, el de references.previous_day en el mismo mercado. Si la posición se
      compró después, el de compra. None si no se conoce.
    """
    today = datetime.utcnow().strftime("%Y-%m-%d")
    previous_day = references.previous_day

    crypto_list, skin_list = [], []
    for lot, quote in load_holdings(session, lots):
        buy_eur = lot.cost_eur(fx_rate)
        common = {"id": lot.id, "version": lot.version, "amount": lot.amount, "buy_price_eur": buy_eur, "buy_date": lot.buy_date,
                  "fee_eur": lot.fee_eur, "added_cost_eur": lot.added_cost_eur(fx_rate), "prices_updated_at": iso_utc(quote.updated_at)}
        if lot.asset_type == "crypto":
            price_usd, price_eur = _coin_price(quote, fx_rate)
            changes = _crypto_changes(quote)
            if lot.buy_date and lot.buy_date >= today:
                previous_price = buy_eur
            else:
                previous_price = price_eur / (1 + exact(changes["1d"]["pct"]) / 100) if "1d" in changes else None
            crypto_list.append({
                **common,
                "asset_key": history_key(lot, quote),
                "asset_name": lot.symbol.strip().upper(),
                "coin_id": lot.coin_id,
                "coingecko_id": quote.coingecko_id,
                "symbol": lot.symbol,
                "buy_price": lot.buy_price_at(fx_rate),
                "paid_price_eur": lot.paid_price_eur,
                "buy_fx_rate": lot.buy_fx_rate,
                "buy_fx_estimated": lot.buy_fx_estimated,
                "new_money": bool(lot.data.counterparty),
                "previous_price_eur": previous_price,
                "price_changes": changes,
                "price_stale": _is_price_stale("crypto", price_eur, quote.updated_at),
                **_valuations(lot, price_eur, "crypto", fx_rate, price_usd),
            })
            continue

        key = history_key(lot, quote)
        price, source = _skin_price(quote)
        if previous_day and lot.buy_date and lot.buy_date > previous_day:
            previous_price = buy_eur
        else:
            before = references.previous.get(key)
            # Si el precio viene ahora de otro mercado, la diferencia no es una subida ni una bajada
            previous_price = before.price_eur if before and before.source == source else None
        skin_list.append({
            **common,
            "asset_key": key,
            "asset_name": written_skin_name(lot.market_hash_name, lot.wear),
            "market_hash_name": lot.market_hash_name,
            "wear": lot.wear,
            "float_value": lot.float_value,
            "precio_csfloat": quote.csfloat_price,
            "precio_steam": quote.steam_price,
            "precio_skinport": quote.skinport_price,
            "external_prices": quote.external_prices,
            "price_source": source,
            "previous_price_eur": previous_price,
            "price_changes": _skin_changes(key, price, source, quote.steam_price, references),
            "price_stale": _is_price_stale("skins", price, quote.updated_at),
            **_valuations(lot, price, source, fx_rate),
        })

    return crypto_list, skin_list


def build_closed_sales(session, fx_rate: Decimal, lots: Optional[list[Lot]] = None) -> list[dict]:
    """Ventas de la cartera, de la más reciente a la más antigua, con su resultado calculado desde el libro."""
    trades = []
    for lot, sale in closed_sales(load_lots(session) if lots is None else lots):
        result = sale.result(fx_rate)
        trades.append({
            "id": sale.id,
            "asset_type": lot.asset_type,
            "asset_name": asset_name(lot),
            "detail": lot.coin_id if lot.asset_type == "crypto" else lot.wear,
            "amount_sold": sale.amount,
            "buy_price_eur": result.unit_cost,
            "sell_price_eur": result.unit_price,
            "received_eur": amount_received(result.unit_price, sale.amount),
            "pnl_eur": result.pnl,
            "pnl_percentage": result.pnl_percentage,
            "buy_date": lot.buy_date,
            "fees_eur": result.fees,
            "sold_at": sold_at(sale),
        })
    return trades


def history_key(lot: Lot, quote: Quote) -> str:
    """Clave del artículo en el histórico de precios y en las alertas."""
    return resolve_coingecko_id(lot, quote.coingecko_id) if lot.asset_type == "crypto" else resolve_exact_market_hash_name(lot)


def asset_name(lot: Lot) -> str:
    return lot.symbol if lot.asset_type == "crypto" else resolve_exact_market_hash_name(lot)


def build_stablecoins(session, fx_rate: Decimal) -> list[dict]:
    """Saldos de monedas estables, valorados a la par con su divisa, de mayor a menor."""
    balances = []
    for b in session.query(StablecoinBalance).all():
        price_eur = Decimal(1) if b.symbol in EURO_STABLECOINS else fx_rate
        balances.append({
            "id": b.id,
            "version": b.version,
            "symbol": b.symbol,
            "amount": b.amount,
            "location": b.location,
            "price_eur": price_eur,
            "value_eur": b.amount * price_eur,
        })
    return sorted(balances, key=lambda b: b["value_eur"], reverse=True)


def compute_portfolio_metrics(session, fx_rate: Decimal) -> dict:
    """
    Totales brutos en EUR de posiciones activas y PnL realizado. Las monedas estables suman lo mismo
    al valor y a lo invertido en cripto: no generan PnL.
    """
    stable_value = sum((b["value_eur"] for b in build_stablecoins(session, fx_rate)), Decimal(0))
    lots = load_lots(session)
    holdings = load_holdings(session, lots)
    cryptos = total(_valuation(lot, _coin_price(quote, fx_rate)[1], fx_rate) for lot, quote in holdings if lot.asset_type == "crypto")
    crypto = total([cryptos, Valuation(stable_value, stable_value)])
    skins = total(_valuation(lot, _skin_price(quote)[0], fx_rate) for lot, quote in holdings if lot.asset_type == "skin")
    return {
        "crypto": crypto,
        "skins": skins,
        "total": total([crypto, skins]),
        "realized_pnl": sum((sale.result(fx_rate).pnl for _, sale in closed_sales(lots)), Decimal(0)),
    }


def build_summary(session, fx_rate: Decimal) -> dict:
    """Totales de la cartera y su reparto, redondeados para mostrarlos."""
    metrics = compute_portfolio_metrics(session, fx_rate)
    whole = metrics["total"]

    def figures(group: Valuation) -> dict:
        return {
            "total_value_eur": shown(group.value),
            "total_invested_eur": shown(group.invested),
            "pnl_eur": shown(group.profit),
            "pnl_percentage": shown(group.profit_percentage),
            "allocation_percentage": shown(percentage(group.value, whole.value)),
        }

    return {
        "total_value_eur": shown(whole.value),
        "total_invested_eur": shown(whole.invested),
        "total_pnl_eur": shown(whole.profit),
        "total_pnl_percentage": shown(whole.profit_percentage),
        "total_realized_pnl_eur": shown(metrics["realized_pnl"]),
        "usd_eur_rate": shown(fx_rate, 6),
        "breakdown": {"crypto": figures(metrics["crypto"]), "skins": figures(metrics["skins"])},
    }


def build_snapshots(session, limit: int) -> list[dict]:
    """Los últimos valores diarios guardados, del más antiguo al más reciente."""
    rows = session.query(PortfolioSnapshot).order_by(PortfolioSnapshot.date.desc()).limit(limit).all()
    snapshots = []
    for row in reversed(rows):
        whole = Valuation(shown(row.total_invested_eur), shown(row.total_value_eur))
        lowest, highest = row.min_value_eur, row.max_value_eur
        snapshots.append({
            "id": row.id,
            "date": row.date,
            "total_value_eur": whole.value,
            "min_value_eur": whole.value if lowest is None else shown(lowest),
            "max_value_eur": whole.value if highest is None else shown(highest),
            "total_invested_eur": whole.invested,
            "pnl_eur": whole.profit,
            "pnl_percentage": whole.profit_percentage,
            "crypto_value_eur": shown(row.crypto_value_eur),
            "skins_value_eur": shown(row.skins_value_eur),
            "realized_pnl_eur": shown(row.realized_pnl_eur),
        })
    return snapshots


def _was_emptied(session) -> bool:
    """True si no queda ninguna posición y antes las hubo."""
    empty = not held(load_lots(session)) and not session.query(StablecoinBalance.id).first()
    return empty and bool(session.query(PortfolioSnapshot.id).first())


def record_daily_snapshot(session=None):
    """
    Registra o actualiza el snapshot diario e intradía del patrimonio en SQLite (portfolio_snapshots): el de la cartera
    de la sesión o, sin ella, el de todas. Protegido con snapshot_lock para evitar escrituras concurrentes.
    Un valor 0 solo se guarda si la cartera se ha vaciado; con posiciones, es que falta su precio.
    """
    if session is None:
        for portfolio_id in portfolio_ids():
            with portfolio_session(portfolio_id) as own:
                record_daily_snapshot(own)
        return
    with snapshot_lock:
        try:
            fx_rate = exchange.usd_to_eur(session)
            metrics = compute_portfolio_metrics(session, fx_rate)

            total_value_eur = metrics["total"].value
            if total_value_eur <= 0 and not _was_emptied(session):
                return

            total_invested_eur = metrics["total"].invested
            crypto_value_eur = metrics["crypto"].value
            skins_value_eur = metrics["skins"].value
            realized_pnl_eur = metrics["realized_pnl"]

            today_str = datetime.utcnow().strftime("%Y-%m-%d")
            existing = (
                session.query(PortfolioSnapshot)
                .filter(PortfolioSnapshot.date == today_str)
                .first()
            )
            if existing:
                current_min = existing.min_value_eur if existing.min_value_eur is not None else existing.total_value_eur
                current_max = existing.max_value_eur if existing.max_value_eur is not None else existing.total_value_eur
                existing.total_value_eur = total_value_eur
                existing.min_value_eur = min(current_min, total_value_eur)
                existing.max_value_eur = max(current_max, total_value_eur)
                existing.total_invested_eur = total_invested_eur
                existing.crypto_value_eur = crypto_value_eur
                existing.skins_value_eur = skins_value_eur
                existing.realized_pnl_eur = realized_pnl_eur
                session.add(existing)
            else:
                snapshot = PortfolioSnapshot(
                    date=today_str,
                    total_value_eur=total_value_eur,
                    min_value_eur=total_value_eur,
                    max_value_eur=total_value_eur,
                    total_invested_eur=total_invested_eur,
                    crypto_value_eur=crypto_value_eur,
                    skins_value_eur=skins_value_eur,
                    realized_pnl_eur=realized_pnl_eur,
                )
                session.add(snapshot)
            session.commit()
        except Exception:
            session.rollback()
            log.exception("[Snapshot] Error al registrar el snapshot diario")

