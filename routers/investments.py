import math
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, HTTPException, status

from database import SessionLocal, CryptoInvestment, SkinInvestment, RealizedTrade, last_daily_backup
from api_manager import get_usd_to_eur_rate, get_usd_to_eur_rates_on, is_usd_to_eur_rate_recent
from schemas import NuevaInversion, EditarInversion, FechasCompra, RegistrarVenta
from services.portfolio_service import (
    build_active_positions,
    build_stablecoins,
    crypto_buy_price_eur,
    ensure_fresh_prices,
    is_refreshing,
    iso_utc,
    load_skin_references,
    record_daily_snapshot,
    resolve_exact_market_hash_name,
    start_refresh,
)

router = APIRouter(prefix="/api", tags=["Investments"])

# El frontend comprueba esta versión para avisar si el servidor en marcha es antiguo
API_VERSION = 10


def _validate_asset_type(tipo: str) -> str:
    tipo_clean = tipo.strip().lower()
    if tipo_clean not in ("crypto", "skin"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de inversión inválido. Debe ser 'crypto' o 'skin'.",
        )
    return tipo_clean


def _get_or_404(session, tipo: str, item_id: int):
    model_cls = CryptoInvestment if tipo == "crypto" else SkinInvestment
    record = session.get(model_cls, item_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inversión {tipo} con ID {item_id} no encontrada.",
        )
    return record


def _whole_units(amount: float) -> int:
    """Las skins son indivisibles: rechaza decimales en lugar de truncarlos."""
    if amount != int(amount) or amount < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La cantidad para skins debe ser un número entero mayor o igual a 1.",
        )
    return int(amount)


def _fx_rate_for(session, day: date | None, rates: dict[str, float] | None = None) -> tuple[float, bool]:
    """Cambio USD->EUR para una fecha, de rates si ya se consultó. Retorna (tasa, es_estimada)."""
    if day is not None and day < date.today():
        key = day.isoformat()
        rate = (get_usd_to_eur_rates_on([key]) if rates is None else rates).get(key)
        if rate:
            return rate, False
    # Sin fecha, o sin el cambio de esa fecha, solo queda el último conocido
    rate = get_usd_to_eur_rate(session)
    return rate, day is None or day < date.today() or not is_usd_to_eur_rate_recent(session)


def _fx_warning(estimated: bool, day: date | None) -> str:
    if estimated and day is not None:
        return " No se pudo consultar el cambio USD/EUR de esa fecha: se ha usado uno aproximado."
    return ""


def _set_crypto_buy_date(
    session, record: CryptoInvestment, day: date, rates: dict[str, float] | None = None
) -> str:
    """Guarda la fecha de compra y el cambio de ese día. Retorna un aviso si no se pudo consultar."""
    fx_rate, estimated = _fx_rate_for(session, day, rates)
    warning = _fx_warning(estimated, day)
    # Sin cambio histórico disponible se mantiene el que ya tenía la posición
    if not estimated or record.buy_fx_rate is None:
        record.buy_fx_rate = fx_rate
    else:
        warning = " No se pudo consultar el cambio USD/EUR de esa fecha: se mantiene el anterior."
    # Lo pagado en euros no cambia con la fecha: se ajusta su equivalente en dólares
    if record.paid_price_eur is not None:
        record.buy_price = record.paid_price_eur / record.buy_fx_rate
    record.buy_fx_estimated = estimated
    record.buy_date = day.isoformat()
    return warning


@router.get("/inversiones")
def get_inversiones(force: bool = False, passive: bool = False):
    """
    Cartera completa. Con passive=true no se piden cotizaciones: la página abierta puede consultarla
    a menudo sin aumentar las peticiones a los mercados.
    """
    session = SessionLocal()
    try:
        if not passive:
            ensure_fresh_prices(session, force=force)
        refreshing = is_refreshing()
        fx_rate = get_usd_to_eur_rate(session)
        references = load_skin_references(session)
        crypto_list, skin_list = build_active_positions(session, fx_rate, references)

        realized_trades = (
            session.query(RealizedTrade)
            .order_by(RealizedTrade.sold_at.desc(), RealizedTrade.id.desc())
            .all()
        )
        trades_list = [
            {
                "id": t.id,
                "asset_type": t.asset_type,
                "asset_name": t.asset_name,
                "detail": t.detail,
                "amount_sold": t.amount_sold,
                "buy_price_eur": round(t.buy_price_eur, 10),
                "sell_price_eur": round(t.sell_price_eur, 10),
                "pnl_eur": round(t.pnl_eur, 2),
                "pnl_percentage": round(t.pnl_percentage, 2),
                "buy_date": t.buy_date,
                "fees_eur": t.fees_eur or 0.0,
                "sold_at": iso_utc(t.sold_at),
            }
            for t in realized_trades
        ]

        # Durante un refresco hay precios a medias: el snapshot se guarda al terminar
        if not refreshing:
            record_daily_snapshot(session)

        last_backup = last_daily_backup()
        return {
            "api_version": API_VERSION,
            "refreshing": refreshing,
            "cryptos": crypto_list,
            "skins": skin_list,
            "stablecoins": build_stablecoins(session, fx_rate),
            "realized_trades": trades_list,
            "usd_eur_rate": round(fx_rate, 6),
            # Histórico de skins: último día anterior a hoy, con el que se comparan, y primer día guardado
            "previous_day": references.previous_day,
            "history_since": references.since,
            "last_backup_at": last_backup.isoformat() if last_backup else None,
        }
    finally:
        session.close()


@router.post("/inversiones", status_code=status.HTTP_201_CREATED)
def post_inversion(item: NuevaInversion):
    buy_date = item.buy_date.isoformat() if item.buy_date else None
    warning = ""
    session = SessionLocal()
    try:
        if item.tipo == "crypto":
            coin_id = (item.coin_id or "").strip().lower()
            symbol = (item.symbol or "").strip().upper()
            if not coin_id or not symbol:
                raise HTTPException(
                    status_code=422,
                    detail="Para activos 'crypto' son obligatorios 'coin_id' y 'symbol'.",
                )
            fx_rate, estimated = _fx_rate_for(session, item.buy_date)
            warning = _fx_warning(estimated, item.buy_date)
            record = CryptoInvestment(
                coin_id=coin_id,
                symbol=symbol,
                amount=item.amount,
                buy_price=item.buy_price / fx_rate if item.buy_currency == "EUR" else item.buy_price,
                paid_price_eur=item.buy_price if item.buy_currency == "EUR" else None,
                buy_fx_rate=fx_rate,
                buy_fx_estimated=estimated,
                buy_date=buy_date,
                fee_eur=item.fee_eur,
            )
        else:
            name = (item.market_hash_name or "").strip()
            if not name:
                raise HTTPException(
                    status_code=422,
                    detail="Para activos 'skin' es obligatorio 'market_hash_name'.",
                )
            record = SkinInvestment(
                market_hash_name=name,
                wear=(item.wear or "").strip() or None,
                float_value=item.float_value,
                amount=_whole_units(item.amount),
                buy_price=item.buy_price,
                buy_date=buy_date,
                fee_eur=item.fee_eur,
            )

        session.add(record)
        session.commit()
        record_id = record.id
    finally:
        session.close()

    # El precio se consulta en segundo plano: guardar no depende de las APIs externas
    start_refresh("crypto" if item.tipo == "crypto" else "skins", ids=[record_id], force=True)
    label = "criptomoneda" if item.tipo == "crypto" else "CS Skin"
    return {
        "message": f"Inversión de {label} registrada con éxito.{warning}",
        "warning": warning.strip() or None,
        "id": record_id,
        "tipo": item.tipo,
    }


def _update_crypto(session, record: CryptoInvestment, payload: EditarInversion) -> tuple[bool, str]:
    """Aplica los cambios y retorna (cambió_el_activo, aviso)."""
    asset_changed = False
    symbol = (payload.symbol or "").strip().upper()
    if symbol and symbol != record.symbol:
        record.symbol = symbol
        asset_changed = True
    coin_id = (payload.coin_id or "").strip().lower()
    if coin_id and coin_id != record.coin_id:
        record.coin_id = coin_id
        asset_changed = True

    # El formulario reenvía el precio en USD aunque no se haya tocado
    if not math.isclose(payload.buy_price, record.buy_price):
        record.buy_price = payload.buy_price
        record.paid_price_eur = None

    warning = ""
    if "buy_date" in payload.model_fields_set:
        new_date = payload.buy_date.isoformat() if payload.buy_date else None
        pending_fx = payload.buy_date is not None and record.buy_fx_estimated
        if new_date != record.buy_date or pending_fx:
            if payload.buy_date is None:
                # Se conserva el último cambio, pero pasa a ser una estimación
                record.buy_date = None
                record.buy_fx_estimated = True
            else:
                warning = _set_crypto_buy_date(session, record, payload.buy_date)

    if asset_changed:
        record.coingecko_id = None
        record.last_price_usd = None
        record.last_price_eur = None
        record.prices_updated_at = None
    return asset_changed, warning


def _update_skin(record: SkinInvestment, payload: EditarInversion) -> bool:
    """Aplica los cambios y retorna si el artículo es otro."""
    previous = resolve_exact_market_hash_name(record)
    sent = payload.model_fields_set

    if payload.market_hash_name and payload.market_hash_name.strip():
        record.market_hash_name = payload.market_hash_name.strip()
    if "wear" in sent:
        record.wear = (payload.wear or "").strip() or None
    if "float_value" in sent:
        record.float_value = payload.float_value
    if "buy_date" in sent:
        record.buy_date = payload.buy_date.isoformat() if payload.buy_date else None

    if resolve_exact_market_hash_name(record) == previous:
        return False
    record.last_csfloat_price = None
    record.last_steam_price = None
    record.last_skinport_price = None
    record.external_prices_json = None
    record.pending_prices_json = None
    record.prices_updated_at = None
    return True


@router.put("/inversiones/fechas-compra")
def put_buy_dates(payload: FechasCompra):
    """Pone fecha a varias compras de cripto y recalcula su coste en EUR con el cambio de cada día."""
    days = {f.id: f.buy_date for f in payload.fechas}
    rates = get_usd_to_eur_rates_on(d.isoformat() for d in days.values() if d < date.today())
    session = SessionLocal()
    try:
        records = session.query(CryptoInvestment).filter(CryptoInvestment.id.in_(days)).all()
        if len(records) != len(days):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Alguna de las compras ya no existe. Recarga la página e inténtalo de nuevo.",
            )
        current_rate = get_usd_to_eur_rate(session)

        def cost() -> float:
            return sum(crypto_buy_price_eur(c, current_rate) * c.amount for c in records)

        before = cost()
        without_rate = sum(
            1 for c in records if _set_crypto_buy_date(session, c, days[c.id], rates)
        )
        cost_change = cost() - before
        session.commit()
    finally:
        session.close()

    count = len(days)
    return {
        "message": "1 fecha guardada." if count == 1 else f"{count} fechas guardadas.",
        "warning": (
            f"No se pudo consultar el cambio USD/EUR de {without_rate} de ellas: "
            "siguen en la lista para que lo intentes más tarde."
            if without_rate
            else None
        ),
        "cost_change_eur": round(cost_change, 2),
    }


@router.put("/inversiones/{tipo}/{item_id}")
def update_inversion(tipo: str, item_id: int, payload: EditarInversion):
    tipo_clean = _validate_asset_type(tipo)
    warning = ""
    session = SessionLocal()
    try:
        record = _get_or_404(session, tipo_clean, item_id)
        if tipo_clean == "crypto":
            record.amount = payload.amount
            asset_changed, warning = _update_crypto(session, record, payload)
        else:
            record.amount = _whole_units(payload.amount)
            record.buy_price = payload.buy_price
            asset_changed = _update_skin(record, payload)
        if "fee_eur" in payload.model_fields_set:
            record.fee_eur = payload.fee_eur or 0.0
        session.commit()
    finally:
        session.close()

    if asset_changed:
        start_refresh("crypto" if tipo_clean == "crypto" else "skins", ids=[item_id], force=True)
    return {
        "message": f"Inversión {tipo_clean} actualizada correctamente.{warning}",
        "warning": warning.strip() or None,
        "id": item_id,
        "tipo": tipo_clean,
    }


@router.delete("/inversiones/{tipo}/{item_id}")
def delete_inversion(tipo: str, item_id: int):
    tipo_clean = _validate_asset_type(tipo)
    session = SessionLocal()
    try:
        model_cls = CryptoInvestment if tipo_clean == "crypto" else SkinInvestment
        record = session.query(model_cls).filter(model_cls.id == item_id).first()

        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Inversión {tipo_clean} con ID {item_id} no encontrada.",
            )

        session.delete(record)
        session.commit()

        return {
            "message": f"Inversión {tipo_clean} eliminada correctamente.",
            "id": item_id,
            "tipo": tipo_clean,
        }
    finally:
        session.close()


@router.post("/inversiones/{tipo}/{item_id}/vender")
def registrar_venta(tipo: str, item_id: int, payload: RegistrarVenta):
    tipo_clean = _validate_asset_type(tipo)
    session = SessionLocal()
    try:
        record = _get_or_404(session, tipo_clean, item_id)

        # La tolerancia absorbe el error de coma flotante al vender el 100%
        tolerance = 1e-9 if tipo_clean == "crypto" else 0
        if payload.amount_sold > record.amount + tolerance:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La cantidad a vender ({payload.amount_sold}) supera la posición disponible ({record.amount}).",
            )
        if payload.sold_on and record.buy_date and payload.sold_on.isoformat() < record.buy_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La fecha de venta no puede ser anterior a la de compra ({record.buy_date}).",
            )

        warning = ""
        if tipo_clean == "crypto":
            sold_on = payload.sold_on or date.today()
            sell_fx, estimated = _fx_rate_for(session, sold_on)
            warning = _fx_warning(estimated, sold_on)
            amount_sold = min(payload.amount_sold, record.amount)
            buy_price_eur = crypto_buy_price_eur(record, sell_fx)
            sell_price_eur = payload.sell_price * sell_fx
            asset_name, detail = record.symbol, record.coin_id
        else:
            amount_sold = _whole_units(payload.amount_sold)
            buy_price_eur = record.buy_price
            sell_price_eur = payload.sell_price
            asset_name, detail = resolve_exact_market_hash_name(record), record.wear

        # La comisión de compra se reparte en proporción a las unidades vendidas
        buy_fee = (record.fee_eur or 0.0) * amount_sold / record.amount
        cost_eur = buy_price_eur * amount_sold + buy_fee
        pnl_eur = sell_price_eur * amount_sold - payload.fee_eur - cost_eur
        pnl_percentage = pnl_eur / cost_eur * 100.0 if cost_eur > 0 else 0.0

        if payload.sold_on and payload.sold_on < date.today():
            # Mediodía UTC: la fecha se muestra igual en cualquier zona horaria europea
            sold_at = datetime.combine(payload.sold_on, time(12))
        else:
            sold_at = datetime.now(timezone.utc).replace(tzinfo=None)

        trade = RealizedTrade(
            asset_type=tipo_clean,
            asset_name=asset_name,
            detail=detail,
            amount_sold=amount_sold,
            buy_price_eur=buy_price_eur,
            sell_price_eur=sell_price_eur,
            pnl_eur=round(pnl_eur, 2),
            pnl_percentage=round(pnl_percentage, 2),
            buy_date=record.buy_date,
            fees_eur=round(buy_fee + payload.fee_eur, 4),
            sold_at=sold_at,
        )
        session.add(trade)

        remaining_amount = record.amount - amount_sold
        if remaining_amount <= 1e-8:
            session.delete(record)
            remaining_amount = 0
        else:
            record.amount = remaining_amount
            record.fee_eur = (record.fee_eur or 0.0) - buy_fee

        session.commit()
        label = "criptomoneda" if tipo_clean == "crypto" else "skin"
        return {
            "message": f"Venta de {label} registrada con éxito.{warning}",
            "warning": warning.strip() or None,
            "trade_id": trade.id,
            "pnl_eur": trade.pnl_eur,
            "pnl_percentage": trade.pnl_percentage,
            "remaining_amount": round(remaining_amount, 8),
        }
    finally:
        session.close()


@router.delete("/realized-trades/{trade_id}")
def delete_realized_trade(trade_id: int):
    session = SessionLocal()
    try:
        trade = session.query(RealizedTrade).filter(RealizedTrade.id == trade_id).first()
        if not trade:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Operación con ID {trade_id} no encontrada.",
            )
        session.delete(trade)
        session.commit()
        return {"status": "deleted", "id": trade_id}
    finally:
        session.close()
