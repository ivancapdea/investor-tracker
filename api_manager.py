import os
import re
import time
import json
import threading
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional, Dict, List
from dotenv import load_dotenv

from database import SessionLocal, AppSetting

# Intentar usar curl_cffi para bypass de Cloudflare TLS; caer a requests estándar si no está instalado
try:
    from curl_cffi import requests as cf_requests
    _USE_CURL_CFFI = True
except ImportError:
    import requests as cf_requests  # type: ignore[no-redef]
    _USE_CURL_CFFI = False
    print("[APIManager] ADVERTENCIA: 'curl_cffi' no está instalado. Usando 'requests' estándar (puede fallar ante Cloudflare).")

load_dotenv()

# Tasa estándar de conversión USD a EUR como fallback estático
TIPO_CAMBIO_USD_EUR = 0.92

_fx_lock = threading.Lock()
FX_CACHE_TTL_HOURS = 12


def fetch_fresh_usd_to_eur_rate() -> Optional[float]:
    """
    Consulta la API de Frankfurter con fallback a Open ER-API.
    """
    # 1. Frankfurter API
    try:
        url = "https://api.frankfurter.app/latest?from=USD&to=EUR"
        res = cf_requests.get(url, timeout=6)
        if res.status_code == 200:
            data = res.json()
            rate = float(data.get("rates", {}).get("EUR", 0.0))
            if rate > 0:
                return round(rate, 6)
    except Exception as e:
        print(f"[FX Rate] Error consultando Frankfurter API: {e}")

    # 2. Fallback a Open ER-API
    try:
        url = "https://open.er-api.com/v6/latest/USD"
        res = cf_requests.get(url, timeout=6)
        if res.status_code == 200:
            data = res.json()
            rate = float(data.get("rates", {}).get("EUR", 0.0))
            if rate > 0:
                return round(rate, 6)
    except Exception as e:
        print(f"[FX Rate] Error consultando Open ER-API: {e}")

    return None


def get_usd_to_eur_rate(db=None, force: bool = False) -> float:
    """
    Devuelve la tasa de cambio dinámica USD -> EUR protegida con threading.Lock() y cacheada en SQLite (app_settings) con TTL de 12h.
    """
    with _fx_lock:
        close_session = False
        session = db
        if session is None:
            session = SessionLocal()
            close_session = True

        try:
            setting = session.query(AppSetting).filter(AppSetting.key == "usd_eur_rate").first()

            # Comprobar si la caché en BD sigue vigente (< 12 horas)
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

            # Si expiró o force=True, consultar APIs externas
            fresh_rate = fetch_fresh_usd_to_eur_rate()
            now_dt = datetime.utcnow()

            if fresh_rate and fresh_rate > 0:
                if setting:
                    setting.value = str(fresh_rate)
                    setting.updated_at = now_dt
                else:
                    setting = AppSetting(key="usd_eur_rate", value=str(fresh_rate), updated_at=now_dt)
                    session.add(setting)
                session.commit()
                print(f"[FX Rate] Tasa USD -> EUR actualizada: {fresh_rate} (guardada en app_settings)")
                return fresh_rate

            # Fallback al valor cacheado si existe
            if setting:
                try:
                    val = float(setting.value)
                    if val > 0:
                        return val
                except ValueError:
                    pass

            # Fallback final a 0.92
            return TIPO_CAMBIO_USD_EUR
        except Exception as e:
            print(f"[FX Rate] Error al obtener tipo de cambio: {e}")
            return TIPO_CAMBIO_USD_EUR
        finally:
            if close_session and session:
                session.close()


# Mapeo verificado de tickers a IDs de CoinGecko (incluyendo ASTER -> aster-2, VRA -> verasity)
VERIFIED_CG_MAP = {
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


def is_excluded_marketplace(market_key: str) -> bool:
    """
    Excluye Steam y CSFloat (ya cuentan con sus propias columnas dedicadas en la tabla)
    y claves genéricas como 'Min. Externo'.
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
    return clean in {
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


def get_canonical_market_name(market_key: str) -> str:
    """
    Normaliza el nombre del marketplace externo a un formato limpio y legible.
    """
    clean = market_key.lower().replace("-", "").replace("_", "").replace(".", "").strip()
    mapping = {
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
        "haloskins": "HaloSkins"
    }
    return mapping.get(clean, market_key.strip().title())


def parse_price_str(price_str: Optional[str]) -> Optional[float]:
    """
    Parsea cadenas de texto con precios en diversos formatos (ej. '12,50€', '1.250,50€', '$15.99').
    Retorna el float correspondiente o None si no es válido.
    """
    if not price_str:
        return None
    # Eliminar símbolos de moneda y caracteres que no sean dígitos, puntos o comas
    cleaned = re.sub(r'[^\d,\.]', '', str(price_str)).strip()
    if not cleaned:
        return None

    # Si contiene tanto punto como coma (ej. 1.250,50 o 1,250.50)
    if '.' in cleaned and ',' in cleaned:
        if cleaned.rfind(',') > cleaned.rfind('.'):
            # Formato europeo: 1.250,50 -> 1250.50
            cleaned = cleaned.replace('.', '').replace(',', '.')
        else:
            # Formato anglosajón: 1,250.50 -> 1250.50
            cleaned = cleaned.replace(',', '')
    elif ',' in cleaned:
        cleaned = cleaned.replace(',', '.')

    try:
        val = float(cleaned)
        return round(val, 2)
    except (ValueError, TypeError):
        return None


def filter_anomaly(
    new_price: Optional[float],
    last_price: Optional[float],
    item_name: str,
    source: str = "API"
) -> Optional[float]:
    """
    Si una API devuelve un precio válido pero supone una caída abrupta superior al 85%
    respecto al último precio guardado en SQLite, se descarta como anomalía y se conserva
    el valor anterior.
    """
    if new_price is None or new_price <= 0:
        return new_price
    if last_price is not None and last_price > 0:
        drop_ratio = (last_price - new_price) / last_price
        if drop_ratio > 0.85:
            print(
                f"[{source}] Anomalía detectada para '{item_name}': nuevo={new_price:.2f}€ "
                f"supone caída del {drop_ratio*100:.1f}% respecto a {last_price:.2f}€. "
                f"Se descarta y se conserva valor previo."
            )
            return last_price
    return new_price


class APIManager:
    def __init__(self):
        # Crear sesión con impersonación de Chrome si curl_cffi está disponible
        if _USE_CURL_CFFI:
            self.session = cf_requests.Session(impersonate="chrome")
        else:
            self.session = cf_requests.Session()
            self.session.headers.update({
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept": "application/json, text/plain, */*",
                "Accept-Encoding": "gzip, deflate, br",
                "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"
            })

        # API keys leídas desde variables de entorno (.env)
        self.csfloat_api_key: str = os.getenv("CSFLOAT_API_KEY", "")
        self.steamwebapi_key: str = os.getenv("STEAMWEBAPI_KEY", "")

        # Flags de control de rate limit en tiempo de ejecución
        self.csfloat_rate_limited: bool = False

        # Circuit breaker para steamwebapi.com (bloqueo en memoria de 24h tras 402/429)
        self.steamwebapi_blocked_until: float = 0.0
        self.steamwebapi_warned: bool = False

        # Lock y control de caché para CoinGecko (lote, rate limit 429)
        self.crypto_lock = threading.Lock()
        self.crypto_cache = {"data": {}, "timestamp": 0.0}
        self.crypto_cache_ttl = 900  # 15 minutos (900 segundos)
        self.crypto_blocked_until: float = 0.0

        # Caché en memoria con TTL de 10 minutos (600 segundos) para evitar rate limits
        self.cache_ttl = 600
        self.steam_cache: Dict[str, dict] = {}       # { item_name: { "price": float|None, "timestamp": float } }
        self.csfloat_cache: Dict[str, dict] = {}     # { item_name: { "price": float|None, "timestamp": float } }
        self.steamwebapi_cache: Dict[str, dict] = {} # { item_name: { "data": dict, "timestamp": float } }
        self.skinport_cache = {"data": None, "timestamp": 0.0}
        self.waxpeer_cache = {"data": None, "timestamp": 0.0}

    def search_coingecko_id(self, ticker: str) -> Optional[str]:
        """
        Consulta la API de búsqueda de CoinGecko (/api/v3/search?query={ticker})
        para auto-descubrir dinámicamente el ID del activo en CoinGecko.
        Filtra por coincidencia exacta de symbol (case-insensitive) o name.
        """
        clean_ticker = ticker.strip().upper()
        if not clean_ticker:
            return None

        # Pausa de cortesía para no saturar CoinGecko
        time.sleep(0.5)

        quoted = urllib.parse.quote(clean_ticker)
        url = f"https://api.coingecko.com/api/v3/search?query={quoted}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        try:
            response = self.session.get(url, headers=headers, timeout=10)
            if response.status_code == 200:
                try:
                    data = response.json()
                    coins = data.get("coins", [])
                    # 1. Prioridad: coincidencia exacta por symbol
                    for coin in coins:
                        sym = str(coin.get("symbol", "")).strip().upper()
                        if sym == clean_ticker:
                            cid = coin.get("id")
                            print(f"[CoinGecko Search] Descubierto ID '{cid}' para símbolo '{clean_ticker}'.")
                            return cid

                    # 2. Coincidencia por name
                    for coin in coins:
                        name = str(coin.get("name", "")).strip().upper()
                        if name == clean_ticker:
                            cid = coin.get("id")
                            print(f"[CoinGecko Search] Descubierto ID '{cid}' para nombre '{clean_ticker}'.")
                            return cid

                    # 3. Primer resultado si existe
                    if coins and len(coins) > 0:
                        cid = coins[0].get("id")
                        print(f"[CoinGecko Search] Usando primer ID coincidente '{cid}' para '{clean_ticker}'.")
                        return cid
                except (json.JSONDecodeError, ValueError) as json_err:
                    print(f"[CoinGecko Search] Error procesando JSON de búsqueda: {json_err}")
            elif response.status_code == 429:
                print(f"[CoinGecko Search] HTTP 429 Rate Limit al buscar '{clean_ticker}'.")
            else:
                print(f"[CoinGecko Search] HTTP {response.status_code} al buscar '{clean_ticker}'.")
        except Exception as e:
            print(f"[CoinGecko Search] Excepción al buscar '{clean_ticker}': {e}")

        return None

    def get_crypto_prices(
        self,
        coin_symbols: List[str],
        force: bool = False,
        custom_map: Optional[Dict[str, str]] = None
    ) -> Dict[str, dict]:
        """
        Consulta precios de criptomonedas en CoinGecko en una ÚNICA petición en lote (usd,eur).
        - Protegido por self.crypto_lock para evitar bloqueos por concurrencia.
        - Mapeo completo y verificado de tickers a IDs de CoinGecko (BTC, ETH, LINK, RUNE, DOT, XRP, HBAR,
          SONIC -> sonic-3 / fantom, DAG -> constellation-labs, VRA -> verasity, ASTER -> aster-2, etc.).
        - Admite custom_map para resolver IDs descubiertos o persistidos en SQLite.
        - Caché en memoria con TTL de 15 minutos (900s).
        - Manejo seguro de HTTP 429 con pausa temporal de 60 segundos.
        - Retorna un diccionario estructurado: { 'coin_id_o_symbol': {'usd': float, 'eur': float} }.
        """
        if not coin_symbols:
            return {}

        now = time.time()
        with self.crypto_lock:
            # Si no se fuerza y la caché de 15 min es vigente y contiene las monedas
            if not force and (now - self.crypto_cache["timestamp"] < self.crypto_cache_ttl) and self.crypto_cache["data"]:
                cached_data = self.crypto_cache["data"]
                if all(sym.lower().strip() in cached_data for sym in coin_symbols):
                    return cached_data

            # Cooldown si se recibió HTTP 429 recientemente
            if now < self.crypto_blocked_until:
                if self.crypto_cache["data"]:
                    return self.crypto_cache["data"]
                return {}

            active_custom = custom_map or {}

            # Construir conjunto único de CoinGecko IDs a consultar en lote
            cg_ids = set()
            symbol_to_cg: Dict[str, str] = {}

            for symbol in coin_symbols:
                clean_sym = symbol.lower().strip()
                upper_sym = symbol.upper().strip()

                # 1. custom_map persistido en SQLite
                cg_id = active_custom.get(clean_sym) or active_custom.get(upper_sym) or active_custom.get(symbol)
                # 2. Mapeo base verificado (ej: ASTER -> aster-2, VRA -> verasity, SONIC -> sonic-3)
                if not cg_id:
                    cg_id = VERIFIED_CG_MAP.get(upper_sym) or VERIFIED_CG_MAP.get(clean_sym)
                # 3. Fallback al propio identificador
                if not cg_id:
                    cg_id = clean_sym

                symbol_to_cg[symbol] = cg_id
                symbol_to_cg[clean_sym] = cg_id
                symbol_to_cg[upper_sym] = cg_id
                cg_ids.add(cg_id)

                # Respaldo especial para sonic: incluir tanto sonic-3 como fantom en lote
                if clean_sym in ("sonic", "sonic-3") or upper_sym in ("SONIC", "SONIC-3"):
                    cg_ids.add("sonic-3")
                    cg_ids.add("fantom")

            ids_str = ",".join(sorted(cg_ids))
            url = f"https://api.coingecko.com/api/v3/simple/price?ids={ids_str}&vs_currencies=usd,eur"

            headers = {
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }

            try:
                response = self.session.get(url, headers=headers, timeout=12)
                if response.status_code == 200:
                    try:
                        data = response.json()
                        result = dict(self.crypto_cache.get("data") or {})

                        for symbol in coin_symbols:
                            clean_sym = symbol.lower().strip()
                            upper_sym = symbol.upper().strip()
                            cg_id = symbol_to_cg.get(symbol, clean_sym)

                            coin_data = data.get(cg_id)

                            # Fallback para sonic entre sonic-3 y fantom
                            if (not coin_data or not isinstance(coin_data, dict)) and clean_sym in ("sonic", "sonic-3"):
                                coin_data = data.get("sonic-3") or data.get("fantom")

                            if coin_data and isinstance(coin_data, dict):
                                u = float(coin_data.get("usd", 0.0) or 0.0)
                                e = float(coin_data.get("eur", 0.0) or 0.0)
                                fx_rate = get_usd_to_eur_rate()
                                if e <= 0 and u > 0:
                                    e = round(u * fx_rate, 6)
                                if u <= 0 and e > 0:
                                    u = round(e / fx_rate, 6)

                                price_dict = {"usd": u, "eur": e}
                                result[clean_sym] = price_dict
                                result[upper_sym] = price_dict
                                result[symbol] = price_dict
                                result[cg_id] = price_dict

                        self.crypto_cache = {"data": result, "timestamp": now}
                        return result
                    except (json.JSONDecodeError, ValueError) as json_err:
                        print(f"[CoinGecko] Respuesta no es JSON válido: {json_err}")
                elif response.status_code == 429:
                    self.crypto_blocked_until = now + 60
                    print("[CoinGecko] HTTP 429 Rate Limit alcanzado. Pausando consultas por 60s.")
                else:
                    print(f"[CoinGecko] Error HTTP {response.status_code}")
            except Exception as e:
                print(f"[CoinGecko] Error de conexión: {e}")

            if self.crypto_cache["data"]:
                return self.crypto_cache["data"]
            return {}

    def get_skinport_prices(self) -> Dict[str, dict]:
        """
        Descarga el catálogo de precios de Skinport en EUR con caché de 10 minutos.
        Retorna un diccionario con 'precio_skinport' y 'precio_steam'.
        """
        now = time.time()
        if self.skinport_cache["data"] and (now - self.skinport_cache["timestamp"] < self.cache_ttl):
            return self.skinport_cache["data"]

        url = "https://api.skinport.com/v1/items"
        params = {
            "app_id": 730,
            "currency": "EUR"
        }
        try:
            response = self.session.get(url, params=params, timeout=15)
            if response.status_code == 200:
                try:
                    data = response.json()
                    precios = {}
                    for item in data:
                        nombre = item.get("market_hash_name")
                        if not nombre:
                            continue

                        min_p = item.get("min_price")
                        sug_p = item.get("suggested_price")

                        # Solo asignar min_price real de Skinport (no duplicar suggested_price de Steam si no hay oferta)
                        p_skinport = float(min_p) if min_p is not None else None
                        p_steam = float(sug_p) if sug_p is not None else None

                        precios[nombre] = {
                            "precio_skinport": p_skinport,
                            "precio_steam": p_steam,
                            "precio_real": p_skinport or p_steam or 0.0
                        }

                    self.skinport_cache = {"data": precios, "timestamp": now}
                    print("[Skinport] Catálogo de precios actualizado con éxito.")
                    return precios
                except (json.JSONDecodeError, ValueError) as json_err:
                    print(f"[Skinport] Respuesta no es JSON válido (Cloudflare/HTML): {json_err}")
            else:
                print(f"[Skinport] Error HTTP: {response.status_code}")
        except Exception as e:
            print(f"[Skinport] Error de conexión: {e}")

        # Si falló la petición pero tenemos caché anterior, la reutilizamos
        if self.skinport_cache["data"]:
            return self.skinport_cache["data"]
        return {}

    def get_waxpeer_prices(self) -> Dict[str, float]:
        """
        Descarga el catálogo público de precios de Waxpeer en EUR con caché de 10 minutos.
        Retorna un diccionario { market_hash_name: precio_en_eur }.
        """
        now = time.time()
        if self.waxpeer_cache["data"] and (now - self.waxpeer_cache["timestamp"] < self.cache_ttl):
            return self.waxpeer_cache["data"]

        url = "https://api.waxpeer.com/v1/prices?game=csgo"
        try:
            response = self.session.get(url, timeout=12)
            if response.status_code == 200:
                try:
                    data = response.json()
                    items = data.get("items", [])
                    precios: Dict[str, float] = {}
                    for it in items:
                        name = it.get("name")
                        min_millidollars = it.get("min")
                        if name and min_millidollars and min_millidollars > 0:
                            # min viene en milésimas de USD ($0.001)
                            usd_val = min_millidollars / 1000.0
                            eur_val = round(usd_val * get_usd_to_eur_rate(), 2)
                            precios[name] = eur_val

                    self.waxpeer_cache = {"data": precios, "timestamp": now}
                    print(f"[Waxpeer] Catálogo de precios actualizado ({len(precios)} items).")
                    return precios
                except (json.JSONDecodeError, ValueError) as json_err:
                    print(f"[Waxpeer] Respuesta no es JSON válido: {json_err}")
            else:
                print(f"[Waxpeer] HTTP {response.status_code}")
        except Exception as e:
            print(f"[Waxpeer] Error de conexión: {e}")

        if self.waxpeer_cache["data"]:
            return self.waxpeer_cache["data"]
        return {}

    def get_csfloat_price(self, market_hash_name: str) -> Optional[float]:
        """
        Consulta la cotización más baja en CSFloat para un item específico en EUR.
        - Usa URL encoding con urllib.parse.quote.
        - Autenticación con CSFLOAT_API_KEY si está disponible (cabecera Authorization).
        - Impersonación Chrome vía curl_cffi para bypass de Cloudflare TLS.
        - Pausa de 0.3s entre consultas para no saturar la API.
        - Detiene consultas en este ciclo si detecta X-RateLimit-Remaining <= 1 o HTTP 429.
        - Caché en memoria con TTL de 10 minutos.
        """
        now = time.time()
        if market_hash_name in self.csfloat_cache:
            entry = self.csfloat_cache[market_hash_name]
            if now - entry["timestamp"] < self.cache_ttl:
                return entry["price"]

        if self.csfloat_rate_limited:
            # Si ya se detectó que nos quedamos sin cuota en este ciclo, evitar llamada
            if market_hash_name in self.csfloat_cache:
                return self.csfloat_cache[market_hash_name]["price"]
            return None

        # Pausa de cortesía para no saturar la API de CSFloat
        time.sleep(0.3)

        item_quoted = urllib.parse.quote(market_hash_name)
        url = f"https://csfloat.com/api/v1/listings?market_hash_name={item_quoted}&limit=1"

        headers = {
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://csfloat.com/",
            "Origin": "https://csfloat.com",
            "Accept-Language": "en-US,en;q=0.9,es;q=0.8"
        }
        # Añadir API key si está configurada
        if self.csfloat_api_key:
            headers["Authorization"] = self.csfloat_api_key

        try:
            response = self.session.get(url, headers=headers, timeout=10)

            # Comprobar cabeceras de rate limit de CSFloat
            rl_rem = response.headers.get("X-RateLimit-Remaining") or response.headers.get("x-ratelimit-remaining")
            if rl_rem is not None:
                try:
                    if int(rl_rem) <= 1:
                        print(f"[CSFloat] Advertencia: Rate limit casi agotado ({rl_rem} restante). Deteniendo consultas este ciclo.")
                        self.csfloat_rate_limited = True
                except (ValueError, TypeError):
                    pass

            if response.status_code == 200:
                try:
                    data = response.json()
                    listings = data if isinstance(data, list) else data.get("data", [])

                    if listings and isinstance(listings, list) and len(listings) > 0:
                        first = listings[0]
                        price_cents = first.get("price")
                        if price_cents is not None:
                            # CSFloat almacena el precio en céntimos de USD
                            price_usd = float(price_cents) / 100.0
                            price_eur = round(price_usd * get_usd_to_eur_rate(), 2)
                            self.csfloat_cache[market_hash_name] = {"price": price_eur, "timestamp": now}
                            return price_eur
                    else:
                        # Sin listings activos
                        self.csfloat_cache[market_hash_name] = {"price": None, "timestamp": now}
                        return None
                except (json.JSONDecodeError, ValueError) as json_err:
                    print(f"[CSFloat] JSON inválido para '{market_hash_name}' (bloqueo Cloudflare/HTML): {json_err}")
            elif response.status_code == 429:
                print(f"[CSFloat] HTTP 429 Rate Limit para '{market_hash_name}' — deteniendo consultas a CSFloat en este ciclo.")
                self.csfloat_rate_limited = True
            else:
                print(f"[CSFloat] HTTP {response.status_code} para '{market_hash_name}'")
        except Exception as e:
            print(f"[CSFloat] Error consultando '{market_hash_name}': {e}")

        # Retornar valor en caché si existe (incluso caducado) como fallback
        if market_hash_name in self.csfloat_cache:
            return self.csfloat_cache[market_hash_name]["price"]
        return None

    def get_steam_price(self, market_hash_name: str) -> tuple[Optional[float], bool]:
        """
        Consulta la cotización oficial en Steam Community Market para un item específico en EUR (currency=3).
        - Usa URL encoding con urllib.parse.quote.
        - Caché en memoria con TTL de 10 minutos.
        - Retardo de 1.5s entre peticiones para evitar el rate limit HTTP 429 de Steam.
        - Retorna una tupla (precio, rate_limited) donde rate_limited=True indica HTTP 429.
        """
        now = time.time()
        if market_hash_name in self.steam_cache:
            entry = self.steam_cache[market_hash_name]
            if now - entry["timestamp"] < self.cache_ttl:
                return entry["price"], False

        # Pausa de 1.5s para no saturar el rate limit de Steam Market
        time.sleep(1.5)

        item_quoted = urllib.parse.quote(market_hash_name)
        url = f"https://steamcommunity.com/market/priceoverview/?currency=3&appid=730&market_hash_name={item_quoted}"

        headers = {
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://steamcommunity.com/market/",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"
        }

        try:
            response = self.session.get(url, headers=headers, timeout=10)
            if response.status_code == 200:
                try:
                    data = response.json()
                    if data.get("success"):
                        raw_price = data.get("lowest_price") or data.get("median_price")
                        parsed = parse_price_str(raw_price)
                        if parsed is not None:
                            self.steam_cache[market_hash_name] = {"price": parsed, "timestamp": now}
                            return parsed, False
                    self.steam_cache[market_hash_name] = {"price": None, "timestamp": now}
                    return None, False
                except (json.JSONDecodeError, ValueError) as json_err:
                    print(f"[Steam Market] JSON inválido para '{market_hash_name}' (posible bloqueo HTML): {json_err}")
            elif response.status_code == 429:
                print(f"[Steam Market] Rate limit (HTTP 429) para '{market_hash_name}' — deteniendo consultas Steam en este ciclo.")
                # Devuelve rate_limited=True para que el caller detenga el bucle
                if market_hash_name in self.steam_cache:
                    return self.steam_cache[market_hash_name]["price"], True
                return None, True
            else:
                print(f"[Steam Market] HTTP {response.status_code} para '{market_hash_name}'")
        except Exception as e:
            print(f"[Steam Market] Error consultando '{market_hash_name}': {e}")

        # Si tenemos valor en caché (aunque haya caducado), usarlo como fallback de resiliencia
        if market_hash_name in self.steam_cache:
            return self.steam_cache[market_hash_name]["price"], False
        return None, False

    def get_steamwebapi_data(self, market_hash_name: str) -> dict:
        """
        Consulta steamwebapi.com para obtener el precio oficial de Steam Market
        y los precios de marketplaces secundarios (Buff163, Skinport, DMarket, Waxpeer, BitSkins, etc.).
        Convierte todos los importes a EUR usando TIPO_CAMBIO_USD_EUR si vienen en USD.
        Excluye Steam y CSFloat de external_prices (tienen sus propias columnas).
        Incorpora Circuit Breaker: si responde 402/429, bloquea peticiones 24h y avisa solo 1 vez.
        """
        if not self.steamwebapi_key:
            return {"steam_price": None, "external_prices": {}}

        now = time.time()
        # Circuit Breaker: si está bloqueado por 402 o 429 previo, cortar inmediatamente
        if now < self.steamwebapi_blocked_until:
            return {"steam_price": None, "external_prices": {}}

        if market_hash_name in self.steamwebapi_cache:
            entry = self.steamwebapi_cache[market_hash_name]
            if now - entry["timestamp"] < self.cache_ttl:
                return entry["data"]

        item_quoted = urllib.parse.quote(market_hash_name)
        url = (
            f"https://www.steamwebapi.com/steam/api/item"
            f"?market_hash_name={item_quoted}"
            f"&markets=buff163,skinport,dmarket,waxpeer,bitskins,skinbaron,csmoney"
            f"&key={self.steamwebapi_key}"
        )

        headers = {
            "Accept": "application/json",
            "User-Agent": "InvestorApp/1.0"
        }

        try:
            response = self.session.get(url, headers=headers, timeout=10)
            if response.status_code == 200:
                try:
                    data = response.json()
                    is_usd = data.get("currency", "USD").upper() == "USD"
                    fx_rate = get_usd_to_eur_rate() if is_usd else 1.0

                    # 1. Precio oficial de Steam Market
                    steam_price: Optional[float] = None
                    raw_steam = (
                        data.get("pricelatestsell") or 
                        data.get("pricelatest") or 
                        data.get("steam_price") or 
                        data.get("price") or
                        data.get("pricelowest")
                    )
                    if raw_steam is not None:
                        parsed_steam = parse_price_str(str(raw_steam))
                        if parsed_steam is not None and parsed_steam > 0:
                            steam_price = round(parsed_steam * fx_rate, 2)

                    # 2. Marketplaces externos (excluyendo Steam, CSFloat y claves genéricas)
                    external_prices: Dict[str, float] = {}

                    def add_external_market(key_name: str, raw_val: any):
                        if not key_name or is_excluded_marketplace(key_name):
                            return
                        p_val = parse_price_str(str(raw_val)) if raw_val is not None else None
                        if p_val is not None and p_val > 0:
                            c_name = get_canonical_market_name(key_name)
                            if not is_excluded_marketplace(c_name):
                                external_prices[c_name] = round(p_val * fx_rate, 2)

                    # Caso A: pricereal es un diccionario
                    pricereal_obj = data.get("pricereal")
                    if isinstance(pricereal_obj, dict):
                        for m_key, m_val in pricereal_obj.items():
                            add_external_market(m_key, m_val)

                    # Caso B: mercados en data.get("markets") o data.get("sellers")
                    markets_obj = data.get("markets") or data.get("marketplaces") or data.get("sellers")
                    if isinstance(markets_obj, dict):
                        for m_key, m_val in markets_obj.items():
                            val = m_val.get("price") if isinstance(m_val, dict) else m_val
                            add_external_market(m_key, val)

                    # Caso C: campos planos tipo pricereal_dmarket, pricereal_skinport...
                    for k, v in data.items():
                        if k.startswith("pricereal_") and v is not None:
                            m_raw = k.replace("pricereal_", "")
                            add_external_market(m_raw, v)

                    result = {
                        "steam_price": steam_price,
                        "external_prices": external_prices
                    }
                    self.steamwebapi_cache[market_hash_name] = {"data": result, "timestamp": now}
                    return result
                except (json.JSONDecodeError, ValueError) as json_err:
                    print(f"[Steamwebapi] JSON inválido para '{market_hash_name}': {json_err}")
            elif response.status_code in (402, 429):
                # Circuit Breaker: guardar bloqueo de 24 horas y mostrar aviso solo 1 vez
                self.steamwebapi_blocked_until = now + 86400  # 24 horas
                if not self.steamwebapi_warned:
                    print(f"[Steamwebapi] Circuit Breaker activado (HTTP {response.status_code}): Límite diario alcanzado o plan restringido. Pausando steamwebapi.com durante 24 horas.")
                    self.steamwebapi_warned = True
            else:
                print(f"[Steamwebapi] HTTP {response.status_code} para '{market_hash_name}'")
        except Exception as e:
            print(f"[Steamwebapi] Error consultando '{market_hash_name}': {e}")

        if market_hash_name in self.steamwebapi_cache:
            return self.steamwebapi_cache[market_hash_name]["data"]

        return {"steam_price": None, "external_prices": {}}

    def get_unified_skin_prices(
        self,
        exact_skin_names: List[str],
        db_fallbacks: Optional[Dict[str, dict]] = None
    ) -> Dict[str, dict]:
        """
        Obtiene precios unificados para la lista de skins con sus nombres exactos y completos.
        1. Consulta Skinport y Waxpeer (catálogos globales en 1 petición o desde caché).
        2. Consulta CSFloat (curl_cffi, pausa 0.3s, control de rate limit headers).
        3. Consulta Steam Community Market oficial (pausa 1.5s, break en 429).
        4. Usa steamwebapi.com únicamente como respaldo si no se obtuvo precio de Steam Market.
        5. Aplica filtro de anomalías (> 85% de caída respecto al último precio en SQLite).
        6. Determina el 'precio_real' con la prioridad: CSFloat > Steam > Mejor Externo > Skinport.
        """
        unique_skins = list(set([name.strip() for name in exact_skin_names if name and name.strip()]))
        if not unique_skins:
            return {}

        self.csfloat_rate_limited = False
        steam_rate_limited = False

        # Catálogos en bloque directos (cacheados) - descarga en paralelo para máxima velocidad
        with ThreadPoolExecutor(max_workers=2) as cat_executor:
            f_sp = cat_executor.submit(self.get_skinport_prices)
            f_wp = cat_executor.submit(self.get_waxpeer_prices)
            skinport_catalog = f_sp.result()
            waxpeer_catalog = f_wp.result()

        results: Dict[str, dict] = {}
        fallbacks = db_fallbacks or {}

        for exact_name in unique_skins:
            fb = fallbacks.get(exact_name, {})
            fb_csfloat = fb.get("last_csfloat")
            fb_steam = fb.get("last_steam")
            fb_skinport = fb.get("last_skinport")
            fb_external = fb.get("last_external") or {}

            # 1. CSFloat
            p_csfloat_raw = self.get_csfloat_price(exact_name)
            p_csfloat = filter_anomaly(p_csfloat_raw, fb_csfloat, exact_name, "CSFloat")
            if p_csfloat is None or p_csfloat <= 0:
                p_csfloat = fb_csfloat

            # 2. Integrar Skinport directo
            sp_data = skinport_catalog.get(exact_name) or {}
            p_skinport_direct = sp_data.get("precio_skinport")
            effective_sp = p_skinport_direct if (p_skinport_direct and p_skinport_direct > 0) else fb_skinport

            external_prices: Dict[str, float] = {}
            if effective_sp and effective_sp > 0:
                external_prices["Skinport"] = round(effective_sp, 2)

            # 3. Integrar Waxpeer directo
            wax_price = waxpeer_catalog.get(exact_name)
            if wax_price and wax_price > 0:
                external_prices["Waxpeer"] = round(wax_price, 2)

            # 4. Precio Steam Oficial (Steam Community Market o sugerido de Skinport)
            p_steam_candidate: Optional[float] = None
            if not steam_rate_limited:
                p_steam_raw, rate_limited = self.get_steam_price(exact_name)
                if rate_limited:
                    steam_rate_limited = True
                p_steam_candidate = p_steam_raw or sp_data.get("precio_steam")
            else:
                p_steam_candidate = sp_data.get("precio_steam") or (self.steam_cache.get(exact_name, {}).get("price"))

            # 5. Respaldo con steamwebapi.com: ÚNICAMENTE si no se obtuvo precio válido de Steam Market
            # y el circuit breaker no está activo
            if (
                (p_steam_candidate is None or p_steam_candidate <= 0)
                and (time.time() >= self.steamwebapi_blocked_until)
                and self.steamwebapi_key
            ):
                sw_data = self.get_steamwebapi_data(exact_name)
                sw_steam = sw_data.get("steam_price")
                if sw_steam and sw_steam > 0:
                    p_steam_candidate = sw_steam
                for m_k, m_v in sw_data.get("external_prices", {}).items():
                    if not is_excluded_marketplace(m_k) and m_k not in external_prices and m_v > 0:
                        external_prices[m_k] = round(m_v, 2)

            # Aplicar filtro de anomalías en Steam
            p_steam = filter_anomaly(p_steam_candidate, fb_steam, exact_name, "Steam")
            if p_steam is None or p_steam <= 0:
                p_steam = fb_steam

            # 6. Conservar mercados previos guardados en BD si no están en la consulta actual
            for m_name, m_val in fb_external.items():
                if not is_excluded_marketplace(m_name) and m_name not in external_prices and m_val and m_val > 0:
                    external_prices[m_name] = round(m_val, 2)

            # Limpiar external_prices asegurando que Steam, CSFloat y Min. Externo están excluidos
            external_prices = {
                k: v for k, v in external_prices.items()
                if not is_excluded_marketplace(k) and v is not None and v > 0
            }

            # 7. Determinar 'precio_real': Prioridad CSFloat > Steam > Mejor Externo > Skinport
            best_external = max(external_prices.values()) if external_prices else 0.0
            if p_csfloat is not None and p_csfloat > 0:
                p_real = p_csfloat
            elif p_steam is not None and p_steam > 0:
                p_real = p_steam
            elif best_external > 0:
                p_real = best_external
            elif effective_sp is not None and effective_sp > 0:
                p_real = effective_sp
            else:
                p_real = 0.0

            results[exact_name] = {
                "precio_csfloat": round(p_csfloat, 2) if p_csfloat is not None else None,
                "precio_steam": round(p_steam, 2) if p_steam is not None else None,
                "precio_skinport": round(external_prices.get("Skinport", effective_sp), 2) if (external_prices.get("Skinport") or effective_sp) else None,
                "external_prices": external_prices,
                "precio_real": round(p_real, 2)
            }

        return results
