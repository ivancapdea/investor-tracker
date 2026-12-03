import os
import time
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional, Literal, Dict
from contextlib import asynccontextmanager
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, status, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func
import uvicorn

from database import init_db, SessionLocal, CryptoInvestment, SkinInvestment, RealizedTrade, AppSetting, PortfolioSnapshot
from api_manager import APIManager, VERIFIED_CG_MAP, get_usd_to_eur_rate

# Diccionario oficial de mapeo de nombres base y paquetes para Skins CS
CSGO_MAP = {
    "Weapon Case": "CS:GO Weapon Case",
    "Copenhagen Inferno Package": "Copenhagen 2024 Inferno Souvenir Package",
    "Paris Mirage Package": "Paris 2023 Mirage Souvenir Package",
    "Paris Overpass Package": "Paris 2023 Overpass Souvenir Package",
    "Paris Contenders Capsule": "Paris 2023 Contenders Sticker Capsule",
    "Paris Challengers Capsule": "Paris 2023 Challengers Sticker Capsule",
    "Paris Legends Capsule": "Paris 2023 Legends Sticker Capsule",
    "Antwerp Contenders Capsule": "Antwerp 2022 Contenders Sticker Capsule",
    "Antwerp Legends Capsule": "Antwerp 2022 Legends Sticker Capsule",
    "Antwerp Challengers Autograph": "Antwerp 2022 Challengers Autograph Capsule",
    "Antwerp Contenders Autograph": "Antwerp 2022 Contenders Autograph Capsule",
    "MA41-S Nightmare": "M4A1-S | Nightmare",
    "M4A1-S Nightmare": "M4A1-S | Nightmare",
    "USP-S Para Green": "USP-S | Para Green",
    "Glock-18 Weasel": "Glock-18 | Weasel"
}

# Tasa fija USD a EUR para homogeneizar valores
TIPO_CAMBIO_USD_EUR = 0.925

# TTLs independientes: 15 minutos para Crypto (900s), 60 minutos para Skins (3600s)
CRYPTO_CACHE_TTL_SECONDS = 900
SKINS_CACHE_TTL_SECONDS = 3600
CACHE_TTL_SECONDS = SKINS_CACHE_TTL_SECONDS

# Candados independientes para patrón Single-Flight (evitan peticiones simultáneas y bloqueos SQLite)
crypto_refresh_lock = threading.Lock()
skins_refresh_lock = threading.Lock()
snapshot_lock = threading.Lock()
prices_lock = skins_refresh_lock  # Retrocompatibilidad

# Cache de precios en memoria
prices_cache = {
    "crypto": {},
    "skins": {},
    "last_updated": 0
}

api_client = APIManager()


def is_crypto_cache_fresh(session) -> bool:
    """
    Comprueba si la última actualización de precios crypto en SQLite tiene menos de 15 minutos de antigüedad.
    """
    try:
        latest_dt = session.query(func.max(CryptoInvestment.prices_updated_at)).scalar()
        if not latest_dt:
            return False
        now = datetime.now(timezone.utc) if latest_dt.tzinfo else datetime.utcnow()
        elapsed = (now - latest_dt).total_seconds()
        return elapsed < CRYPTO_CACHE_TTL_SECONDS
    except Exception as e:
        print(f"[Crypto Cache TTL] Error comprobando vigencia de caché: {e}")
        return False


def is_skins_cache_fresh(session) -> bool:
    """
    Comprueba si la última actualización de precios de skins en SQLite tiene menos de 60 minutos de antigüedad.
    """
    try:
        latest_dt = session.query(func.max(SkinInvestment.prices_updated_at)).scalar()
        if not latest_dt:
            return False
        now = datetime.now(timezone.utc) if latest_dt.tzinfo else datetime.utcnow()
        elapsed = (now - latest_dt).total_seconds()
        return elapsed < SKINS_CACHE_TTL_SECONDS
    except Exception as e:
        print(f"[Skins Cache TTL] Error comprobando vigencia de caché: {e}")
        return False


is_cache_fresh = is_skins_cache_fresh


def has_cached_crypto_prices(session) -> bool:
    """
    Comprueba si ya existen precios guardados previamente en SQLite para criptos.
    Si no hay criptos registradas en la BD, retorna True (no bloquea).
    """
    try:
        total = session.query(CryptoInvestment).count()
        if total == 0:
            return True
        cached = session.query(CryptoInvestment).filter(
            (CryptoInvestment.last_price_eur.isnot(None)) &
            (CryptoInvestment.last_price_eur > 0)
        ).count()
        return cached > 0
    except Exception as e:
        print(f"[Cache Check] Error comprobando existencia de precios crypto: {e}")
        return False


def has_cached_skin_prices(session) -> bool:
    """
    Comprueba si ya existen precios guardados previamente en SQLite para skins.
    Si no hay skins registradas en la BD, retorna True (no se requiere esperar por skins).
    """
    try:
        total_skins = session.query(SkinInvestment).count()
        if total_skins == 0:
            return True
        cached_count = session.query(SkinInvestment).filter(
            (SkinInvestment.last_csfloat_price.isnot(None)) |
            (SkinInvestment.last_steam_price.isnot(None)) |
            (SkinInvestment.prices_updated_at.isnot(None))
        ).count()
        return cached_count > 0
    except Exception as e:
        print(f"[Cache Check] Error comprobando existencia de precios en BD: {e}")
        return False


has_cached_prices = has_cached_skin_prices


def resolve_exact_market_hash_name(skin: SkinInvestment) -> str:
    """
    Construye el market_hash_name exacto y oficial para Steam y CSFloat:
    1. Si el nombre base está en CSGO_MAP (ej: 'MA41-S Nightmare' -> 'M4A1-S | Nightmare'), lo mapea.
    2. Si tiene desgaste y no está ya entre paréntesis en el nombre, lo concatena:
       'M4A1-S | Nightmare (Field-Tested)'.
    3. Si es caja/cápsula sin desgaste, respeta el nombre directo: 'Shattered Web Case'.
    """
    raw_name = skin.market_hash_name.strip()
    # Mapeo oficial del nombre base si existe
    mapped_base = CSGO_MAP.get(raw_name, raw_name)

    clean_wear = skin.wear.strip() if skin.wear else None

    # Detectar si el nombre ya incluye desgaste entre paréntesis
    has_wear_already = any(ext in mapped_base for ext in [
        "(Factory New)", "(Minimal Wear)", "(Field-Tested)", "(Well-Worn)", "(Battle-Scarred)"
    ])

    if clean_wear and not has_wear_already:
        full_name = f"{mapped_base} ({clean_wear})"
    else:
        full_name = mapped_base

    return CSGO_MAP.get(full_name, full_name)


def refresh_crypto_prices(force: bool = False):
    """
    Actualiza las cotizaciones de criptomonedas en lote desde CoinGecko
    y las persiste en SQLite (last_price_usd, last_price_eur, coingecko_id, prices_updated_at).
    Caché independiente con TTL de 15 minutos (900s).
    Auto-descubre IDs de CoinGecko si no existen o si el precio retorna 0.
    """
    with crypto_refresh_lock:
        session = SessionLocal()
        try:
            if not force and is_crypto_cache_fresh(session):
                return

            if force:
                latest_dt = session.query(func.max(CryptoInvestment.prices_updated_at)).scalar()
                if latest_dt:
                    now = datetime.now(timezone.utc) if latest_dt.tzinfo else datetime.utcnow()
                    if (now - latest_dt).total_seconds() < 10:
                        print("[Single-Flight Crypto] Actualización ya realizada hace <10s. Omitiendo.")
                        return

            cryptos = session.query(CryptoInvestment).all()
            if not cryptos:
                return

            # Preparar mapeo inicial de CoinGecko IDs normalizando tickers
            custom_map: Dict[str, str] = {}
            for c in cryptos:
                clean_sym = c.symbol.strip().upper()
                clean_cid = c.coin_id.strip().lower()

                # 1. Si ya tiene coingecko_id persistido en SQLite
                if c.coingecko_id and c.coingecko_id.strip():
                    cg_id = c.coingecko_id.strip()
                # 2. Si coincide con nuestro mapeo verificado (ej: ASTER -> aster-2, VRA -> verasity, SONIC -> sonic-3)
                elif clean_sym in VERIFIED_CG_MAP:
                    cg_id = VERIFIED_CG_MAP[clean_sym]
                    c.coingecko_id = cg_id
                elif clean_cid.upper() in VERIFIED_CG_MAP:
                    cg_id = VERIFIED_CG_MAP[clean_cid.upper()]
                    c.coingecko_id = cg_id
                else:
                    cg_id = clean_cid

                custom_map[clean_sym] = cg_id
                custom_map[clean_cid] = cg_id
                custom_map[c.symbol] = cg_id

            # Consulta en lote de todas las criptos a CoinGecko
            symbols_to_fetch = list(set([c.symbol.strip().upper() for c in cryptos] + [c.coin_id.strip().lower() for c in cryptos]))
            fetched = api_client.get_crypto_prices(symbols_to_fetch, force=force, custom_map=custom_map)
            fx_rate = get_usd_to_eur_rate(session)

            now_dt = datetime.utcnow()
            for c in cryptos:
                clean_sym = c.symbol.strip().upper()
                clean_cid = c.coin_id.strip().lower()

                p_info = (
                    fetched.get(c.coingecko_id or "") or
                    fetched.get(clean_sym) or
                    fetched.get(clean_cid) or
                    fetched.get(c.symbol) or
                    {}
                )

                usd_val = float(p_info.get("usd", 0.0) or 0.0) if p_info else 0.0

                # Si no obtuvimos precio o vino 0, intentar auto-descubrimiento dinámico vía search API
                if usd_val <= 0:
                    print(f"[Crypto Refresh] Moneda '{clean_sym}' sin precio válido ({usd_val}). Buscando en CoinGecko...")
                    discovered_id = api_client.search_coingecko_id(clean_sym)
                    if discovered_id and discovered_id != c.coingecko_id:
                        c.coingecko_id = discovered_id
                        custom_map[clean_sym] = discovered_id
                        custom_map[clean_cid] = discovered_id
                        # Reintento puntual para el id descubierto
                        retry_fetched = api_client.get_crypto_prices([discovered_id], force=True, custom_map={clean_sym: discovered_id})
                        retry_info = retry_fetched.get(discovered_id) or retry_fetched.get(clean_sym) or {}
                        if retry_info and float(retry_info.get("usd", 0.0) or 0.0) > 0:
                            p_info = retry_info
                            usd_val = float(p_info.get("usd", 0.0) or 0.0)
                            print(f"[Crypto Refresh] Éxito: '{clean_sym}' reasignado a '{discovered_id}' -> {usd_val}$")

                if p_info and usd_val > 0:
                    eur_val = float(p_info.get("eur", 0.0) or 0.0)
                    if eur_val <= 0:
                        eur_val = round(usd_val * fx_rate, 6)

                    c.last_price_usd = usd_val
                    c.last_price_eur = eur_val
                    c.prices_updated_at = now_dt
                    session.add(c)

                    price_entry = {"usd": usd_val, "eur": eur_val}
                    prices_cache["crypto"][c.coin_id] = price_entry
                    prices_cache["crypto"][c.symbol] = price_entry
                    prices_cache["crypto"][clean_sym] = price_entry
                    if c.coingecko_id:
                        prices_cache["crypto"][c.coingecko_id] = price_entry
                else:
                    # Fallback: conservar valores previos de SQLite si existen
                    if c.last_price_usd and c.last_price_usd > 0:
                        price_entry = {
                            "usd": c.last_price_usd,
                            "eur": c.last_price_eur or round(c.last_price_usd * fx_rate, 6)
                        }
                        prices_cache["crypto"][c.coin_id] = price_entry
                        prices_cache["crypto"][c.symbol] = price_entry
                        prices_cache["crypto"][clean_sym] = price_entry
                    else:
                        print(f"[CoinGecko] AVISO: La moneda '{c.symbol}' (ID: {c.coingecko_id or c.coin_id}) no obtuvo cotización y quedó en 0.0.")

            session.commit()
            print(f"[Crypto Refresh] {len(cryptos)} criptomonedas procesadas y persistidas en SQLite.")
        except Exception as e:
            session.rollback()
            print(f"[FastAPI] Error al obtener precios crypto: {e}")
        finally:
            session.close()


def refresh_skin_prices(force: bool = False):
    """
    Actualiza la caché de precios de skins solo si force=True o si la caché de 60 minutos en SQLite ha caducado.
    Asegurado con skins_refresh_lock (Patrón Single-Flight).
    """
    with skins_refresh_lock:
        session = SessionLocal()
        try:
            if not force and is_skins_cache_fresh(session):
                return
            if force:
                latest_dt = session.query(func.max(SkinInvestment.prices_updated_at)).scalar()
                if latest_dt:
                    now = datetime.now(timezone.utc) if latest_dt.tzinfo else datetime.utcnow()
                    if (now - latest_dt).total_seconds() < 10:
                        print("[Single-Flight Skins] Precios actualizados recientemente (<10s). Omitiendo.")
                        return

            current_time = time.time()
            skins = session.query(SkinInvestment).all()

            if skins:
                skin_to_exact = {s.id: resolve_exact_market_hash_name(s) for s in skins}
                exact_names = list(set(skin_to_exact.values()))

                db_fallbacks = {}
                for s in skins:
                    ex_name = skin_to_exact[s.id]
                    db_fallbacks[ex_name] = {
                        "last_csfloat": s.last_csfloat_price,
                        "last_steam": s.last_steam_price,
                        "last_skinport": s.last_skinport_price,
                        "last_external": s.external_prices
                    }

                skin_prices = api_client.get_unified_skin_prices(exact_names, db_fallbacks=db_fallbacks)
                now_dt = datetime.utcnow()

                for skin in skins:
                    exact_name = skin_to_exact[skin.id]
                    datos = skin_prices.get(exact_name) or skin_prices.get(skin.market_hash_name)
                    if datos:
                        p_cf = datos.get("precio_csfloat")
                        p_st = datos.get("precio_steam")
                        p_sp = datos.get("precio_skinport")
                        ext_prices = datos.get("external_prices") or {}

                        if p_cf is not None and p_cf > 0:
                            skin.last_csfloat_price = p_cf
                        if p_st is not None and p_st > 0:
                            skin.last_steam_price = p_st
                        if p_sp is not None and p_sp > 0:
                            skin.last_skinport_price = p_sp
                        if ext_prices:
                            skin.external_prices_json = json.dumps(ext_prices)

                        skin.prices_updated_at = now_dt
                        session.add(skin)

                        payload = {
                            "csfloat": p_cf,
                            "steam": p_st,
                            "skinport": p_sp,
                            "external_prices": ext_prices,
                            "real": datos.get("precio_real", 0.0)
                        }
                        prices_cache["skins"][exact_name] = payload
                        prices_cache["skins"][skin.market_hash_name] = payload
                    else:
                        payload = {
                            "csfloat": skin.last_csfloat_price,
                            "steam": skin.last_steam_price,
                            "skinport": skin.last_skinport_price,
                            "external_prices": skin.external_prices,
                            "real": 0.0
                        }
                        prices_cache["skins"][exact_name] = payload
                        prices_cache["skins"][skin.market_hash_name] = payload

                session.commit()
                prices_cache["last_updated"] = current_time
        except Exception as e:
            session.rollback()
            print(f"[FastAPI] Error al obtener precios unificados de skins: {e}")
        finally:
            session.close()


def compute_portfolio_metrics(session, fx_rate: float) -> dict:
    """
    Calcula los totales brutos en EUR a partir de CryptoInvestment, SkinInvestment y RealizedTrade.
    """
    cryptos = session.query(CryptoInvestment).all()
    skins = session.query(SkinInvestment).all()

    crypto_invested = 0.0
    crypto_value = 0.0
    for c in cryptos:
        buy_eur = c.buy_price * fx_rate
        cached_c = (
            prices_cache["crypto"].get(c.coin_id)
            or prices_cache["crypto"].get(c.symbol)
            or (prices_cache["crypto"].get(c.coingecko_id) if c.coingecko_id else None)
            or {}
        )
        if isinstance(cached_c, dict):
            cur_usd = cached_c.get("usd") or c.last_price_usd or 0.0
            cur_eur = cached_c.get("eur") or c.last_price_eur or (cur_usd * fx_rate if cur_usd else 0.0)
        elif isinstance(cached_c, (float, int)) and cached_c > 0:
            cur_usd = float(cached_c)
            cur_eur = c.last_price_eur or (cur_usd * fx_rate)
        else:
            cur_usd = c.last_price_usd or 0.0
            cur_eur = c.last_price_eur or (cur_usd * fx_rate if cur_usd else 0.0)

        crypto_invested += buy_eur * c.amount
        crypto_value += cur_eur * c.amount

    skins_invested = 0.0
    skins_value = 0.0
    for s in skins:
        exact_name = resolve_exact_market_hash_name(s)
        market_data = (
            prices_cache["skins"].get(exact_name)
            or prices_cache["skins"].get(s.market_hash_name)
            or {}
        )
        raw_csfloat = market_data.get("csfloat")
        raw_steam = market_data.get("steam")
        raw_skinport = market_data.get("skinport")
        raw_external = market_data.get("external_prices")

        precio_csfloat = raw_csfloat if (raw_csfloat is not None and raw_csfloat > 0) else s.last_csfloat_price
        precio_steam = raw_steam if (raw_steam is not None and raw_steam > 0) else s.last_steam_price
        precio_skinport = raw_skinport if (raw_skinport is not None and raw_skinport > 0) else s.last_skinport_price
        external_prices = raw_external if (raw_external is not None and len(raw_external) > 0) else s.external_prices

        best_external = max(external_prices.values()) if external_prices else 0.0

        if precio_csfloat is not None and precio_csfloat > 0:
            real_price = precio_csfloat
        elif precio_steam is not None and precio_steam > 0:
            real_price = precio_steam
        elif best_external > 0:
            real_price = best_external
        elif precio_skinport is not None and precio_skinport > 0:
            real_price = precio_skinport
        else:
            real_price = 0.0

        skins_invested += s.buy_price * s.amount
        skins_value += real_price * s.amount

    total_invested = crypto_invested + skins_invested
    total_value = crypto_value + skins_value
    realized_pnl = session.query(func.sum(RealizedTrade.pnl_eur)).scalar() or 0.0

    return {
        "crypto_invested": crypto_invested,
        "crypto_value": crypto_value,
        "skins_invested": skins_invested,
        "skins_value": skins_value,
        "total_invested": total_invested,
        "total_value": total_value,
        "realized_pnl": realized_pnl,
    }


def record_daily_snapshot(db=None):
    """
    Registra o actualiza el snapshot diario del patrimonio en SQLite (portfolio_snapshots).
    Protegido con snapshot_lock para evitar escrituras concurrentes.
    Si total_value_eur <= 0, no guarda ni sobrescribe el snapshot (regla de integridad).
    """
    with snapshot_lock:
        own_session = db is None
        session = SessionLocal() if own_session else db
        try:
            fx_rate = get_usd_to_eur_rate(session)
            metrics = compute_portfolio_metrics(session, fx_rate)

            total_value_eur = round(metrics["total_value"], 2)
            if total_value_eur <= 0:
                return

            total_invested_eur = round(metrics["total_invested"], 2)
            crypto_value_eur = round(metrics["crypto_value"], 2)
            skins_value_eur = round(metrics["skins_value"], 2)
            realized_pnl_eur = round(metrics["realized_pnl"], 2)

            today_str = datetime.utcnow().strftime("%Y-%m-%d")
            existing = session.query(PortfolioSnapshot).filter(PortfolioSnapshot.date == today_str).first()
            if existing:
                existing.total_value_eur = total_value_eur
                existing.total_invested_eur = total_invested_eur
                existing.crypto_value_eur = crypto_value_eur
                existing.skins_value_eur = skins_value_eur
                existing.realized_pnl_eur = realized_pnl_eur
                session.add(existing)
            else:
                snapshot = PortfolioSnapshot(
                    date=today_str,
                    total_value_eur=total_value_eur,
                    total_invested_eur=total_invested_eur,
                    crypto_value_eur=crypto_value_eur,
                    skins_value_eur=skins_value_eur,
                    realized_pnl_eur=realized_pnl_eur,
                )
                session.add(snapshot)
            session.commit()
        except Exception as e:
            session.rollback()
            print(f"[Snapshot] Error al registrar snapshot diario: {e}")
        finally:
            if own_session:
                session.close()


def refresh_market_prices(force: bool = False):
    """
    Función unificada que refresca tanto criptomonedas como skins en paralelo
    usando ThreadPoolExecutor para minimizar el tiempo de respuesta.
    """
    with ThreadPoolExecutor(max_workers=2) as executor:
        f_crypto = executor.submit(refresh_crypto_prices, force)
        f_skins = executor.submit(refresh_skin_prices, force)
        f_crypto.result()
        f_skins.result()

    try:
        record_daily_snapshot()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    session = SessionLocal()
    try:
        # Criptomonedas: refresco síncrono si no hay precios previos, o asíncrono si la caché caducó
        if not has_cached_crypto_prices(session):
            refresh_crypto_prices(force=True)
        elif not is_crypto_cache_fresh(session):
            threading.Thread(target=refresh_crypto_prices, args=(True,), daemon=True).start()

        # Skins: refresco síncrono si no hay precios previos, o asíncrono si la caché caducó
        if not has_cached_skin_prices(session):
            refresh_skin_prices(force=True)
        elif not is_skins_cache_fresh(session):
            threading.Thread(target=refresh_skin_prices, args=(True,), daemon=True).start()
    finally:
        session.close()
    yield


app = FastAPI(
    title="API Gestor de Inversiones",
    description="Servidor REST para gestión de inversiones de Criptomonedas y CS Skins",
    version="1.0.0",
    lifespan=lifespan
)

# Configuración de CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Modelos Pydantic para validación de entrada
class NuevaInversion(BaseModel):
    tipo: Literal["crypto", "skin"] = Field(..., description="Tipo de activo: 'crypto' o 'skin'")
    # Campos para Crypto
    coin_id: Optional[str] = Field(None, description="Identificador para la API (ej: 'bitcoin', 'ethereum')")
    symbol: Optional[str] = Field(None, description="Ticker de la moneda (ej: 'BTC', 'ETH')")
    # Campos para Skin
    market_hash_name: Optional[str] = Field(None, description="Nombre de mercado de Steam del item")
    wear: Optional[str] = Field(None, description="Exterior/desgaste (ej: 'Field-Tested')")
    float_value: Optional[float] = Field(None, description="Float del arma (opcional)")
    # Campos comunes
    amount: float = Field(..., gt=0, description="Cantidad adquirida")
    buy_price: float = Field(..., ge=0, description="Precio unitario de compra (USD para crypto, EUR para skins)")


class EditarInversion(BaseModel):
    amount: float = Field(..., gt=0, description="Cantidad")
    buy_price: float = Field(..., ge=0, description="Precio unitario de compra (USD para crypto, EUR para skins)")
    symbol: Optional[str] = Field(None, description="Ticker de la moneda (ej: 'BTC', 'ETH')")
    coin_id: Optional[str] = Field(None, description="Identificador CoinGecko (ej: 'bitcoin')")
    market_hash_name: Optional[str] = Field(None, description="Nombre de mercado de Steam del item")
    wear: Optional[str] = Field(None, description="Exterior/desgaste (ej: 'Field-Tested')")
    float_value: Optional[float] = Field(None, description="Float del arma (opcional)")


class RegistrarVenta(BaseModel):
    amount_sold: float = Field(..., gt=0, description="Cantidad a vender")
    sell_price: float = Field(..., ge=0, description="Precio unitario de venta (USD para crypto, EUR para skins)")


@app.get("/api/inversiones")
def get_inversiones(background_tasks: BackgroundTasks, force: bool = False):
    check_session = SessionLocal()
    try:
        crypto_fresh = is_crypto_cache_fresh(check_session)
        has_crypto = has_cached_crypto_prices(check_session)
        skins_fresh = is_skins_cache_fresh(check_session)
        has_skins = has_cached_skin_prices(check_session)
    finally:
        check_session.close()

    if force:
        # Refresco forzado: actualiza criptomonedas y skins en paralelo vía ThreadPoolExecutor
        refresh_market_prices(force=True)
    else:
        # Carga rápida: síncrono solo si no hay precios previos en SQLite; background si expiró (>15m crypto, >60m skins)
        if not has_crypto:
            refresh_crypto_prices(force=True)
        elif not crypto_fresh:
            background_tasks.add_task(refresh_crypto_prices, force=True)

        if not has_skins:
            refresh_skin_prices(force=True)
        elif not skins_fresh:
            background_tasks.add_task(refresh_skin_prices, force=True)

    session = SessionLocal()
    try:
        fx_rate = get_usd_to_eur_rate(session, force=force)
        cryptos = session.query(CryptoInvestment).all()
        skins = session.query(SkinInvestment).all()

        crypto_list = []
        for c in cryptos:
            # Recuperar de memoria o directamente de las columnas persistentes en SQLite
            cached_c = prices_cache["crypto"].get(c.coin_id) or prices_cache["crypto"].get(c.symbol) or {}
            if isinstance(cached_c, dict):
                current_price_usd = cached_c.get("usd") or c.last_price_usd or 0.0
                current_price_eur = cached_c.get("eur") or c.last_price_eur or (current_price_usd * fx_rate if current_price_usd else 0.0)
            elif isinstance(cached_c, (float, int)) and cached_c > 0:
                current_price_usd = float(cached_c)
                current_price_eur = c.last_price_eur or (current_price_usd * fx_rate)
            else:
                current_price_usd = c.last_price_usd or 0.0
                current_price_eur = c.last_price_eur or (current_price_usd * fx_rate if current_price_usd else 0.0)

            buy_price_eur = c.buy_price * fx_rate

            total_value_eur = current_price_eur * c.amount
            total_invested_eur = buy_price_eur * c.amount
            profit_eur = total_value_eur - total_invested_eur
            profit_pct = ((profit_eur / total_invested_eur) * 100.0) if total_invested_eur > 0 else 0.0

            crypto_list.append({
                "id": c.id,
                "coin_id": c.coin_id,
                "symbol": c.symbol,
                "amount": c.amount,
                "buy_price": c.buy_price,
                "buy_price_eur": round(buy_price_eur, 4),
                "current_price_usd": round(current_price_usd, 6),
                "current_price_eur": round(current_price_eur, 6),
                "total_invested_eur": round(total_invested_eur, 2),
                "total_value_eur": round(total_value_eur, 2),
                "pnl_eur": round(profit_eur, 2),
                "pnl_percentage": round(profit_pct, 2)
            })

        skin_list = []
        for s in skins:
            exact_name = resolve_exact_market_hash_name(s)
            market_data = (
                prices_cache["skins"].get(exact_name) or
                prices_cache["skins"].get(s.market_hash_name) or
                {"steam": None, "csfloat": None, "skinport": None, "external_prices": {}, "real": 0.0}
            )
            raw_csfloat = market_data.get("csfloat")
            raw_steam = market_data.get("steam")
            raw_skinport = market_data.get("skinport")
            raw_external = market_data.get("external_prices")

            # Fallback al último precio válido guardado en la BD si la API falla o devuelve 403/429
            precio_csfloat = raw_csfloat if (raw_csfloat is not None and raw_csfloat > 0) else s.last_csfloat_price
            precio_steam = raw_steam if (raw_steam is not None and raw_steam > 0) else s.last_steam_price
            precio_skinport = raw_skinport if (raw_skinport is not None and raw_skinport > 0) else s.last_skinport_price
            external_prices = raw_external if (raw_external is not None and len(raw_external) > 0) else s.external_prices

            best_external = max(external_prices.values()) if external_prices else 0.0

            # Prioridad de cotización real: CSFloat > Steam > Mejor Externo > Skinport
            if precio_csfloat is not None and precio_csfloat > 0:
                price_real_eur = precio_csfloat
            elif precio_steam is not None and precio_steam > 0:
                price_real_eur = precio_steam
            elif best_external > 0:
                price_real_eur = best_external
            elif precio_skinport is not None and precio_skinport > 0:
                price_real_eur = precio_skinport
            else:
                price_real_eur = 0.0

            total_invested_eur = s.buy_price * s.amount
            total_value_eur = price_real_eur * s.amount
            profit_eur = total_value_eur - total_invested_eur
            profit_pct = ((profit_eur / total_invested_eur) * 100.0) if total_invested_eur > 0 else 0.0

            skin_list.append({
                "id": s.id,
                "market_hash_name": s.market_hash_name,
                "wear": s.wear,
                "float_value": s.float_value,
                "amount": s.amount,
                "buy_price_eur": round(s.buy_price, 2),
                "precio_csfloat": round(precio_csfloat, 2) if precio_csfloat is not None else None,
                "precio_steam": round(precio_steam, 2) if precio_steam is not None else None,
                "precio_skinport": round(precio_skinport, 2) if precio_skinport is not None else None,
                "external_prices": external_prices,
                "price_steam_eur": round(precio_steam, 2) if precio_steam is not None else 0.0,
                "price_real_eur": round(price_real_eur, 2),
                "total_invested_eur": round(total_invested_eur, 2),
                "total_value_eur": round(total_value_eur, 2),
                "pnl_eur": round(profit_eur, 2),
                "pnl_percentage": round(profit_pct, 2)
            })

        realized_trades = session.query(RealizedTrade).order_by(RealizedTrade.sold_at.desc(), RealizedTrade.id.desc()).all()
        trades_list = []
        for t in realized_trades:
            trades_list.append({
                "id": t.id,
                "asset_type": t.asset_type,
                "asset_name": t.asset_name,
                "detail": t.detail,
                "amount_sold": t.amount_sold,
                "buy_price_eur": round(t.buy_price_eur, 4),
                "sell_price_eur": round(t.sell_price_eur, 4),
                "pnl_eur": round(t.pnl_eur, 2),
                "pnl_percentage": round(t.pnl_percentage, 2),
                "sold_at": t.sold_at.isoformat() if t.sold_at else None
            })

        try:
            record_daily_snapshot(session)
        except Exception:
            pass

        return {
            "cryptos": crypto_list,
            "skins": skin_list,
            "realized_trades": trades_list,
            "usd_eur_rate": round(fx_rate, 6)
        }
    finally:
        session.close()


@app.post("/api/inversiones", status_code=status.HTTP_201_CREATED)
def post_inversion(item: NuevaInversion):
    session = SessionLocal()
    try:
        if item.tipo == "crypto":
            if not item.coin_id or not item.symbol:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Para activos 'crypto' son obligatorios 'coin_id' y 'symbol'."
                )
            record = CryptoInvestment(
                coin_id=item.coin_id.strip().lower(),
                symbol=item.symbol.strip().upper(),
                amount=float(item.amount),
                buy_price=float(item.buy_price)
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            refresh_crypto_prices(force=True)
            return {
                "message": "Inversión de criptomoneda registrada con éxito.",
                "id": record.id,
                "tipo": "crypto"
            }

        elif item.tipo == "skin":
            if not item.market_hash_name:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Para activos 'skin' es obligatorio 'market_hash_name'."
                )
            clean_wear = item.wear.strip() if item.wear else None
            record = SkinInvestment(
                market_hash_name=item.market_hash_name.strip(),
                wear=clean_wear,
                float_value=float(item.float_value) if item.float_value is not None else None,
                amount=int(item.amount),
                buy_price=float(item.buy_price)
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            refresh_skin_prices(force=True)
            return {
                "message": "Inversión de CS Skin registrada con éxito.",
                "id": record.id,
                "tipo": "skin"
            }
    finally:
        session.close()


@app.get("/api/resumen")
def get_resumen(background_tasks: BackgroundTasks, force: bool = False):
    check_session = SessionLocal()
    try:
        crypto_fresh = is_crypto_cache_fresh(check_session)
        has_crypto = has_cached_crypto_prices(check_session)
        skins_fresh = is_skins_cache_fresh(check_session)
        has_skins = has_cached_skin_prices(check_session)
    finally:
        check_session.close()

    if force:
        # Refresco forzado: actualiza criptomonedas y skins en paralelo vía ThreadPoolExecutor
        refresh_market_prices(force=True)
    else:
        # Carga rápida: síncrono solo si no hay precios previos en SQLite; background si expiró (>15m crypto, >60m skins)
        if not has_crypto:
            refresh_crypto_prices(force=True)
        elif not crypto_fresh:
            background_tasks.add_task(refresh_crypto_prices, force=True)

        if not has_skins:
            refresh_skin_prices(force=True)
        elif not skins_fresh:
            background_tasks.add_task(refresh_skin_prices, force=True)

    session = SessionLocal()
    try:
        fx_rate = get_usd_to_eur_rate(session, force=force)
        metrics = compute_portfolio_metrics(session, fx_rate)

        crypto_invested = metrics["crypto_invested"]
        crypto_value = metrics["crypto_value"]
        skins_invested = metrics["skins_invested"]
        skins_value = metrics["skins_value"]
        total_portfolio_invested = metrics["total_invested"]
        total_portfolio_value = metrics["total_value"]
        total_realized_pnl = metrics["realized_pnl"]

        crypto_profit = crypto_value - crypto_invested
        crypto_profit_pct = (crypto_profit / crypto_invested * 100.0) if crypto_invested > 0 else 0.0

        skins_profit = skins_value - skins_invested
        skins_profit_pct = (skins_profit / skins_invested * 100.0) if skins_invested > 0 else 0.0

        total_profit = total_portfolio_value - total_portfolio_invested
        total_profit_pct = (total_profit / total_portfolio_invested * 100.0) if total_portfolio_invested > 0 else 0.0

        pct_crypto_balance = (crypto_value / total_portfolio_value * 100.0) if total_portfolio_value > 0 else 0.0
        pct_skins_balance = (skins_value / total_portfolio_value * 100.0) if total_portfolio_value > 0 else 0.0

        try:
            record_daily_snapshot(session)
        except Exception:
            pass

        return {
            "total_value_eur": round(total_portfolio_value, 2),
            "total_invested_eur": round(total_portfolio_invested, 2),
            "total_pnl_eur": round(total_profit, 2),
            "total_pnl_percentage": round(total_profit_pct, 2),
            "total_realized_pnl_eur": round(total_realized_pnl, 2),
            "usd_eur_rate": round(fx_rate, 6),
            "breakdown": {
                "crypto": {
                    "total_value_eur": round(crypto_value, 2),
                    "total_invested_eur": round(crypto_invested, 2),
                    "pnl_eur": round(crypto_profit, 2),
                    "pnl_percentage": round(crypto_profit_pct, 2),
                    "allocation_percentage": round(pct_crypto_balance, 2)
                },
                "skins": {
                    "total_value_eur": round(skins_value, 2),
                    "total_invested_eur": round(skins_invested, 2),
                    "pnl_eur": round(skins_profit, 2),
                    "pnl_percentage": round(skins_profit_pct, 2),
                    "allocation_percentage": round(pct_skins_balance, 2)
                }
            }
        }
    finally:
        session.close()


@app.put("/api/inversiones/{tipo}/{item_id}")
def update_inversion(tipo: str, item_id: int, payload: EditarInversion):
    tipo_clean = tipo.strip().lower()
    if tipo_clean not in ("crypto", "skin"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de inversión inválido. Debe ser 'crypto' o 'skin'."
        )

    session = SessionLocal()
    try:
        if tipo_clean == "crypto":
            record = session.query(CryptoInvestment).filter(CryptoInvestment.id == item_id).first()
            if not record:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Inversión crypto con ID {item_id} no encontrada."
                )

            record.amount = float(payload.amount)
            record.buy_price = float(payload.buy_price)

            symbol_changed = False
            if payload.symbol and payload.symbol.strip():
                clean_sym = payload.symbol.strip().upper()
                if clean_sym != record.symbol:
                    record.symbol = clean_sym
                    symbol_changed = True

            if payload.coin_id and payload.coin_id.strip():
                clean_cid = payload.coin_id.strip().lower()
                if clean_cid != record.coin_id:
                    record.coin_id = clean_cid
                    symbol_changed = True

            if symbol_changed:
                record.coingecko_id = None
                record.last_price_usd = None
                record.last_price_eur = None
                record.prices_updated_at = None

            session.commit()
            session.refresh(record)

            if symbol_changed:
                refresh_crypto_prices(force=True)

            return {
                "message": "Inversión crypto actualizada correctamente.",
                "id": record.id,
                "tipo": "crypto"
            }

        else:  # skin
            record = session.query(SkinInvestment).filter(SkinInvestment.id == item_id).first()
            if not record:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Inversión skin con ID {item_id} no encontrada."
                )

            try:
                skin_amount = int(payload.amount)
                if skin_amount < 1:
                    raise ValueError()
            except (ValueError, TypeError):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="La cantidad para skins debe ser un número entero mayor o igual a 1."
                )

            record.amount = skin_amount
            record.buy_price = float(payload.buy_price)

            item_changed = False
            if payload.market_hash_name and payload.market_hash_name.strip():
                clean_mhn = payload.market_hash_name.strip()
                if clean_mhn != record.market_hash_name:
                    record.market_hash_name = clean_mhn
                    item_changed = True

            if payload.wear is not None:
                clean_wear = payload.wear.strip() if payload.wear.strip() else None
                if clean_wear != record.wear:
                    record.wear = clean_wear
                    item_changed = True

            if payload.float_value is not None:
                record.float_value = float(payload.float_value) if payload.float_value else None

            if item_changed:
                record.last_csfloat_price = None
                record.last_steam_price = None
                record.last_skinport_price = None
                record.external_prices_json = None
                record.prices_updated_at = None

            session.commit()
            session.refresh(record)

            if item_changed:
                refresh_skin_prices(force=True)

            return {
                "message": "Inversión skin actualizada correctamente.",
                "id": record.id,
                "tipo": "skin"
            }
    finally:
        session.close()


@app.delete("/api/inversiones/{tipo}/{item_id}")
def delete_inversion(tipo: str, item_id: int):
    tipo_clean = tipo.strip().lower()
    if tipo_clean not in ("crypto", "skin"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de inversión inválido. Debe ser 'crypto' o 'skin'."
        )

    session = SessionLocal()
    try:
        if tipo_clean == "crypto":
            record = session.query(CryptoInvestment).filter(CryptoInvestment.id == item_id).first()
        else:
            record = session.query(SkinInvestment).filter(SkinInvestment.id == item_id).first()

        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Inversión {tipo_clean} con ID {item_id} no encontrada."
            )

        session.delete(record)
        session.commit()

        return {
            "message": f"Inversión {tipo_clean} eliminada correctamente.",
            "id": item_id,
            "tipo": tipo_clean
        }
    finally:
        session.close()


@app.post("/api/inversiones/{tipo}/{item_id}/vender")
def registrar_venta(tipo: str, item_id: int, payload: RegistrarVenta):
    tipo_clean = tipo.strip().lower()
    if tipo_clean not in ("crypto", "skin"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de inversión inválido. Debe ser 'crypto' o 'skin'."
        )

    if payload.amount_sold <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La cantidad a vender debe ser mayor que 0."
        )

    if payload.sell_price < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El precio de venta no puede ser negativo."
        )

    session = SessionLocal()
    try:
        if tipo_clean == "crypto":
            record = session.query(CryptoInvestment).filter(CryptoInvestment.id == item_id).first()
            if not record:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Inversión crypto con ID {item_id} no encontrada."
                )

            if payload.amount_sold > (record.amount + 1e-9):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"La cantidad a vender ({payload.amount_sold}) supera la posición disponible ({record.amount})."
                )

            # Ratio de conversión USD a EUR
            if record.last_price_eur and record.last_price_usd and record.last_price_usd > 0:
                fx_rate = record.last_price_eur / record.last_price_usd
            else:
                fx_rate = get_usd_to_eur_rate(session)

            buy_price_eur = record.buy_price * fx_rate
            sell_price_eur = payload.sell_price * fx_rate
            amount_sold = min(float(payload.amount_sold), record.amount)

            asset_name = record.symbol
            detail = record.coin_id

            pnl_eur = (sell_price_eur - buy_price_eur) * amount_sold
            pnl_percentage = ((sell_price_eur - buy_price_eur) / buy_price_eur * 100.0) if buy_price_eur > 0 else 0.0

            trade = RealizedTrade(
                asset_type="crypto",
                asset_name=asset_name,
                detail=detail,
                amount_sold=amount_sold,
                buy_price_eur=round(buy_price_eur, 4),
                sell_price_eur=round(sell_price_eur, 4),
                pnl_eur=round(pnl_eur, 2),
                pnl_percentage=round(pnl_percentage, 2),
                sold_at=datetime.utcnow()
            )
            session.add(trade)

            remaining_amount = record.amount - amount_sold
            if remaining_amount <= 1e-8:
                session.delete(record)
                remaining_amount = 0.0
            else:
                record.amount = remaining_amount
                session.add(record)

            session.commit()
            return {
                "message": "Venta de criptomoneda registrada con éxito.",
                "trade_id": trade.id,
                "pnl_eur": round(pnl_eur, 2),
                "pnl_percentage": round(pnl_percentage, 2),
                "remaining_amount": round(remaining_amount, 8)
            }

        else:  # skin
            record = session.query(SkinInvestment).filter(SkinInvestment.id == item_id).first()
            if not record:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Inversión skin con ID {item_id} no encontrada."
                )

            try:
                amount_sold_int = int(payload.amount_sold)
                if amount_sold_int != payload.amount_sold or amount_sold_int < 1:
                    raise ValueError()
            except (ValueError, TypeError):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="La cantidad a vender para skins debe ser un número entero mayor o igual a 1."
                )

            if amount_sold_int > record.amount:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"La cantidad a vender ({amount_sold_int}) supera las unidades disponibles ({record.amount})."
                )

            buy_price_eur = record.buy_price
            sell_price_eur = payload.sell_price
            amount_sold = float(amount_sold_int)

            asset_name = resolve_exact_market_hash_name(record)
            detail = record.wear

            pnl_eur = (sell_price_eur - buy_price_eur) * amount_sold
            pnl_percentage = ((sell_price_eur - buy_price_eur) / buy_price_eur * 100.0) if buy_price_eur > 0 else 0.0

            trade = RealizedTrade(
                asset_type="skin",
                asset_name=asset_name,
                detail=detail,
                amount_sold=amount_sold,
                buy_price_eur=round(buy_price_eur, 4),
                sell_price_eur=round(sell_price_eur, 4),
                pnl_eur=round(pnl_eur, 2),
                pnl_percentage=round(pnl_percentage, 2),
                sold_at=datetime.utcnow()
            )
            session.add(trade)

            remaining_amount = record.amount - amount_sold_int
            if remaining_amount <= 0:
                session.delete(record)
                remaining_amount = 0
            else:
                record.amount = remaining_amount
                session.add(record)

            session.commit()
            return {
                "message": "Venta de skin registrada con éxito.",
                "trade_id": trade.id,
                "pnl_eur": round(pnl_eur, 2),
                "pnl_percentage": round(pnl_percentage, 2),
                "remaining_amount": remaining_amount
            }
    finally:
        session.close()


@app.delete("/api/realized-trades/{trade_id}")
def delete_realized_trade(trade_id: int):
    session = SessionLocal()
    try:
        trade = session.query(RealizedTrade).filter(RealizedTrade.id == trade_id).first()
        if not trade:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Operación con ID {trade_id} no encontrada."
            )
        session.delete(trade)
        session.commit()
        return {"status": "deleted", "id": trade_id}
    finally:
        session.close()


@app.get("/api/snapshots")
def get_snapshots(limit: int = 365):
    session = SessionLocal()
    try:
        safe_limit = max(1, min(limit, 3650))
        rows = (
            session.query(PortfolioSnapshot)
            .order_by(PortfolioSnapshot.date.desc())
            .limit(safe_limit)
            .all()
        )
        rows.reverse()  # Orden cronológico ascendente (date ASC)
        return [
            {
                "id": row.id,
                "date": row.date,
                "total_value_eur": round(row.total_value_eur, 2),
                "total_invested_eur": round(row.total_invested_eur, 2),
                "crypto_value_eur": round(row.crypto_value_eur, 2),
                "skins_value_eur": round(row.skins_value_eur, 2),
                "realized_pnl_eur": round(row.realized_pnl_eur, 2),
            }
            for row in rows
        ]
    finally:
        session.close()


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
