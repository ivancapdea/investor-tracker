"""
Precios, valoración de posiciones y snapshots.

SQLite es la única caché de cotizaciones. Los refrescos se ejecutan en hilos propios
(start_refresh) para que ninguna petición HTTP espere a las APIs externas.
"""

import json
import re
import threading
import time
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable, Iterable, NamedTuple, Optional

from sqlalchemy import func

from database import (
    SessionLocal,
    AppSetting,
    CryptoInvestment,
    SkinInvestment,
    StablecoinBalance,
    RealizedTrade,
    PortfolioSnapshot,
    PriceHistory,
)
from api_manager import (
    APIManager,
    VERIFIED_CG_MAP,
    fetch_fresh_usd_to_eur_rate,
    get_usd_to_eur_rate,
)
from dominio.compras import unit_cost_eur
from dominio.decimales import exact, shown
from dominio.precios import expired_markets, pick_skin_price
from dominio.valoracion import Valuation, percentage, total, value_position
from registro import log

# Majors cuyas cápsulas y paquetes se venden en Steam con el año en el nombre
MAJOR_YEARS = {"Stockholm": 2021, "Antwerp": 2022, "Rio": 2022, "Paris": 2023, "Copenhagen": 2024, "Shanghai": 2024}
_MAJOR_ITEM = re.compile(
    rf"({'|'.join(MAJOR_YEARS)}) (?:(Legends|Challengers|Contenders) (Capsule|Autograph)|(?!\d{{4}} )(.+) Package)"
)
_WEAPON_SKIN = re.compile(
    r"^((?:StatTrak™ |Souvenir )?(?:AK-47|AUG|AWP|CZ75-Auto|Desert Eagle|Dual Berettas|FAMAS|Five-SeveN|G3SG1|Galil AR"
    r"|Glock-18|M249|M4A1-S|M4A4|MAC-10|MAG-7|MP5-SD|MP7|MP9|Negev|Nova|P2000|P250|P90|PP-Bizon|R8 Revolver|SCAR-20"
    r"|SG 553|SSG 08|Sawed-Off|Tec-9|UMP-45|USP-S|XM1014|Zeus x27)) (?!\|)(.+)"
)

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

_MODELS = {"crypto": CryptoInvestment, "skins": SkinInvestment}

snapshot_lock = threading.Lock()
_refresh_locks = {"crypto": threading.Lock(), "skins": threading.Lock()}

# Estado de los refrescos en curso, protegido por _state_lock
_state_lock = threading.Lock()
_running = {"crypto": 0, "skins": 0}
_full_running = {"crypto": False, "skins": False}
_last_full_start = {"crypto": 0.0, "skins": 0.0}

api_client = APIManager()

# Funciones que se ejecutan en el hilo del refresco cada vez que terminan de actualizarse precios
after_refresh: list[Callable[[], None]] = []


# ------------------------------------------------------------------------------
# Programación de refrescos
# ------------------------------------------------------------------------------


def is_refreshing() -> bool:
    with _state_lock:
        return any(_running.values())


def start_refresh(kind: str, ids: Optional[Iterable[int]] = None, force: bool = False) -> bool:
    """
    Lanza un refresco en segundo plano. Con ids actualiza solo esas posiciones; sin ids,
    las caducadas (o todas si force=True). Retorna False si no hacía falta lanzar nada.
    """
    ids = None if ids is None else list(ids)
    now = time.monotonic()
    with _state_lock:
        if ids is None:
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
            refresh(force=force, ids=ids)
            for callback in after_refresh:
                callback()
        finally:
            with _state_lock:
                _running[kind] -= 1
                if ids is None:
                    _full_running[kind] = False
                idle = not any(_running.values())
            if idle:
                record_daily_snapshot()

    threading.Thread(target=run, name=f"refresh-{kind}", daemon=True).start()
    return True


def _stale_filter(kind: str):
    """Condición SQL de las posiciones sin precio o con precio caducado."""
    model = _MODELS[kind]
    limit = datetime.utcnow() - timedelta(seconds=CACHE_TTL_SECONDS[kind])
    stale = model.prices_updated_at.is_(None) | (model.prices_updated_at < limit)
    # Posiciones guardadas antes de que existiera la variación de 24 h
    return stale | model.price_changes_json.is_(None) if kind == "crypto" else stale


def has_stale_prices(session, kind: str) -> bool:
    return session.query(_MODELS[kind].id).filter(_stale_filter(kind)).first() is not None


def ensure_fresh_prices(session, force: bool = False) -> None:
    """Programa en segundo plano los refrescos necesarios. Nunca bloquea."""
    for kind in _MODELS:
        if force or has_stale_prices(session, kind):
            start_refresh(kind, force=force)


def _rows_to_refresh(session, kind: str, force: bool, ids: Optional[list[int]]):
    model = _MODELS[kind]
    query = session.query(model)
    if ids is not None:
        query = query.filter(model.id.in_(ids))
    elif not force:
        query = query.filter(_stale_filter(kind))
    return query.all()


def official_skin_name(name: str) -> str:
    """Nombre del mercado de Steam a partir de uno abreviado: 'AWP Asiimov' -> 'AWP | Asiimov'."""
    if name == "Weapon Case":
        return "CS:GO Weapon Case"
    name = name.replace("MA41-S", "M4A1-S")  # errata habitual
    if match := _MAJOR_ITEM.fullmatch(name):
        city, stage, kind, map_name = match.groups()
        event = f"{city} {MAJOR_YEARS[city]}"
        if map_name:
            return f"{event} {map_name} Souvenir Package"
        return f"{event} {stage} {'Sticker' if kind == 'Capsule' else 'Autograph'} Capsule"
    return _WEAPON_SKIN.sub(r"\1 | \2", name)


def resolve_exact_market_hash_name(skin: SkinInvestment) -> str:
    """
    Construye el market_hash_name exacto y oficial para Steam y CSFloat: completa los nombres
    abreviados y añade el desgaste si no está ya en el nombre.
    """
    mapped_base = official_skin_name(skin.market_hash_name.strip())
    clean_wear = skin.wear.strip() if skin.wear else None

    has_wear_already = any(
        ext in mapped_base
        for ext in [
            "(Factory New)",
            "(Minimal Wear)",
            "(Field-Tested)",
            "(Well-Worn)",
            "(Battle-Scarred)",
        ]
    )

    if clean_wear and not has_wear_already:
        return f"{mapped_base} ({clean_wear})"
    return mapped_base


def resolve_coingecko_id(crypto: CryptoInvestment) -> str:
    """
    ID de CoinGecko de una posición, por orden: el ya verificado, el que escribió el usuario
    (si no es simplemente el ticker) y el mapa de tickers conocidos.
    """
    if crypto.coingecko_id and crypto.coingecko_id.strip():
        return crypto.coingecko_id.strip()
    symbol = crypto.symbol.strip().upper()
    coin_id = crypto.coin_id.strip().lower()
    if coin_id != symbol.lower():
        return VERIFIED_CG_MAP.get(coin_id.upper(), coin_id)
    return VERIFIED_CG_MAP.get(symbol, coin_id)


def refresh_crypto_prices(force: bool = False, ids: Optional[list[int]] = None):
    """Actualiza en lote las cotizaciones de CoinGecko y las guarda en SQLite."""
    with _refresh_locks["crypto"]:
        try:
            with SessionLocal() as session:
                targets = {
                    c.id: {
                        "cg_id": resolve_coingecko_id(c),
                        "symbol": c.symbol.strip().upper(),
                        "original": (c.symbol, c.coin_id, c.coingecko_id),
                        "verified": bool(c.coingecko_id),
                    }
                    for c in _rows_to_refresh(session, "crypto", force, ids)
                }
            if not targets:
                return

            prices, ok = api_client.get_crypto_prices([t["cg_id"] for t in targets.values()])
            if not ok:
                log.warning("[Crypto Refresh] CoinGecko no disponible: se conservan precios e identificadores.")
                return

            # Solo se busca un ID alternativo si CoinGecko respondió bien y la posición nunca
            # tuvo un ID verificado. Un fallo temporal no debe cambiar una moneda por otra.
            discovered: dict[str, str] = {}
            for t in targets.values():
                if t["cg_id"] in prices or t["verified"] or t["symbol"] in VERIFIED_CG_MAP:
                    continue
                if t["symbol"] not in discovered:
                    discovered[t["symbol"]] = api_client.search_coingecko_id(t["symbol"]) or ""
                if discovered[t["symbol"]]:
                    t["cg_id"] = discovered[t["symbol"]]
            new_ids = [i for i in discovered.values() if i and i not in prices]
            if new_ids:
                prices.update(api_client.get_crypto_prices(new_ids)[0])
            long_changes = api_client.get_crypto_long_changes(list(prices))

            now_dt = datetime.utcnow()
            updated = 0
            history = []
            with SessionLocal.begin() as session:
                for row in session.query(CryptoInvestment).filter(CryptoInvestment.id.in_(targets)):
                    target = targets[row.id]
                    price = prices.get(target["cg_id"])
                    # La posición pudo editarse mientras se consultaba la API
                    if (row.symbol, row.coin_id, row.coingecko_id) != target["original"]:
                        continue
                    if not price:
                        log.warning("[Crypto Refresh] '%s' (ID: %s) sin cotización.", target["symbol"], target["cg_id"])
                        continue
                    row.coingecko_id = target["cg_id"]
                    row.last_price_usd = price["usd"]
                    row.last_price_eur = price["eur"]
                    changes = {"1d": price["change_24h"], **long_changes.get(target["cg_id"], {})}
                    row.price_changes_json = json.dumps({k: v for k, v in changes.items() if v is not None})
                    row.prices_updated_at = now_dt
                    history.append(_crypto_history_row(row, now_dt.strftime("%Y-%m-%d")))
                    updated += 1
                _save_price_history(session, history)
            log.info("[Crypto Refresh] %s de %s posiciones actualizadas.", updated, len(targets))
        except Exception:
            log.exception("[Crypto Refresh] Error al actualizar precios")


def _crypto_history_row(c: CryptoInvestment, day: str) -> PriceHistory:
    return PriceHistory(
        asset_type="crypto",
        asset_key=resolve_coingecko_id(c),
        day=day,
        price_eur=c.last_price_eur,
        price_usd=c.last_price_usd,
        source="coingecko",
    )


def _skin_history_row(s: SkinInvestment, day: str) -> PriceHistory:
    pos = _skin_position(s)
    return PriceHistory(
        asset_type="skin",
        asset_key=resolve_exact_market_hash_name(s),
        day=day,
        price_eur=pos["price"],
        steam_price_eur=s.last_steam_price,
        source=pos["source"],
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
        rows = [
            build(item, item.prices_updated_at.strftime("%Y-%m-%d"))
            for model, build in ((CryptoInvestment, _crypto_history_row), (SkinInvestment, _skin_history_row))
            for item in session.query(model).filter(model.prices_updated_at.isnot(None))
        ]
        _save_price_history(session, rows)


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
    rows = (
        session.query(PriceHistory)
        .filter(PriceHistory.asset_type == "skin", PriceHistory.day.between(first_day, last_day))
        .order_by(PriceHistory.day)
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


def _skin_changes(key: str, pos: dict, steam_price: Optional[Decimal], references: SkinReferences) -> dict:
    """Variación por período: {"1d": {"pct", "steam_pct"}}. Steam sirve para contrastar la de otro mercado."""
    changes = {}
    for period, rows in references.periods.items():
        before = rows.get(key)
        # Si el precio viene ahora de otro mercado, la diferencia no es una subida ni una bajada
        if not before or before.source != pos["source"] or not pos["price"]:
            continue
        steam_pct = None if pos["source"] == "steam" else _pct_change(steam_price, before.steam_price_eur)
        changes[period] = {"pct": _pct_change(pos["price"], before.price_eur), "steam_pct": steam_pct}
    return changes


def _crypto_changes(c: CryptoInvestment) -> dict:
    """Variación por período según CoinGecko. Se descarta si el precio lleva más de un día sin actualizarse."""
    if not c.prices_updated_at or datetime.utcnow() - c.prices_updated_at > timedelta(days=1):
        return {}
    return {
        period: {"pct": pct, "steam_pct": None}
        for period, pct in _load_json_dict(c.price_changes_json).items()
        if pct > -100
    }


def _load_json_dict(raw: Optional[str]) -> dict:
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _known_skin_prices(lots: list[SkinInvestment]) -> dict:
    """
    Lo guardado de una skin entre todas sus compras: de cada mercado, el dato más reciente. Los precios, como float:
    se contrastan con los que llegan de los mercados.
    """
    newest: dict[str, tuple] = {}
    pending: dict[str, dict] = {}
    for lot in lots:
        dates = lot.price_dates
        for market, price in lot.market_prices.items():
            # Sin fecha es un precio guardado antes de anotarla: vale menos que cualquiera que la tenga
            age = (market in dates, dates.get(market) or lot.prices_updated_at or datetime.min)
            if market not in newest or age > newest[market][0]:
                newest[market] = (age, price)
        for market, reading in _load_json_dict(lot.pending_prices_json).items():
            if market not in pending or reading["first_seen"] < pending[market]["first_seen"]:
                pending[market] = reading
    return {
        "prices": {market: float(price) for market, (_, price) in newest.items()},
        "dates": {market: moment for market, ((has_date, moment), _) in newest.items() if has_date},
        "pending": pending,
        "updated_at": max((lot.prices_updated_at for lot in lots if lot.prices_updated_at), default=None),
    }


def _keep_newer(prices: dict, saved: dict) -> dict:
    """
    Otro refresco de la misma skin pudo guardar sus precios mientras este consultaba: de cada mercado, vale el
    dato más reciente. prices es lo que devuelve get_unified_skin_prices; saved, _known_skin_prices.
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


def _update_skin_prices(force: bool, ids: Optional[list[int]]):
    with SessionLocal() as session:
        # Primero las que llevan más tiempo sin precio: un mercado puede cortar las consultas a medias
        rows = sorted(
            _rows_to_refresh(session, "skins", force, ids), key=lambda s: s.prices_updated_at or datetime.min
        )
        # El precio es del artículo: se actualiza a la vez en todas sus compras
        lots: dict[str, list[SkinInvestment]] = {resolve_exact_market_hash_name(s): [] for s in rows}
        for s in session.query(SkinInvestment).all() if lots else []:
            if (name := resolve_exact_market_hash_name(s)) in lots:
                lots[name].append(s)
        known = {name: _known_skin_prices(same) for name, same in lots.items()}
    if not known:
        return

    prices = api_client.get_unified_skin_prices(list(known), known)

    now_dt = datetime.utcnow()
    updated = total = 0
    history = []
    with SessionLocal.begin() as session:
        # La posición pudo editarse mientras se consultaban las APIs: cuenta su nombre actual
        lots = {name: [] for name in prices}
        for row in session.query(SkinInvestment).all():
            if (name := resolve_exact_market_hash_name(row)) in lots:
                lots[name].append(row)
        saved = {name: _known_skin_prices(same) for name, same in lots.items()}
        for name, row in ((name, row) for name, same in lots.items() for row in same):
            data = _keep_newer(prices[name], saved[name])
            total += 1
            row.last_csfloat_price = data["precio_csfloat"] or row.last_csfloat_price
            row.last_steam_price = data["precio_steam"] or row.last_steam_price
            row.last_skinport_price = data["precio_skinport"] or row.last_skinport_price
            if data["external_prices"]:
                row.external_prices_json = json.dumps(data["external_prices"])
            row.pending_prices_json = json.dumps(data["pending"]) if data["pending"] else None
            dates = {market: day.isoformat() for market, day in data["dates"].items()}
            row.price_dates_json = json.dumps(dates) if dates else None
            # Solo cuenta como actualizado si alguna API confirmó el precio de valoración
            if data["fresh"]:
                row.prices_updated_at = now_dt
                history.append(_skin_history_row(row, now_dt.strftime("%Y-%m-%d")))
                updated += 1
            else:
                row.prices_updated_at = saved[name]["updated_at"]
        _save_price_history(session, history)
    log.info("[Skins Refresh] %s de %s skins con precio confirmado.", updated, total)


def refresh_skin_prices(force: bool = False, ids: Optional[list[int]] = None):
    """Actualiza precios de skins. Las altas y ediciones (ids) no esperan al refresco completo."""
    try:
        if ids is not None:
            _update_skin_prices(force, ids)
        else:
            with _refresh_locks["skins"]:
                _update_skin_prices(force, None)
    except Exception:
        log.exception("[Skins Refresh] Error al actualizar precios")


# ------------------------------------------------------------------------------
# Coste y valoración
# ------------------------------------------------------------------------------


def backfill_buy_fx_rates() -> None:
    """
    Fija el cambio USD->EUR de las posiciones sin él, marcándolo como estimado. Desde ese momento
    su coste en EUR deja de moverse con el dólar; al indicar la fecha de compra se usa el real.
    """
    with SessionLocal() as session:
        missing = session.query(CryptoInvestment).filter(CryptoInvestment.buy_fx_rate.is_(None)).all()
        if not missing:
            return
        setting = session.get(AppSetting, "usd_eur_rate")
        rate = setting.value if setting else fetch_fresh_usd_to_eur_rate()
        rate = exact(rate) if rate else None
        if not rate or rate <= 0:
            log.warning("[FX Rate] Sin cambio real disponible: el coste histórico se fijará en el próximo arranque.")
            return
        for c in missing:
            c.buy_fx_rate = rate
            c.buy_fx_estimated = True
        session.commit()
        log.info("[FX Rate] Coste en EUR fijado para %s posiciones con un cambio estimado.", len(missing))


def crypto_buy_price_eur(c: CryptoInvestment, fx_rate: Decimal) -> Decimal:
    """Coste unitario en EUR con el cambio del día de la compra."""
    return unit_cost_eur(c.buy_price, c.buy_fx_rate, fx_rate)


def _crypto_position(c: CryptoInvestment, fx_rate: Decimal) -> dict:
    price_usd = c.last_price_usd or Decimal(0)
    price_eur = c.last_price_eur or price_usd * fx_rate
    buy_eur = crypto_buy_price_eur(c, fx_rate)
    return {
        "price_usd": price_usd,
        "price_eur": price_eur,
        "buy_eur": buy_eur,
        "valuation": value_position(price_eur, buy_eur, c.amount, c.fee_eur or Decimal(0)),
    }


def _skin_position(s: SkinInvestment) -> dict:
    external = s.external_prices
    price, source = pick_skin_price(
        s.last_csfloat_price, s.last_steam_price, external, s.last_skinport_price,
        expired_markets(s.price_dates, datetime.utcnow()),
    )
    return {
        "external": external,
        "price": price,
        "source": source,
        "valuation": value_position(price, s.buy_price, s.amount, s.fee_eur or Decimal(0)),
    }


def iso_utc(value: Optional[datetime]) -> Optional[str]:
    """SQLite guarda UTC sin zona: se añade 'Z' para que el navegador lo convierta a hora local."""
    return value.isoformat() + "Z" if value else None


def _is_price_stale(kind: str, price: Decimal, updated_at: Optional[datetime]) -> bool:
    """True si se muestra un precio antiguo. Sin cotización no hay precio que envejezca."""
    if price <= 0:
        return False
    return updated_at is None or datetime.utcnow() - updated_at > PRICE_STALE_AFTER[kind]


def build_active_positions(session, fx_rate: Decimal, references: SkinReferences = SkinReferences()):
    """
    Serializa las posiciones activas. Compartido entre GET /api/inversiones y GET /api/export/csv.
    - price_changes: variación del precio de mercado por período.
    - previous_price_eur: precio de referencia para la variación de hoy. En criptomonedas, el de
      hace 24 h; en skins, el de references.previous_day en el mismo mercado. Si la posición se
      compró después, el de compra. None si no se conoce.
    """
    today = datetime.utcnow().strftime("%Y-%m-%d")
    previous_day = references.previous_day

    crypto_list = []
    for c in session.query(CryptoInvestment).all():
        pos = _crypto_position(c, fx_rate)
        valuation = pos["valuation"]
        changes = _crypto_changes(c)
        if c.buy_date and c.buy_date >= today:
            previous_price = pos["buy_eur"]
        else:
            previous_price = pos["price_eur"] / (1 + exact(changes["1d"]["pct"]) / 100) if "1d" in changes else None
        crypto_list.append({
            "id": c.id,
            "asset_key": resolve_coingecko_id(c),
            "asset_name": c.symbol.strip().upper(),
            "coin_id": c.coin_id,
            "coingecko_id": c.coingecko_id,
            "symbol": c.symbol,
            "amount": c.amount,
            "buy_price": c.buy_price,
            "buy_price_eur": shown(pos["buy_eur"], 10),
            "paid_price_eur": c.paid_price_eur,
            "buy_fx_rate": c.buy_fx_rate,
            "buy_fx_estimated": bool(c.buy_fx_estimated),
            "buy_date": c.buy_date,
            "fee_eur": c.fee_eur or Decimal(0),
            "current_price_usd": shown(pos["price_usd"], 10),
            "current_price_eur": shown(pos["price_eur"], 10),
            "previous_price_eur": previous_price,
            "price_changes": changes,
            "prices_updated_at": iso_utc(c.prices_updated_at),
            "price_stale": _is_price_stale("crypto", pos["price_eur"], c.prices_updated_at),
            "total_invested_eur": shown(valuation.invested),
            "total_value_eur": shown(valuation.value),
            "pnl_eur": shown(valuation.profit),
            "pnl_percentage": shown(valuation.profit_percentage),
        })

    def rounded(value):
        return shown(value) if value is not None else None

    skin_list = []
    for s in session.query(SkinInvestment).all():
        pos = _skin_position(s)
        valuation = pos["valuation"]
        key = resolve_exact_market_hash_name(s)
        if previous_day and s.buy_date and s.buy_date > previous_day:
            previous_price = s.buy_price
        else:
            before = references.previous.get(key)
            # Si el precio viene ahora de otro mercado, la diferencia no es una subida ni una bajada
            previous_price = before.price_eur if before and before.source == pos["source"] else None
        skin_list.append({
            "id": s.id,
            "asset_key": key,
            "asset_name": s.full_market_hash_name,
            "market_hash_name": s.market_hash_name,
            "wear": s.wear,
            "float_value": s.float_value,
            "amount": s.amount,
            "buy_price_eur": s.buy_price,  # sin redondear: el formulario de edición lo devuelve
            "buy_date": s.buy_date,
            "fee_eur": s.fee_eur or Decimal(0),
            "precio_csfloat": rounded(s.last_csfloat_price),
            "precio_steam": rounded(s.last_steam_price),
            "precio_skinport": rounded(s.last_skinport_price),
            "external_prices": pos["external"],
            "price_steam_eur": rounded(s.last_steam_price) or Decimal(0),
            "price_real_eur": shown(pos["price"]),
            "price_source": pos["source"],
            "previous_price_eur": previous_price,
            "price_changes": _skin_changes(key, pos, s.last_steam_price, references),
            "prices_updated_at": iso_utc(s.prices_updated_at),
            "price_stale": _is_price_stale("skins", pos["price"], s.prices_updated_at),
            "total_invested_eur": shown(valuation.invested),
            "total_value_eur": shown(valuation.value),
            "pnl_eur": shown(valuation.profit),
            "pnl_percentage": shown(valuation.profit_percentage),
        })

    return crypto_list, skin_list


def build_stablecoins(session, fx_rate: Decimal) -> list[dict]:
    """Saldos de monedas estables, valorados a la par con su divisa, de mayor a menor."""
    balances = []
    for b in session.query(StablecoinBalance).all():
        price_eur = Decimal(1) if b.symbol in EURO_STABLECOINS else fx_rate
        balances.append({
            "id": b.id,
            "symbol": b.symbol,
            "amount": b.amount,
            "location": b.location,
            "price_eur": shown(price_eur, 6),
            "value_eur": shown(b.amount * price_eur),
        })
    return sorted(balances, key=lambda b: b["value_eur"], reverse=True)


def compute_portfolio_metrics(session, fx_rate: Decimal) -> dict:
    """
    Totales brutos en EUR de posiciones activas y PnL realizado. Las monedas estables suman lo mismo
    al valor y a lo invertido en cripto: no generan PnL.
    """
    stable_value = sum((b["value_eur"] for b in build_stablecoins(session, fx_rate)), Decimal(0))
    cryptos = total(_crypto_position(c, fx_rate)["valuation"] for c in session.query(CryptoInvestment))
    crypto = total([cryptos, Valuation(stable_value, stable_value)])
    skins = total(_skin_position(s)["valuation"] for s in session.query(SkinInvestment))
    return {
        "crypto": crypto,
        "skins": skins,
        "total": total([crypto, skins]),
        # En Python: SQLite sumaría los textos como float
        "realized_pnl": sum((pnl for (pnl,) in session.query(RealizedTrade.pnl_eur)), Decimal(0)),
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


def _was_emptied(session) -> bool:
    """True si no queda ninguna posición y antes las hubo."""
    holdings = (CryptoInvestment, SkinInvestment, StablecoinBalance)
    return not any(session.query(m.id).first() for m in holdings) and bool(session.query(PortfolioSnapshot.id).first())


def record_daily_snapshot(db=None):
    """
    Registra o actualiza el snapshot diario e intradía del patrimonio en SQLite (portfolio_snapshots).
    Protegido con snapshot_lock para evitar escrituras concurrentes.
    Un valor 0 solo se guarda si la cartera se ha vaciado; con posiciones, es que falta su precio.
    """
    with snapshot_lock:
        own_session = db is None
        session = SessionLocal() if own_session else db
        try:
            fx_rate = get_usd_to_eur_rate(session)
            metrics = compute_portfolio_metrics(session, fx_rate)

            total_value_eur = shown(metrics["total"].value)
            if total_value_eur <= 0 and not _was_emptied(session):
                return

            total_invested_eur = shown(metrics["total"].invested)
            crypto_value_eur = shown(metrics["crypto"].value)
            skins_value_eur = shown(metrics["skins"].value)
            realized_pnl_eur = shown(metrics["realized_pnl"])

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
                existing.min_value_eur = shown(min(current_min, total_value_eur))
                existing.max_value_eur = shown(max(current_max, total_value_eur))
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
        finally:
            if own_session:
                session.close()

