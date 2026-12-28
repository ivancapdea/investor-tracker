"""
Gestor unificado de cotizaciones externas y tipo de cambio USD/EUR.
Encapsula las llamadas HTTP con soporte curl_cffi (bypass TLS de Cloudflare),
cachés en memoria con TTL, circuit breakers y filtrado de anomalías.
"""

import os
import re
import time
import threading
import urllib.parse
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Any, Optional, Dict, Iterable, List
from dotenv import load_dotenv

from database import SessionLocal, AppSetting
from registro import log

# Intentar usar curl_cffi para bypass de Cloudflare TLS; caer a requests estándar si no está instalado
try:
    from curl_cffi import requests as cf_requests
    _USE_CURL_CFFI = True
except ImportError:
    import requests as cf_requests  # type: ignore[no-redef]
    _USE_CURL_CFFI = False
    log.warning("[APIManager] 'curl_cffi' no está instalado: se usa 'requests'.")

load_dotenv()

# ==============================================================================
# Constantes Globales, TTLs, URLs Base y Mapeos
# ==============================================================================

TIPO_CAMBIO_USD_EUR = 0.92
FX_CACHE_TTL_HOURS = 12
FX_RETRY_SECONDS = 300               # Espera tras un fallo de los proveedores de cambio
MARKET_CACHE_TTL_SECONDS = 600       # 10 minutos
COINGECKO_RATE_LIMIT_COOLDOWN = 60   # 60 segundos tras HTTP 429
STEAMWEBAPI_BLOCK_SECONDS = 86400    # 24 horas tras HTTP 402/429
ANOMALY_RATIO = 1 / 0.15             # Bajar más de un 85 %, o subir en la misma proporción (×6,7)
ANOMALY_CONFIRM_SECONDS = 1800       # La segunda lectura debe llegar al menos 30 minutos después
ANOMALY_CONFIRM_TOLERANCE = 0.5      # y parecerse a la primera (±50%)
PRICE_MAX_AGE = timedelta(days=7)    # Sin confirmarse en este plazo, un precio de CSFloat cede ante otro reciente

# URLs base de proveedores externos
FRANKFURTER_API_URL = "https://api.frankfurter.dev/v1/latest?from=USD&to=EUR"
FRANKFURTER_HISTORY_URL = "https://api.frankfurter.dev/v1/{period}?from=USD&to=EUR"
OPEN_ER_API_URL = "https://open.er-api.com/v6/latest/USD"
COINGECKO_SEARCH_URL = "https://api.coingecko.com/api/v3/search"
COINGECKO_PRICE_URL = "https://api.coingecko.com/api/v3/simple/price"
COINGECKO_MARKETS_URL = "https://api.coingecko.com/api/v3/coins/markets"
COINGECKO_CHART_URL = "https://api.coingecko.com/api/v3/coins/{cg_id}/market_chart"
# Datos públicos de mercado, sin cuenta ni clave
BINANCE_KLINES_URL = "https://data-api.binance.vision/api/v3/klines"
KUCOIN_CANDLES_URL = "https://api.kucoin.com/api/v1/market/candles"
SKINPORT_ITEMS_URL = "https://api.skinport.com/v1/items"
WAXPEER_PRICES_URL = "https://api.waxpeer.com/v1/prices?game=csgo"
CSFLOAT_LISTINGS_URL = "https://csfloat.com/api/v1/listings"
# La usa la propia web de CSFloat, pero no está documentada: puede cambiar sin aviso
CSFLOAT_SALES_URL = "https://csfloat.com/api/v1/history/{name}/graph"
STEAM_PRICEOVERVIEW_URL = "https://steamcommunity.com/market/priceoverview/"
STEAMWEBAPI_ITEM_URL = "https://www.steamwebapi.com/steam/api/item"

# Mapeo verificado de tickers a IDs oficiales de CoinGecko
VERIFIED_CG_MAP: Dict[str, str] = {
    "BTC": "bitcoin",
    "BITCOIN": "bitcoin",
    "ETH": "ethereum",
    "ETHEREUM": "ethereum",
    "LINK": "chainlink",
    "CHAINLINK": "chainlink",
    "RUNE": "thorchain",
    "THORCHAIN": "thorchain",
    "DOT": "polkadot",
    "POLKADOT": "polkadot",
    "XRP": "ripple",
    "RIPPLE": "ripple",
    "HBAR": "hedera-hashgraph",
    "HEDERA": "hedera-hashgraph",
    "DAG": "constellation-labs",
    "CONSTELLATION": "constellation-labs",
    "CONSTELLATION-LABS": "constellation-labs",
    "VRA": "verasity",
    "VERASITY": "verasity",
    "SONIC": "sonic-3",
    "SONIC-3": "sonic-3",
    "FTM": "fantom",
    "FANTOM": "fantom",
    "NEAR": "near",
    "AVAX": "avalanche-2",
    "AVALANCHE": "avalanche-2",
    "RENDER": "render-token",
    "RNDR": "render-token",
    "ONDO": "ondo-finance",
    "XLM": "stellar",
    "STELLAR": "stellar",
    "ASTER": "aster-2",
    "ASTER-2": "aster-2",
    "HYPE": "hyperliquid",
    "HYPERLIQUID": "hyperliquid",
    "SOL": "solana",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "BNB": "binancecoin",
    "SUI": "sui",
    "MATIC": "matic-network",
    "POL": "polygon-ecosystem-token",
}

EXCLUDED_MARKET_KEYS = {
    "steam",
    "steammarket",
    "steamcommunity",
    "csfloat",
    "float",
    "minexterno",
    "minexternal",
    "externalmin",
    "externo",
    "real",
    "minimo",
}

CANONICAL_MARKET_NAMES: Dict[str, str] = {
    "buff": "Buff163",
    "buff163": "Buff163",
    "buffmarket": "Buff Market",
    "skinport": "Skinport",
    "dmarket": "DMarket",
    "waxpeer": "Waxpeer",
    "bitskins": "BitSkins",
    "skinbaron": "SkinBaron",
    "csmoney": "CS.Money",
    "gamerpay": "GamerPay",
    "shadowpay": "ShadowPay",
    "swapgg": "Swap.gg",
    "lisskins": "Lis-Skins",
    "youpin": "Youpin898",
    "youpin898": "Youpin898",
    "cmarket": "CS Market",
    "marketcsgo": "MarketCSGO",
    "haloskins": "HaloSkins",
}

_fx_lock = threading.Lock()
_fx_history: Dict[str, float] = {}
_fx_retry_at: float = 0.0


def _utc_day(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")


def _utc_timestamp(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())


# ==============================================================================
# Funciones Auxiliares de Tipo de Cambio, Parsing y Normalización
# ==============================================================================


def fetch_fresh_usd_to_eur_rate() -> Optional[float]:
    """
    Consulta la tasa USD -> EUR desde Frankfurter API con fallback a Open ER-API.
    Retorna None si ambos proveedores fallan.
    """
    providers = [
        ("Frankfurter API", FRANKFURTER_API_URL),
        ("Open ER-API", OPEN_ER_API_URL),
    ]
    for name, url in providers:
        try:
            res = cf_requests.get(url, timeout=6)
            if res.status_code == 200:
                data = res.json()
                rate = float(data.get("rates", {}).get("EUR", 0.0))
                if rate > 0:
                    return round(rate, 6)
        except Exception as exc:
            log.warning("[FX Rate] Error consultando %s: %s", name, type(exc).__name__)
    return None


def get_usd_to_eur_rate(db=None, force: bool = False) -> float:
    """
    Devuelve la tasa de cambio dinámica USD -> EUR protegida con threading.Lock()
    y cacheada en SQLite (app_settings) con TTL de 12 horas.
    """
    global _fx_retry_at
    with _fx_lock:
        close_session = db is None
        session = SessionLocal() if close_session else db

        try:
            setting = session.query(AppSetting).filter(AppSetting.key == "usd_eur_rate").first()

            if setting and not force and setting.updated_at:
                now = datetime.now(timezone.utc) if setting.updated_at.tzinfo else datetime.utcnow()
                elapsed_hours = (now - setting.updated_at).total_seconds() / 3600.0
                if elapsed_hours < FX_CACHE_TTL_HOURS:
                    try:
                        cached_val = float(setting.value)
                        if cached_val > 0:
                            return cached_val
                    except ValueError:
                        pass

            fresh_rate = None
            if time.monotonic() >= _fx_retry_at:
                fresh_rate = fetch_fresh_usd_to_eur_rate()
                if not fresh_rate:
                    _fx_retry_at = time.monotonic() + FX_RETRY_SECONDS
            now_dt = datetime.utcnow()

            if fresh_rate and fresh_rate > 0:
                if setting:
                    setting.value = str(fresh_rate)
                    setting.updated_at = now_dt
                else:
                    setting = AppSetting(key="usd_eur_rate", value=str(fresh_rate), updated_at=now_dt)
                    session.add(setting)
                session.commit()
                log.info("[FX Rate] Cambio USD -> EUR actualizado.")
                return fresh_rate

            if setting:
                try:
                    val = float(setting.value)
                    if val > 0:
                        return val
                except ValueError:
                    pass

            return TIPO_CAMBIO_USD_EUR
        except Exception:
            log.exception("[FX Rate] Error al obtener el tipo de cambio")
            return TIPO_CAMBIO_USD_EUR
        finally:
            if close_session and session:
                session.close()


def is_usd_to_eur_rate_recent(session) -> bool:
    """False si no hay cambio guardado o tiene más de un día: no sirve como el cambio de hoy."""
    setting = session.query(AppSetting).filter(AppSetting.key == "usd_eur_rate").first()
    if not setting or not setting.updated_at:
        return False
    return datetime.utcnow() - setting.updated_at < timedelta(days=1)


def get_usd_to_eur_rates_on(days: Iterable[str]) -> Dict[str, float]:
    """
    Tasa USD -> EUR de cada día ('YYYY-MM-DD'), o del último día hábil anterior, con una sola
    consulta para todos. Omite los días que no se puedan consultar.
    """
    wanted = set(days)
    pending = sorted(wanted - _fx_history.keys())
    found: Dict[str, float] = {}
    if pending:
        # Margen para que un primer día festivo tenga un día hábil anterior
        start = date.fromisoformat(pending[0]) - timedelta(days=10)
        series = _fetch_fx_series(f"{start}..{pending[-1]}")
        quoted = sorted(series)
        for day in pending:
            position = bisect_right(quoted, day)
            if position:
                found[day] = series[quoted[position - 1]]
        # El cambio de los últimos días aún puede variar: solo se memoriza el histórico
        settled = (date.today() - timedelta(days=1)).isoformat()
        _fx_history.update({day: rate for day, rate in found.items() if day < settled})
    return {day: _fx_history[day] for day in wanted if day in _fx_history} | found


def _fetch_fx_series(period: str) -> Dict[str, float]:
    """Tasas USD -> EUR de los días hábiles de un período ('inicio..fin'). Vacío si falla."""
    for _ in range(2):  # el servicio a veces no acepta la primera conexión
        try:
            res = cf_requests.get(FRANKFURTER_HISTORY_URL.format(period=period), timeout=6)
            if res.status_code != 200:
                break
            series = {day: float(r.get("EUR", 0.0)) for day, r in res.json().get("rates", {}).items()}
            return {day: rate for day, rate in series.items() if rate > 0}
        except Exception as exc:
            log.warning("[FX Rate] Error consultando el cambio de %s: %s", period, type(exc).__name__)
    return {}


def is_excluded_marketplace(market_key: str) -> bool:
    """
    Excluye Steam y CSFloat (ya tienen columnas dedicadas) y claves genéricas como 'Min. Externo'.
    """
    clean = (
        market_key.lower()
        .replace("-", "")
        .replace("_", "")
        .replace(".", "")
        .replace(" ", "")
        .replace("í", "i")
        .strip()
    )
    if "extern" in clean or "minextern" in clean:
        return True
    return clean in EXCLUDED_MARKET_KEYS


def get_canonical_market_name(market_key: str) -> str:
    """
    Normaliza el nombre del marketplace externo a un formato limpio y legible.
    """
    clean = market_key.lower().replace("-", "").replace("_", "").replace(".", "").strip()
    return CANONICAL_MARKET_NAMES.get(clean, market_key.strip().title())


def parse_price_str(price_str: Optional[str]) -> Optional[float]:
    """
    Parsea cadenas de texto con precios en diversos formatos (ej. '12,50€', '1.250,50€', '$15.99').
    Retorna el float redondeado a 2 decimales o None si no es válido.
    """
    if not price_str:
        return None
    cleaned = re.sub(r"[^\d,\.]", "", str(price_str)).strip()
    if not cleaned:
        return None

    if "." in cleaned and "," in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")

    try:
        return round(float(cleaned), 2)
    except (ValueError, TypeError):
        return None


def _is_abrupt(price: float, reference: float) -> bool:
    return max(price, reference) / min(price, reference) > ANOMALY_RATIO


def filter_anomaly(
    new_price: Optional[float],
    last_price: Optional[float],
    item_name: str,
    source: str = "API",
    pending: Optional[dict] = None,
    others: Iterable[Optional[float]] = (),
    now: Optional[float] = None,
) -> tuple[Optional[float], Optional[dict]]:
    """
    Retiene una lectura muy distinta del último precio guardado: puede ser un anuncio absurdo o un
    error de la API. others son los precios del mismo artículo en los demás mercados.

    - Si los hay, la lectura solo se acepta si se parece a alguno. Que se repita no la confirma: el
      mismo anuncio seguiría ahí.
    - Si no los hay, se acepta cuando otra lectura parecida llega al menos 30 minutos después.
    - La primera lectura de un mercado se compara solo con los demás. Si es uno solo y no coinciden,
      no se sabe cuál falla: se retiene la más cara, para no inflar la cartera.

    Retorna (precio, lectura_pendiente). Mientras se retiene, el precio es el guardado (None en la
    primera lectura). La lectura pendiente es None si no queda nada por confirmar.
    """
    if new_price is None or new_price <= 0:
        return new_price, pending
    has_last = last_price is not None and last_price > 0
    if has_last and not _is_abrupt(new_price, last_price):
        return new_price, None

    others = [p for p in others if p and p > 0]
    if any(not _is_abrupt(new_price, p) for p in others):
        return new_price, None
    if not has_last and (not others or (len(others) == 1 and new_price < others[0])):
        return new_price, None

    now = time.time() if now is None else now
    similar = bool(pending) and (
        abs(new_price - pending["price"]) / pending["price"] <= ANOMALY_CONFIRM_TOLERANCE
    )
    if not others and similar and now - pending["first_seen"] >= ANOMALY_CONFIRM_SECONDS:
        log.info("[%s] Cambio abrupto confirmado para '%s'.", source, item_name)
        return new_price, None

    log.warning("[%s] Precio dudoso para '%s': no se usa hasta confirmarlo.", source, item_name)
    return last_price if has_last else None, pending if similar else {"price": new_price, "first_seen": now}


def is_recent(market: str, dates: Dict[str, datetime]) -> bool:
    """False si ese mercado lleva más de PRICE_MAX_AGE sin confirmar su precio. Sin fecha, aún no se sabe."""
    return market not in dates or datetime.utcnow() - dates[market] <= PRICE_MAX_AGE


def pick_skin_price(
    csfloat: Optional[float],
    steam: Optional[float],
    external_prices: Optional[Dict[str, float]],
    skinport: Optional[float] = None,
    dates: Optional[Dict[str, datetime]] = None,
) -> tuple[float, str]:
    """
    Precio de valoración y su origen: CSFloat > Steam > mediana de mercados externos > Skinport.
    La mediana evita que un único anuncio caro infle la cartera. dates indica cuándo respondió cada
    mercado: un precio antiguo de CSFloat (nadie lo vende allí) solo se usa si no hay otro reciente.
    """
    dates = dates or {}
    external_prices = external_prices or {}
    if csfloat and csfloat > 0:
        if not is_recent("csfloat", dates):
            price, source = pick_skin_price(
                None,
                steam if is_recent("steam", dates) else None,
                {name: price for name, price in external_prices.items() if is_recent(name, dates)},
                skinport if is_recent("Skinport", dates) else None,
            )
            if price > 0:
                return price, source
        return csfloat, "csfloat"
    if steam and steam > 0:
        return steam, "steam"
    external = [v for v in external_prices.values() if v and v > 0]
    if external:
        return round(median(external), 2), "external"
    if skinport and skinport > 0:
        return skinport, "external"
    return 0.0, "none"


# ==============================================================================
# Cliente Principal APIManager
# ==============================================================================


class APIManager:
    """Cliente centralizado para consultar cotizaciones de Crypto (CoinGecko) y CS2 Skins."""

    def __init__(self):
        if _USE_CURL_CFFI:
            self.session = cf_requests.Session(impersonate="chrome")
        else:
            self.session = cf_requests.Session()
            self.session.headers.update({
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept": "application/json, text/plain, */*",
                "Accept-Encoding": "gzip, deflate, br",
                "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
            })

        self.csfloat_api_key: str = os.getenv("CSFLOAT_API_KEY", "")
        self.steamwebapi_key: str = os.getenv("STEAMWEBAPI_KEY", "")

        # True hasta el siguiente ciclo si el mercado pide que no se le consulte más
        self.csfloat_rate_limited: bool = False
        self.steam_rate_limited: bool = False
        self.steamwebapi_blocked_until: float = 0.0
        self.steamwebapi_warned: bool = False

        self.skinport_lock = threading.Lock()
        self.waxpeer_lock = threading.Lock()
        self.crypto_blocked_until: float = 0.0

        self.cache_ttl = MARKET_CACHE_TTL_SECONDS
        self.steam_cache: Dict[str, dict] = {}
        self.csfloat_cache: Dict[str, dict] = {}
        self.steamwebapi_cache: Dict[str, dict] = {}
        self.skinport_cache: Dict[str, Any] = {"data": None, "timestamp": 0.0}
        self.waxpeer_cache: Dict[str, Any] = {"data": None, "timestamp": 0.0}

    def _safe_json_get(
        self,
        url: str,
        source: str,
        context: str = "",
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, Any]] = None,
        timeout: int = 10,
    ) -> tuple[int, Optional[Any], Optional[Any]]:
        """
        Ejecuta una petición GET y decodifica JSON de forma homogénea.
        Retorna (status_code, json_data, raw_headers). status_code=0 indica error de red.
        """
        label = f"{source} ({context})" if context else source
        try:
            response = self.session.get(url, headers=headers, params=params, timeout=timeout)
            if response.status_code == 200:
                try:
                    return 200, response.json(), response.headers
                except ValueError:
                    log.warning("[%s] Respuesta JSON inválida.", label)
                    return 200, None, response.headers
            return response.status_code, None, response.headers
        except Exception as exc:
            log.warning("[%s] Error de conexión: %s", label, type(exc).__name__)
            return 0, None, None

    def search_coingecko_id(self, ticker: str) -> Optional[str]:
        """
        Consulta /api/v3/search?query={ticker} en CoinGecko para auto-descubrir el ID del activo.
        Solo acepta coincidencias exactas por symbol o por name: nunca adivina.
        """
        clean_ticker = ticker.strip().upper()
        if not clean_ticker:
            return None

        time.sleep(0.5)
        quoted = urllib.parse.quote(clean_ticker)
        url = f"{COINGECKO_SEARCH_URL}?query={quoted}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        }
        status_code, data, _ = self._safe_json_get(
            url, "CoinGecko Search", clean_ticker, headers=headers, timeout=10
        )
        if status_code == 200 and isinstance(data, dict):
            coins = data.get("coins", [])
            for coin in coins:
                if str(coin.get("symbol", "")).strip().upper() == clean_ticker:
                    cid = coin.get("id")
                    log.info("[CoinGecko Search] Descubierto ID '%s' para símbolo '%s'.", cid, clean_ticker)
                    return cid
            for coin in coins:
                if str(coin.get("name", "")).strip().upper() == clean_ticker:
                    cid = coin.get("id")
                    log.info("[CoinGecko Search] Descubierto ID '%s' para nombre '%s'.", cid, clean_ticker)
                    return cid
        elif status_code > 0:
            log.warning("[CoinGecko Search] HTTP %s al buscar '%s'.", status_code, clean_ticker)

        return None

    def get_crypto_prices(self, cg_ids: List[str]) -> tuple[Dict[str, dict], bool]:
        """
        Consulta en lote los precios (usd, eur) de una lista de IDs de CoinGecko y su variación
        en EUR en 24 h (%), None si no la da.
        Retorna ({id: {"usd", "eur", "change_24h"}}, ok). ok=False indica fallo de red o límite de peticiones:
        en ese caso, que falte una moneda no significa que su ID sea incorrecto.
        """
        ids = sorted({i.strip() for i in cg_ids if i and i.strip()})
        if not ids:
            return {}, True

        now = time.time()
        if now < self.crypto_blocked_until:
            return {}, False

        status_code, data, _ = self._safe_json_get(
            COINGECKO_PRICE_URL,
            "CoinGecko",
            headers={"Accept": "application/json"},
            params={"ids": ",".join(ids), "vs_currencies": "usd,eur", "include_24hr_change": "true"},
            timeout=12,
        )
        if status_code == 429:
            self.crypto_blocked_until = now + COINGECKO_RATE_LIMIT_COOLDOWN
            log.warning("[CoinGecko] HTTP 429: consultas en pausa %s s.", COINGECKO_RATE_LIMIT_COOLDOWN)
            return {}, False
        if status_code != 200 or not isinstance(data, dict):
            if status_code > 0:
                log.warning("[CoinGecko] HTTP %s", status_code)
            return {}, False

        fx_rate = get_usd_to_eur_rate()
        prices: Dict[str, dict] = {}
        for cg_id in ids:
            entry = data.get(cg_id)
            if not isinstance(entry, dict):
                continue
            usd = float(entry.get("usd") or 0.0)
            eur = float(entry.get("eur") or 0.0)
            if usd <= 0 and eur <= 0:
                continue
            prices[cg_id] = {
                "usd": usd or eur / fx_rate,
                "eur": eur or usd * fx_rate,
                "change_24h": entry.get("eur_24h_change"),
            }
        return prices, True

    def get_crypto_long_changes(self, cg_ids: List[str]) -> Dict[str, dict]:
        """
        Variación en EUR (%) a 7 y 30 días: {id: {"7d", "30d"}}. Es un dato complementario:
        si CoinGecko no responde retorna {} y se vuelve a pedir en el siguiente refresco.
        """
        if not cg_ids or time.time() < self.crypto_blocked_until:
            return {}
        status_code, data, _ = self._safe_json_get(
            COINGECKO_MARKETS_URL,
            "CoinGecko Markets",
            headers={"Accept": "application/json"},
            params={
                "vs_currency": "eur",
                "ids": ",".join(sorted(cg_ids)),
                "price_change_percentage": "7d,30d",
                "per_page": 250,
            },
            timeout=12,
        )
        if status_code == 429:
            self.crypto_blocked_until = time.time() + COINGECKO_RATE_LIMIT_COOLDOWN
        if status_code != 200 or not isinstance(data, list):
            if status_code > 0:
                log.warning("[CoinGecko Markets] HTTP %s: sin variación a 7 y 30 días.", status_code)
            return {}
        return {
            coin["id"]: {
                period: coin.get(f"price_change_percentage_{period}_in_currency") for period in ("7d", "30d")
            }
            for coin in data
            if isinstance(coin, dict) and coin.get("id")
        }

    def get_binance_daily(self, ticker: str, start: date) -> Dict[str, float]:
        """Precio de cierre en USDT de cada día (UTC) desde start. Vacío si el par no existe o falla."""
        prices: Dict[str, float] = {}
        since = _utc_timestamp(start)
        while True:
            _, data, _ = self._safe_json_get(
                BINANCE_KLINES_URL,
                "Binance",
                ticker,
                params={"symbol": f"{ticker}USDT", "interval": "1d", "startTime": since * 1000, "limit": 1000},
            )
            if not isinstance(data, list) or not data:
                return prices
            prices.update({_utc_day(candle[0] / 1000): float(candle[4]) for candle in data})
            if len(data) < 1000:
                return prices
            since = data[-1][0] // 1000 + 86400

    def get_kucoin_daily(self, ticker: str, start: date) -> Dict[str, float]:
        """Precio de cierre en USDT de cada día (UTC) desde start. Vacío si el par no existe o falla."""
        prices: Dict[str, float] = {}
        now = int(time.time())
        page = 1500 * 86400  # máximo de velas por consulta
        for since in range(_utc_timestamp(start), now, page):
            _, data, _ = self._safe_json_get(
                KUCOIN_CANDLES_URL,
                "KuCoin",
                ticker,
                params={
                    "symbol": f"{ticker}-USDT", "type": "1day",
                    "startAt": since, "endAt": min(since + page - 1, now),
                },
            )
            candles = data.get("data") if isinstance(data, dict) else None
            if candles is None:
                break
            prices.update({_utc_day(int(candle[0])): float(candle[2]) for candle in candles})
        return prices

    def get_coingecko_daily(self, cg_id: str) -> Dict[str, float]:
        """Precio en EUR de cada día (UTC) del último año, el máximo sin cuenta de pago."""
        if time.time() < self.crypto_blocked_until:
            return {}
        status_code, data, _ = self._safe_json_get(
            COINGECKO_CHART_URL.format(cg_id=urllib.parse.quote(cg_id, safe="")),
            "CoinGecko Chart",
            headers={"Accept": "application/json"},
            params={"vs_currency": "eur", "days": 365, "interval": "daily"},
        )
        if status_code == 429:
            self.crypto_blocked_until = time.time() + COINGECKO_RATE_LIMIT_COOLDOWN
        points = data.get("prices") if isinstance(data, dict) else None
        return {_utc_day(moment / 1000): float(price) for moment, price in points or [] if price}

    def get_csfloat_sales(self, market_hash_name: str) -> Dict[str, float]:
        """Precio medio en USD de las ventas de cada día (UTC) en CSFloat; faltan los días sin ventas."""
        _, data, _ = self._safe_json_get(
            CSFLOAT_SALES_URL.format(name=urllib.parse.quote(market_hash_name, safe="")),
            "CSFloat Ventas",
            market_hash_name,
        )
        if not isinstance(data, list):
            return {}
        return {
            sale["day"][:10]: float(sale["avg_price"]) / 100
            for sale in data
            if isinstance(sale, dict) and sale.get("day") and sale.get("avg_price")
        }

    def get_skinport_prices(self) -> Dict[str, dict]:
        with self.skinport_lock:
            return self._load_skinport_prices()

    def _load_skinport_prices(self) -> Dict[str, dict]:
        """
        Descarga el catálogo completo de Skinport en EUR con caché de 10 minutos.
        Retorna { market_hash_name: {'precio_skinport', 'precio_steam', 'precio_real'} }.
        """
        now = time.time()
        if self.skinport_cache["data"] and (now - self.skinport_cache["timestamp"] < self.cache_ttl):
            return self.skinport_cache["data"]

        status_code, data, _ = self._safe_json_get(
            SKINPORT_ITEMS_URL,
            "Skinport",
            params={"app_id": 730, "currency": "EUR"},
            timeout=15,
        )
        if status_code == 200 and isinstance(data, list):
            precios: Dict[str, dict] = {}
            for item in data:
                nombre = item.get("market_hash_name")
                if not nombre:
                    continue
                min_p = item.get("min_price")
                sug_p = item.get("suggested_price")
                p_skinport = float(min_p) if min_p is not None else None
                p_steam = float(sug_p) if sug_p is not None else None
                precios[nombre] = {
                    "precio_skinport": p_skinport,
                    "precio_steam": p_steam,
                    "precio_real": p_skinport or p_steam or 0.0,
                }
            self.skinport_cache = {"data": precios, "timestamp": now}
            log.info("[Skinport] Catálogo de precios actualizado.")
            return precios
        if status_code > 0 and status_code != 200:
            log.warning("[Skinport] HTTP %s", status_code)

        return self.skinport_cache["data"] or {}

    def get_waxpeer_prices(self) -> Dict[str, float]:
        with self.waxpeer_lock:
            return self._load_waxpeer_prices()

    def _load_waxpeer_prices(self) -> Dict[str, float]:
        """
        Descarga el catálogo público de Waxpeer y lo convierte a EUR con caché de 10 minutos.
        """
        now = time.time()
        if self.waxpeer_cache["data"] and (now - self.waxpeer_cache["timestamp"] < self.cache_ttl):
            return self.waxpeer_cache["data"]

        status_code, data, _ = self._safe_json_get(WAXPEER_PRICES_URL, "Waxpeer", timeout=12)
        if status_code == 200 and isinstance(data, dict):
            fx_rate = get_usd_to_eur_rate()
            precios: Dict[str, float] = {}
            for it in data.get("items", []):
                name = it.get("name")
                min_millidollars = it.get("min")
                if name and min_millidollars and min_millidollars > 0:
                    usd_val = min_millidollars / 1000.0
                    precios[name] = round(usd_val * fx_rate, 2)
            self.waxpeer_cache = {"data": precios, "timestamp": now}
            log.info("[Waxpeer] Catálogo de precios actualizado (%s artículos).", len(precios))
            return precios
        if status_code > 0 and status_code != 200:
            log.warning("[Waxpeer] HTTP %s", status_code)

        return self.waxpeer_cache["data"] or {}

    def get_csfloat_price(self, market_hash_name: str) -> Optional[float]:
        """
        Consulta la cotización más baja en CSFloat para un ítem específico convertida a EUR.
        """
        now = time.time()
        if market_hash_name in self.csfloat_cache:
            entry = self.csfloat_cache[market_hash_name]
            if now - entry["timestamp"] < self.cache_ttl:
                return entry["price"]

        if self.csfloat_rate_limited:
            return self.csfloat_cache.get(market_hash_name, {}).get("price")

        time.sleep(0.3)
        item_quoted = urllib.parse.quote(market_hash_name)
        # Sin estos filtros CSFloat devuelve primero subastas, cuya puja no es un precio de venta
        url = (
            f"{CSFLOAT_LISTINGS_URL}?market_hash_name={item_quoted}"
            "&limit=1&sort_by=lowest_price&type=buy_now"
        )
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://csfloat.com/",
            "Origin": "https://csfloat.com",
            "Accept-Language": "en-US,en;q=0.9,es;q=0.8",
        }
        if self.csfloat_api_key:
            headers["Authorization"] = self.csfloat_api_key

        status_code, data, resp_headers = self._safe_json_get(
            url, "CSFloat", market_hash_name, headers=headers, timeout=10
        )

        if resp_headers:
            rl_rem = resp_headers.get("X-RateLimit-Remaining") or resp_headers.get("x-ratelimit-remaining")
            if rl_rem is not None:
                try:
                    if int(rl_rem) <= 1:
                        log.info("[CSFloat] Límite de peticiones casi agotado: no se consulta más en este ciclo.")
                        self.csfloat_rate_limited = True
                except (ValueError, TypeError):
                    pass

        if status_code == 200 and data is not None:
            listings = data if isinstance(data, list) else data.get("data", [])
            if listings and isinstance(listings, list):
                price_cents = listings[0].get("price")
                if price_cents is not None:
                    price_usd = float(price_cents) / 100.0
                    price_eur = round(price_usd * get_usd_to_eur_rate(), 2)
                    self.csfloat_cache[market_hash_name] = {"price": price_eur, "timestamp": now}
                    return price_eur
            self.csfloat_cache[market_hash_name] = {"price": None, "timestamp": now}
            return None

        if status_code == 429:
            log.warning("[CSFloat] HTTP 429 para '%s': no se consulta más en este ciclo.", market_hash_name)
            self.csfloat_rate_limited = True
        elif status_code > 0 and status_code != 200:
            log.warning("[CSFloat] HTTP %s para '%s'", status_code, market_hash_name)

        return self.csfloat_cache.get(market_hash_name, {}).get("price")

    def get_steam_price(self, market_hash_name: str) -> tuple[Optional[float], bool]:
        """
        Consulta la cotización oficial en Steam Community Market en EUR (currency=3).
        Retorna (precio_eur, rate_limited).
        """
        now = time.time()
        if market_hash_name in self.steam_cache:
            entry = self.steam_cache[market_hash_name]
            if now - entry["timestamp"] < self.cache_ttl:
                return entry["price"], False

        time.sleep(1.5)
        item_quoted = urllib.parse.quote(market_hash_name)
        url = f"{STEAM_PRICEOVERVIEW_URL}?currency=3&appid=730&market_hash_name={item_quoted}"
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://steamcommunity.com/market/",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        }

        status_code, data, _ = self._safe_json_get(
            url, "Steam Market", market_hash_name, headers=headers, timeout=10
        )
        if status_code == 200 and isinstance(data, dict):
            if data.get("success"):
                raw_price = data.get("lowest_price") or data.get("median_price")
                parsed = parse_price_str(raw_price)
                if parsed is not None:
                    self.steam_cache[market_hash_name] = {"price": parsed, "timestamp": now}
                    return parsed, False
            self.steam_cache[market_hash_name] = {"price": None, "timestamp": now}
            return None, False

        if status_code == 429:
            log.warning("[Steam Market] HTTP 429 para '%s': no se consulta más en este ciclo.", market_hash_name)
            return self.steam_cache.get(market_hash_name, {}).get("price"), True
        if status_code > 0 and status_code != 200:
            log.warning("[Steam Market] HTTP %s para '%s'", status_code, market_hash_name)

        return self.steam_cache.get(market_hash_name, {}).get("price"), False

    def get_steamwebapi_data(self, market_hash_name: str) -> dict:
        """
        Consulta steamwebapi.com como respaldo para Steam Market y marketplaces secundarios.
        Incorpora Circuit Breaker de 24 horas ante HTTP 402 o 429.
        """
        empty_result = {"steam_price": None, "external_prices": {}}
        if not self.steamwebapi_key:
            return empty_result

        now = time.time()
        if now < self.steamwebapi_blocked_until:
            return empty_result

        if market_hash_name in self.steamwebapi_cache:
            entry = self.steamwebapi_cache[market_hash_name]
            if now - entry["timestamp"] < self.cache_ttl:
                return entry["data"]

        item_quoted = urllib.parse.quote(market_hash_name)
        url = (
            f"{STEAMWEBAPI_ITEM_URL}"
            f"?market_hash_name={item_quoted}"
            f"&markets=buff163,skinport,dmarket,waxpeer,bitskins,skinbaron,csmoney"
            f"&key={self.steamwebapi_key}"
        )
        headers = {"Accept": "application/json", "User-Agent": "InvestorApp/1.0"}

        status_code, data, _ = self._safe_json_get(
            url, "Steamwebapi", market_hash_name, headers=headers, timeout=10
        )
        if status_code == 200 and isinstance(data, dict):
            is_usd = str(data.get("currency", "USD")).upper() == "USD"
            fx_rate = get_usd_to_eur_rate() if is_usd else 1.0

            steam_price: Optional[float] = None
            raw_steam = (
                data.get("pricelatestsell")
                or data.get("pricelatest")
                or data.get("steam_price")
                or data.get("price")
                or data.get("pricelowest")
            )
            if raw_steam is not None:
                parsed_steam = parse_price_str(str(raw_steam))
                if parsed_steam is not None and parsed_steam > 0:
                    steam_price = round(parsed_steam * fx_rate, 2)

            external_prices: Dict[str, float] = {}

            def add_external_market(key_name: str, raw_val: Any):
                if not key_name or is_excluded_marketplace(key_name):
                    return
                p_val = parse_price_str(str(raw_val)) if raw_val is not None else None
                if p_val is not None and p_val > 0:
                    c_name = get_canonical_market_name(key_name)
                    if not is_excluded_marketplace(c_name):
                        external_prices[c_name] = round(p_val * fx_rate, 2)

            pricereal_obj = data.get("pricereal")
            if isinstance(pricereal_obj, dict):
                for m_key, m_val in pricereal_obj.items():
                    add_external_market(m_key, m_val)

            markets_obj = data.get("markets") or data.get("marketplaces") or data.get("sellers")
            if isinstance(markets_obj, dict):
                for m_key, m_val in markets_obj.items():
                    val = m_val.get("price") if isinstance(m_val, dict) else m_val
                    add_external_market(m_key, val)

            for k, v in data.items():
                if k.startswith("pricereal_") and v is not None:
                    add_external_market(k.replace("pricereal_", ""), v)

            result = {"steam_price": steam_price, "external_prices": external_prices}
            self.steamwebapi_cache[market_hash_name] = {"data": result, "timestamp": now}
            return result

        if status_code in (402, 429):
            self.steamwebapi_blocked_until = now + STEAMWEBAPI_BLOCK_SECONDS
            if not self.steamwebapi_warned:
                log.warning(
                    "[Steamwebapi] HTTP %s: límite diario alcanzado o plan restringido. En pausa 24 horas.", status_code
                )
                self.steamwebapi_warned = True
        elif status_code > 0 and status_code != 200:
            log.warning("[Steamwebapi] HTTP %s para '%s'", status_code, market_hash_name)

        if market_hash_name in self.steamwebapi_cache:
            return self.steamwebapi_cache[market_hash_name]["data"]
        return empty_result

    def _is_entry_fresh(self, cache: Dict[str, dict], name: str) -> bool:
        """True si el precio en memoria procede de una respuesta reciente y no de un respaldo antiguo."""
        entry = cache.get(name)
        return bool(entry and entry["price"] and time.time() - entry["timestamp"] < self.cache_ttl)

    def get_unified_skin_prices(
        self,
        exact_skin_names: List[str],
        db_fallbacks: Optional[Dict[str, dict]] = None,
    ) -> Dict[str, dict]:
        """
        Obtiene precios unificados para la lista de skins aplicando:
        Skinport + Waxpeer en paralelo -> CSFloat -> Steam Market -> respaldo steamwebapi.com
        -> contraste de cada lectura con los demás mercados -> pick_skin_price.

        'fresh' indica si el precio de valoración procede de una respuesta reciente
        (False cuando se conserva el valor guardado).
        """
        # En el orden recibido: si un mercado limita las consultas, importa cuáles van primero
        unique_skins = list(dict.fromkeys(name.strip() for name in exact_skin_names if name and name.strip()))
        if not unique_skins:
            return {}

        self.csfloat_rate_limited = False
        self.steam_rate_limited = False

        with ThreadPoolExecutor(max_workers=2) as cat_executor:
            f_sp = cat_executor.submit(self.get_skinport_prices)
            f_wp = cat_executor.submit(self.get_waxpeer_prices)
            skinport_catalog = f_sp.result()
            waxpeer_catalog = f_wp.result()
        skinport_live = time.time() - self.skinport_cache["timestamp"] < self.cache_ttl
        waxpeer_live = time.time() - self.waxpeer_cache["timestamp"] < self.cache_ttl

        results: Dict[str, dict] = {}
        fallbacks = db_fallbacks or {}
        for exact_name in unique_skins:
            try:
                results[exact_name] = self._unified_skin_price(
                    exact_name,
                    fallbacks.get(exact_name, {}),
                    skinport_catalog.get(exact_name) or {},
                    waxpeer_catalog.get(exact_name),
                    skinport_live,
                    waxpeer_live,
                )
            except Exception:
                # Un fallo con una skin no debe dejar sin precio a las demás
                log.exception("[Skins] Error al consultar '%s'", exact_name)
        return results

    def _unified_skin_price(
        self,
        exact_name: str,
        fb: dict,
        sp_data: dict,
        wax_price: Optional[float],
        skinport_live: bool,
        waxpeer_live: bool,
    ) -> dict:
        """Precios de una skin en cada mercado. fb contiene los guardados en la cartera."""
        # Guardados: {mercado: precio}. "csfloat", "steam" y los externos por su nombre
        stored = {"Skinport": fb.get("last_skinport"), "csfloat": fb.get("last_csfloat"), "steam": fb.get("last_steam")}
        for name, price in (fb.get("last_external") or {}).items():
            if not is_excluded_marketplace(name) and not stored.get(name):
                stored[name] = price
        stored = {name: round(price, 2) for name, price in stored.items() if price and price > 0}
        # Un precio guardado sin fecha cuenta desde ahora
        now = datetime.utcnow()
        dates = {name: (fb.get("dates") or {}).get(name, now) for name in stored}

        # Lecturas de ahora: {mercado: precio}, y cuáles son una respuesta reciente y no un respaldo
        readings: Dict[str, float] = {}
        live: set[str] = set()

        def add_reading(name: str, price: Optional[float], is_live: bool) -> None:
            if price and price > 0:
                readings[name] = round(price, 2)
                if is_live:
                    live.add(name)

        add_reading("csfloat", self.get_csfloat_price(exact_name), self._is_entry_fresh(self.csfloat_cache, exact_name))
        add_reading("Skinport", sp_data.get("precio_skinport"), skinport_live)
        add_reading("Waxpeer", wax_price, waxpeer_live)

        # Steam Community Market o, si no responde, el precio sugerido por Skinport
        if self.steam_rate_limited:
            steam_price = None
        else:
            steam_price, self.steam_rate_limited = self.get_steam_price(exact_name)
        if steam_price:
            add_reading("steam", steam_price, self._is_entry_fresh(self.steam_cache, exact_name))
        elif sp_data.get("precio_steam"):
            add_reading("steam", sp_data["precio_steam"], skinport_live)
        else:
            add_reading("steam", self.steam_cache.get(exact_name, {}).get("price"), False)

        # steamwebapi.com, únicamente si falta el precio de Steam y no está bloqueado
        if "steam" not in readings and self.steamwebapi_key and time.time() >= self.steamwebapi_blocked_until:
            sw_data = self.get_steamwebapi_data(exact_name)
            add_reading("steam", sw_data.get("steam_price"), True)
            for name, price in sw_data.get("external_prices", {}).items():
                if not is_excluded_marketplace(name) and name not in readings:
                    add_reading(name, price, True)

        # Cada lectura se contrasta con lo que se sabe de los demás mercados
        pending = dict(fb.get("pending") or {})
        known = {name: price for name, price in stored.items() if is_recent(name, dates)} | readings
        prices = dict(stored)
        confirmed = set()
        for name, price in readings.items():
            others = [p for other, p in known.items() if other != name]
            label = {"csfloat": "CSFloat", "steam": "Steam"}.get(name, name)
            accepted, pending[name] = filter_anomaly(
                price, stored.get(name), exact_name, label, pending.get(name), others
            )
            if accepted:
                prices[name] = accepted
                dates.setdefault(name, now)
            if pending[name] is None and name in live:
                confirmed.add(name)
                dates[name] = now

        external = {name: price for name, price in prices.items() if name not in ("csfloat", "steam")}
        price, source = pick_skin_price(
            prices.get("csfloat"), prices.get("steam"), external, prices.get("Skinport"), dates
        )
        return {
            "precio_csfloat": prices.get("csfloat"),
            "precio_steam": prices.get("steam"),
            "precio_skinport": prices.get("Skinport"),
            "external_prices": external,
            "precio_real": round(price, 2),
            "pending": {name: reading for name, reading in pending.items() if reading},
            "dates": dates,
            "fresh": bool(confirmed & external.keys()) if source == "external" else source in confirmed,
        }
