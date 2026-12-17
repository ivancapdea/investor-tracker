import time
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Dict

from sqlalchemy import func

from database import (
    SessionLocal,
    CryptoInvestment,
    SkinInvestment,
    RealizedTrade,
    PortfolioSnapshot,
)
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
    "Glock-18 Weasel": "Glock-18 | Weasel",
}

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
    "last_updated": 0,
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
        cached = (
            session.query(CryptoInvestment)
            .filter(
                (CryptoInvestment.last_price_eur.isnot(None))
                & (CryptoInvestment.last_price_eur > 0)
            )
            .count()
        )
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
        cached_count = (
            session.query(SkinInvestment)
            .filter(
                (SkinInvestment.last_csfloat_price.isnot(None))
                | (SkinInvestment.last_steam_price.isnot(None))
                | (SkinInvestment.prices_updated_at.isnot(None))
            )
            .count()
        )
        return cached_count > 0
    except Exception as e:
        print(f"[Cache Check] Error comprobando existencia de precios en BD: {e}")
        return False


has_cached_prices = has_cached_skin_prices


def resolve_exact_market_hash_name(skin: SkinInvestment) -> str:
    """
    Construye el market_hash_name exacto y oficial para Steam y CSFloat:
    1. Si el nombre base está en CSGO_MAP (ej: 'MA41-S Nightmare' -> 'M4A1-S | Nightmare'), lo mapea.
    2. Si tiene desgaste y no está ya entre paréntesis en el nombre, lo concatena.
    3. Si es caja/cápsula sin desgaste, respeta el nombre directo.
    """
    raw_name = skin.market_hash_name.strip()
    mapped_base = CSGO_MAP.get(raw_name, raw_name)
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
        full_name = f"{mapped_base} ({clean_wear})"
    else:
        full_name = mapped_base

    return CSGO_MAP.get(full_name, full_name)


def refresh_crypto_prices(force: bool = False):
    """
    Actualiza las cotizaciones de criptomonedas en lote desde CoinGecko
    y las persiste en SQLite (last_price_usd, last_price_eur, coingecko_id, prices_updated_at).
    Caché independiente con TTL de 15 minutos (900s).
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

            custom_map: Dict[str, str] = {}
            for c in cryptos:
                clean_sym = c.symbol.strip().upper()
                clean_cid = c.coin_id.strip().lower()

                if c.coingecko_id and c.coingecko_id.strip():
                    cg_id = c.coingecko_id.strip()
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

            symbols_to_fetch = list(
                set(
                    [c.symbol.strip().upper() for c in cryptos]
                    + [c.coin_id.strip().lower() for c in cryptos]
                )
            )
            fetched = api_client.get_crypto_prices(symbols_to_fetch, force=force, custom_map=custom_map)
            fx_rate = get_usd_to_eur_rate(session)

            now_dt = datetime.utcnow()
            for c in cryptos:
                clean_sym = c.symbol.strip().upper()
                clean_cid = c.coin_id.strip().lower()

                p_info = (
                    fetched.get(c.coingecko_id or "")
                    or fetched.get(clean_sym)
                    or fetched.get(clean_cid)
                    or fetched.get(c.symbol)
                    or {}
                )

                usd_val = float(p_info.get("usd", 0.0) or 0.0) if p_info else 0.0

                if usd_val <= 0:
                    print(f"[Crypto Refresh] Moneda '{clean_sym}' sin precio válido ({usd_val}). Buscando en CoinGecko...")
                    discovered_id = api_client.search_coingecko_id(clean_sym)
                    if discovered_id and discovered_id != c.coingecko_id:
                        c.coingecko_id = discovered_id
                        custom_map[clean_sym] = discovered_id
                        custom_map[clean_cid] = discovered_id
                        retry_fetched = api_client.get_crypto_prices(
                            [discovered_id], force=True, custom_map={clean_sym: discovered_id}
                        )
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
                    if c.last_price_usd and c.last_price_usd > 0:
                        price_entry = {
                            "usd": c.last_price_usd,
                            "eur": c.last_price_eur or round(c.last_price_usd * fx_rate, 6),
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
                        "last_external": s.external_prices,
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
                            "real": datos.get("precio_real", 0.0),
                        }
                        prices_cache["skins"][exact_name] = payload
                        prices_cache["skins"][skin.market_hash_name] = payload
                    else:
                        payload = {
                            "csfloat": skin.last_csfloat_price,
                            "steam": skin.last_steam_price,
                            "skinport": skin.last_skinport_price,
                            "external_prices": skin.external_prices,
                            "real": 0.0,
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


def _resolve_crypto_unit_prices(c: CryptoInvestment, fx_rate: float) -> tuple[float, float]:
    """Obtiene los precios unitarios (USD, EUR) de una criptomoneda desde caché o SQLite."""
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
    return cur_usd, cur_eur


def _resolve_skin_market_prices(s: SkinInvestment) -> dict:
    """Obtiene precios de mercado de una skin (CSFloat > Steam > Mejor Externo > Skinport)."""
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
        price_real_eur = precio_csfloat
    elif precio_steam is not None and precio_steam > 0:
        price_real_eur = precio_steam
    elif best_external > 0:
        price_real_eur = best_external
    elif precio_skinport is not None and precio_skinport > 0:
        price_real_eur = precio_skinport
    else:
        price_real_eur = 0.0

    return {
        "precio_csfloat": precio_csfloat,
        "precio_steam": precio_steam,
        "precio_skinport": precio_skinport,
        "external_prices": external_prices,
        "price_real_eur": price_real_eur,
    }


def _build_active_positions(session, fx_rate: float):
    """
    Serializa las posiciones activas de Crypto y CS Skins aplicando precios cacheados y FX dinámico.
    Compartido entre GET /api/inversiones y GET /api/export/csv.
    """
    cryptos = session.query(CryptoInvestment).all()
    skins = session.query(SkinInvestment).all()

    crypto_list = []
    for c in cryptos:
        current_price_usd, current_price_eur = _resolve_crypto_unit_prices(c, fx_rate)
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
            "pnl_percentage": round(profit_pct, 2),
        })

    skin_list = []
    for s in skins:
        resolved = _resolve_skin_market_prices(s)
        precio_csfloat = resolved["precio_csfloat"]
        precio_steam = resolved["precio_steam"]
        precio_skinport = resolved["precio_skinport"]
        external_prices = resolved["external_prices"]
        price_real_eur = resolved["price_real_eur"]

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
            "pnl_percentage": round(profit_pct, 2),
        })

    return crypto_list, skin_list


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
        _, cur_eur = _resolve_crypto_unit_prices(c, fx_rate)
        crypto_invested += buy_eur * c.amount
        crypto_value += cur_eur * c.amount

    skins_invested = 0.0
    skins_value = 0.0
    for s in skins:
        resolved = _resolve_skin_market_prices(s)
        skins_invested += s.buy_price * s.amount
        skins_value += resolved["price_real_eur"] * s.amount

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
    Registra o actualiza el snapshot diario e intradía del patrimonio en SQLite (portfolio_snapshots).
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
            existing = (
                session.query(PortfolioSnapshot)
                .filter(PortfolioSnapshot.date == today_str)
                .first()
            )
            if existing:
                current_min = existing.min_value_eur if existing.min_value_eur is not None else existing.total_value_eur
                current_max = existing.max_value_eur if existing.max_value_eur is not None else existing.total_value_eur
                existing.total_value_eur = total_value_eur
                existing.min_value_eur = round(min(current_min, total_value_eur), 2)
                existing.max_value_eur = round(max(current_max, total_value_eur), 2)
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
        except Exception as e:
            session.rollback()
            print(f"[Snapshot] Error al registrar snapshot diario: {e}")
        finally:
            if own_session:
                session.close()


def refresh_market_prices(force: bool = False):
    """
    Función unificada que refresca tanto criptomonedas como skins en paralelo
    usando ThreadPoolExecutor y registra el snapshot diario resultante.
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


def ensure_fresh_prices_or_schedule(background_tasks, force: bool = False):
    """
    Si force=True, refresca criptos y skins en paralelo.
    Si force=False, usa carga rápida desde SQLite y programa refrescos en segundo plano si expiró la caché.
    """
    check_session = SessionLocal()
    try:
        crypto_fresh = is_crypto_cache_fresh(check_session)
        has_crypto = has_cached_crypto_prices(check_session)
        skins_fresh = is_skins_cache_fresh(check_session)
        has_skins = has_cached_skin_prices(check_session)
    finally:
        check_session.close()

    if force:
        refresh_market_prices(force=True)
    else:
        if not has_crypto:
            refresh_crypto_prices(force=True)
        elif not crypto_fresh:
            background_tasks.add_task(refresh_crypto_prices, force=True)

        if not has_skins:
            refresh_skin_prices(force=True)
        elif not skins_fresh:
            background_tasks.add_task(refresh_skin_prices, force=True)
