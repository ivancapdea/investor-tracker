"""
Histórico largo de precios para la ficha de un activo.

Las criptomonedas salen de los precios diarios públicos de Binance y KuCoin (CoinGecko solo da gratis
el último año) y las skins, de las ventas de CSFloat. Lo descargado se guarda en cache/, fuera de la
base de datos: se puede borrar en cualquier momento y no ocupa sitio en las copias de seguridad.
"""
import hashlib
import json
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Callable, Optional

import proveedores
from database import DB_PATH
from proveedores.cliente import DailyPrices
from registro import log
from services.exchange import rates_on

CACHE_DIR = DB_PATH.parent / "cache"
CACHE_SECONDS = 6 * 3600
# Si no llega a la fecha pedida: puede que un exchange no respondiera
RETRY_SECONDS = 15 * 60
# Días anteriores a la primera compra que se muestran, y mínimo si es reciente o no tiene fecha
DAYS_BEFORE_FIRST_BUY = 30
MIN_DAYS = 365
# Un histórico que empieza hasta estos días tarde se da por completo
START_TOLERANCE = timedelta(days=7)
# Un símbolo puede ser de otra moneda en un exchange: el último precio debe parecerse al actual
MAX_PRICE_DIFFERENCE = 0.25
MAX_DAYS_WITHOUT_PRICE = 7

# Ventas de una skin que no representan su precio: unidades con pegatinas o float raros, o errores
MAX_SALE_RATIO = 3
NEARBY_SALES = 7

# Símbolo en los exchanges de las monedas que cambiaron de nombre 1:1, del actual al más antiguo
RENAMED_TICKERS = {
    "sonic-3": ["S", "FTM"],
    "render-token": ["RENDER", "RNDR"],
    "polygon-ecosystem-token": ["POL", "MATIC"],
}

Prices = dict[str, float]

_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


def _to_eur(daily: DailyPrices) -> Prices:
    if daily.currency == "EUR":
        return daily.prices
    rates = rates_on(daily.prices)
    return {day: price * rates[day] for day, price in daily.prices.items() if day in rates and price > 0}


def _covers(prices: Prices, start: date) -> bool:
    return min(prices) <= (start + START_TOLERANCE).isoformat()


def _is_same_coin(prices: Prices, current_price_eur: float) -> bool:
    """False si el par ya no cotiza o su precio no es el de esta moneda."""
    last_day = max(prices)
    if date.fromisoformat(last_day) < datetime.now(timezone.utc).date() - timedelta(days=MAX_DAYS_WITHOUT_PRICE):
        return False
    return current_price_eur > 0 and abs(prices[last_day] / current_price_eur - 1) <= MAX_PRICE_DIFFERENCE


def _exchange_prices(
    fetch: Callable[[str, date], DailyPrices], tickers: list[str], start: date, current_price_eur: float
) -> Prices:
    """Precios en EUR de un exchange, unidos a los del nombre anterior de la moneda si lo tuvo."""
    prices = _to_eur(fetch(tickers[0], start))
    if not prices or not _is_same_coin(prices, current_price_eur):
        return {}
    for ticker in tickers[1:]:
        if min(prices) <= start.isoformat():
            break
        prices = _to_eur(fetch(ticker, start)) | prices
    return prices


def _download_crypto(cg_id: str, symbol: str, start: date, current_price_eur: float) -> tuple[Prices, list[str]]:
    tickers = RENAMED_TICKERS.get(cg_id, [symbol])
    current = proveedores.current
    sources = {
        "binance": lambda: _exchange_prices(current.binance.daily, tickers, start, current_price_eur),
        "kucoin": lambda: _exchange_prices(current.kucoin.daily, tickers, start, current_price_eur),
        "coingecko": lambda: _to_eur(current.coingecko.daily(cg_id)),
    }
    prices: Prices = {}
    used = []
    for name, load in sources.items():
        if prices and _covers(prices, start):
            break
        found = load()
        # Un día ya conocido no se cambia: cada fuente solo rellena lo que falta
        if found.keys() - prices.keys():
            prices = found | prices
            used.append(name)
    return prices, used


def _cache_path(asset_type: str, key: str):
    return CACHE_DIR / f"{asset_type}_{hashlib.sha256(key.encode()).hexdigest()[:24]}.json"


def _read_cache(path) -> Optional[dict]:
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        return cached if cached["prices"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_cache(path, data: dict) -> None:
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(data), encoding="utf-8")
        partial.replace(path)
    except OSError as e:
        log.warning("[Histórico] No se pudo guardar la descarga: %s", type(e).__name__)


def without_unusual_sales(prices: Prices) -> Prices:
    """Quita los días cuyo precio se aleja mucho del de los días con ventas más cercanos."""
    values = list(prices.values())

    def is_usual(i: int) -> bool:
        nearby = values[max(0, i - NEARBY_SALES):i] + values[i + 1:i + 1 + NEARBY_SALES]
        return len(nearby) < NEARBY_SALES or 1 / MAX_SALE_RATIO <= values[i] / median(nearby) <= MAX_SALE_RATIO

    return {day: price for i, (day, price) in enumerate(prices.items()) if is_usual(i)}


def first_day(buy_dates: list[str]) -> date:
    """Día desde el que interesa el precio de una criptomoneda comprada en esas fechas."""
    today = datetime.now(timezone.utc).date()
    first_buy = date.fromisoformat(min(buy_dates)) if buy_dates else today
    return min(first_buy - timedelta(days=DAYS_BEFORE_FIRST_BUY), today - timedelta(days=MIN_DAYS))


def load_prices(
    asset_type: str, key: str, symbol: str = "", start: date = date.min, current_price_eur: float = 0.0
) -> tuple[Prices, list[str]]:
    """
    Precios diarios en EUR de un activo y las fuentes usadas. Descarga como mucho cada CACHE_SECONDS;
    si las fuentes fallan, devuelve lo último descargado. Vacío si no hay nada.
    """
    path = _cache_path(asset_type, key)
    with _locks[path.name]:
        cached = _read_cache(path)
        if cached and cached["start"] <= start.isoformat():
            is_complete = asset_type == "skin" or _covers(cached["prices"], start)
            if time.time() - cached["fetched_at"] < (CACHE_SECONDS if is_complete else RETRY_SECONDS):
                return cached["prices"], cached["sources"]

        if asset_type == "crypto":
            prices, sources = _download_crypto(key, symbol, start, current_price_eur)
        else:
            prices, sources = _to_eur(proveedores.current.csfloat.daily(key)), ["csfloat"]
        if not prices:
            return (cached["prices"], cached["sources"]) if cached else ({}, [])

        if cached:
            # Conserva lo que la fuente haya dejado de dar
            prices = cached["prices"] | prices
            sources = list(dict.fromkeys(sources + cached["sources"]))
        prices = {day: float(f"{price:.6g}") for day, price in sorted(prices.items())}
        _write_cache(path, {
            "key": key, "start": start.isoformat(), "fetched_at": time.time(), "sources": sources, "prices": prices,
        })
        return prices, sources
