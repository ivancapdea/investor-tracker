"""
Precio de cada skin, a partir de lo que dice cada mercado.

Skinport y Waxpeer dan todo su catálogo de una vez; CSFloat y Steam, una skin por consulta. steamwebapi.com solo se usa si
falta el de Steam. Cada lectura se contrasta con los demás mercados antes de darla por buena.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional

import proveedores
from dominio.precios import expired_markets, filter_anomaly, is_abrupt, pick_skin_price
from proveedores.cliente import Price
from proveedores.mercados import is_excluded_market
from registro import log

_LABELS = {"csfloat": "CSFloat", "steam": "Steam"}


def unified_prices(names: list[str], known: dict[str, dict], usd_to_eur: float) -> dict[str, dict]:
    """
    Precios en EUR de cada skin. known contiene lo guardado: {"prices": {mercado: precio}, "dates": {mercado: momento en
    que respondió}, "pending": {mercado: lectura dudosa}}.
    'fresh' indica si el precio de valoración procede de una respuesta reciente (False cuando se conserva el guardado).
    """
    # En el orden recibido: si un mercado limita las consultas, importa cuáles van primero
    names = list(dict.fromkeys(name.strip() for name in names if name and name.strip()))
    if not names:
        return {}

    sources = proveedores.current
    started = datetime.utcnow()
    with ThreadPoolExecutor(max_workers=2) as pool:
        for download in [pool.submit(sources.skinport.refresh), pool.submit(sources.waxpeer.refresh)]:
            download.result()

    results = {}
    for name in names:
        try:
            readings = _readings(sources, name, usd_to_eur, started)
            results[name] = _contrast(name, readings, known.get(name) or {"prices": {}, "dates": {}, "pending": {}})
        except Exception:
            # Un fallo con una skin no debe dejar sin precio a las demás
            log.exception("[Skins] Error al consultar '%s'", name)
    return results


def _readings(sources: proveedores.Providers, name: str, usd_to_eur: float, started: datetime) -> dict[str, tuple[float, bool]]:
    """{mercado: (precio en EUR, si es una respuesta reciente y no un respaldo)}."""
    found: dict[str, tuple[float, bool]] = {}

    def add(market: str, price: Optional[Price]) -> None:
        eur = round(price.in_eur(usd_to_eur), 2) if price else 0
        if eur > 0:
            found[market] = eur, price.is_fresh

    add("csfloat", sources.csfloat.price(name, started))
    add("Skinport", sources.skinport.price(name))
    add("Waxpeer", sources.waxpeer.price(name))
    add("steam", sources.steam.price(name, started) or sources.skinport.steam_reference(name) or sources.steam.last_price(name))
    if "steam" not in found:
        for market, price in sources.steamwebapi.prices(name).items():
            if market not in found:
                add(market, price)
    return found


def _contrast(name: str, found: dict[str, tuple[float, bool]], saved: dict) -> dict:
    """Une las lecturas de ahora con lo guardado, sin las que parezcan un error."""
    stored = {
        market: round(price, 2) for market, price in saved["prices"].items()
        if market in _LABELS or not is_excluded_market(market)
    }
    # Un precio guardado sin fecha cuenta desde ahora
    now = datetime.utcnow()
    dates = {market: saved["dates"].get(market, now) for market in stored}

    live = {market for market, (_, is_live) in found.items() if is_live}
    # Un respaldo no aporta nada si ya hay un precio guardado, y no puede confirmar una lectura dudosa
    readings = {market: price for market, (price, _) in found.items() if market in live or market not in stored}

    # Cada lectura se contrasta con lo que se sabe de los demás mercados
    pending = dict(saved["pending"])
    old = expired_markets(dates, now)
    known = {market: price for market, price in stored.items() if market not in old} | readings
    prices = dict(stored)
    confirmed = set()
    for market, price in readings.items():
        others = [p for other, p in known.items() if other != market]
        last = stored.get(market)
        accepted, pending[market] = filter_anomaly(price, last, pending.get(market), others, now=time.time())
        label = _LABELS.get(market, market)
        if pending[market]:
            log.warning("[%s] Precio dudoso para '%s': no se usa hasta confirmarlo.", label, name)
        elif last and is_abrupt(price, last):
            log.info("[%s] Cambio abrupto confirmado para '%s'.", label, name)
        if accepted:
            prices[market] = accepted
            dates.setdefault(market, now)
        if pending[market] is None and market in live:
            confirmed.add(market)
            dates[market] = now

    external = {market: price for market, price in prices.items() if market not in _LABELS}
    price, source = pick_skin_price(
        prices.get("csfloat"), prices.get("steam"), external, prices.get("Skinport"), expired_markets(dates, now)
    )
    return {
        "precio_csfloat": prices.get("csfloat"),
        "precio_steam": prices.get("steam"),
        "precio_skinport": prices.get("Skinport"),
        "external_prices": external,
        "precio_real": round(price, 2),
        "pending": {market: reading for market, reading in pending.items() if reading},
        "dates": dates,
        "fresh": bool(confirmed & external.keys()) if source == "external" else source in confirmed,
    }
