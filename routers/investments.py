from datetime import datetime
from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from database import SessionLocal, CryptoInvestment, SkinInvestment, RealizedTrade
from api_manager import get_usd_to_eur_rate
from schemas import NuevaInversion, EditarInversion, RegistrarVenta
from services.portfolio_service import (
    ensure_fresh_prices_or_schedule,
    _build_active_positions,
    record_daily_snapshot,
    refresh_crypto_prices,
    refresh_skin_prices,
    resolve_exact_market_hash_name,
)

router = APIRouter(prefix="/api", tags=["Investments"])


def _validate_asset_type(tipo: str) -> str:
    tipo_clean = tipo.strip().lower()
    if tipo_clean not in ("crypto", "skin"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de inversión inválido. Debe ser 'crypto' o 'skin'.",
        )
    return tipo_clean


@router.get("/inversiones")
def get_inversiones(background_tasks: BackgroundTasks, force: bool = False):
    ensure_fresh_prices_or_schedule(background_tasks, force=force)

    session = SessionLocal()
    try:
        fx_rate = get_usd_to_eur_rate(session, force=force)
        crypto_list, skin_list = _build_active_positions(session, fx_rate)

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
                "buy_price_eur": round(t.buy_price_eur, 4),
                "sell_price_eur": round(t.sell_price_eur, 4),
                "pnl_eur": round(t.pnl_eur, 2),
                "pnl_percentage": round(t.pnl_percentage, 2),
                "sold_at": t.sold_at.isoformat() if t.sold_at else None,
            }
            for t in realized_trades
        ]

        try:
            record_daily_snapshot(session)
        except Exception:
            pass

        return {
            "cryptos": crypto_list,
            "skins": skin_list,
            "realized_trades": trades_list,
            "usd_eur_rate": round(fx_rate, 6),
        }
    finally:
        session.close()


@router.post("/inversiones", status_code=status.HTTP_201_CREATED)
def post_inversion(item: NuevaInversion):
    session = SessionLocal()
    try:
        if item.tipo == "crypto":
            if not item.coin_id or not item.symbol:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Para activos 'crypto' son obligatorios 'coin_id' y 'symbol'.",
                )
            record = CryptoInvestment(
                coin_id=item.coin_id.strip().lower(),
                symbol=item.symbol.strip().upper(),
                amount=float(item.amount),
                buy_price=float(item.buy_price),
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            refresh_crypto_prices(force=True)
            return {
                "message": "Inversión de criptomoneda registrada con éxito.",
                "id": record.id,
                "tipo": "crypto",
            }

        if not item.market_hash_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Para activos 'skin' es obligatorio 'market_hash_name'.",
            )
        clean_wear = item.wear.strip() if item.wear else None
        record = SkinInvestment(
            market_hash_name=item.market_hash_name.strip(),
            wear=clean_wear,
            float_value=float(item.float_value) if item.float_value is not None else None,
            amount=int(item.amount),
            buy_price=float(item.buy_price),
        )
        session.add(record)
        session.commit()
        session.refresh(record)
        refresh_skin_prices(force=True)
        return {
            "message": "Inversión de CS Skin registrada con éxito.",
            "id": record.id,
            "tipo": "skin",
        }
    finally:
        session.close()


@router.put("/inversiones/{tipo}/{item_id}")
def update_inversion(tipo: str, item_id: int, payload: EditarInversion):
    tipo_clean = _validate_asset_type(tipo)
    session = SessionLocal()
    try:
        if tipo_clean == "crypto":
            record = session.query(CryptoInvestment).filter(CryptoInvestment.id == item_id).first()
            if not record:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Inversión crypto con ID {item_id} no encontrada.",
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
                "tipo": "crypto",
            }

        record = session.query(SkinInvestment).filter(SkinInvestment.id == item_id).first()
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Inversión skin con ID {item_id} no encontrada.",
            )

        try:
            skin_amount = int(payload.amount)
            if skin_amount < 1:
                raise ValueError()
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La cantidad para skins debe ser un número entero mayor o igual a 1.",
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
            "tipo": "skin",
        }
    finally:
        session.close()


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

    if payload.amount_sold <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La cantidad a vender debe ser mayor que 0.",
        )

    if payload.sell_price < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El precio de venta no puede ser negativo.",
        )

    session = SessionLocal()
    try:
        if tipo_clean == "crypto":
            record = session.query(CryptoInvestment).filter(CryptoInvestment.id == item_id).first()
            if not record:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Inversión crypto con ID {item_id} no encontrada.",
                )

            if payload.amount_sold > (record.amount + 1e-9):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"La cantidad a vender ({payload.amount_sold}) supera la posición disponible ({record.amount}).",
                )

            if record.last_price_eur and record.last_price_usd and record.last_price_usd > 0:
                fx_rate = record.last_price_eur / record.last_price_usd
            else:
                fx_rate = get_usd_to_eur_rate(session)

            buy_price_eur = record.buy_price * fx_rate
            sell_price_eur = payload.sell_price * fx_rate
            amount_sold = min(float(payload.amount_sold), record.amount)

            pnl_eur = (sell_price_eur - buy_price_eur) * amount_sold
            pnl_percentage = ((sell_price_eur - buy_price_eur) / buy_price_eur * 100.0) if buy_price_eur > 0 else 0.0

            trade = RealizedTrade(
                asset_type="crypto",
                asset_name=record.symbol,
                detail=record.coin_id,
                amount_sold=amount_sold,
                buy_price_eur=round(buy_price_eur, 4),
                sell_price_eur=round(sell_price_eur, 4),
                pnl_eur=round(pnl_eur, 2),
                pnl_percentage=round(pnl_percentage, 2),
                sold_at=datetime.utcnow(),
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
                "remaining_amount": round(remaining_amount, 8),
            }

        record = session.query(SkinInvestment).filter(SkinInvestment.id == item_id).first()
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Inversión skin con ID {item_id} no encontrada.",
            )

        try:
            amount_sold_int = int(payload.amount_sold)
            if amount_sold_int != payload.amount_sold or amount_sold_int < 1:
                raise ValueError()
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La cantidad a vender para skins debe ser un número entero mayor o igual a 1.",
            )

        if amount_sold_int > record.amount:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La cantidad a vender ({amount_sold_int}) supera las unidades disponibles ({record.amount}).",
            )

        buy_price_eur = record.buy_price
        sell_price_eur = payload.sell_price
        amount_sold = float(amount_sold_int)

        pnl_eur = (sell_price_eur - buy_price_eur) * amount_sold
        pnl_percentage = ((sell_price_eur - buy_price_eur) / buy_price_eur * 100.0) if buy_price_eur > 0 else 0.0

        trade = RealizedTrade(
            asset_type="skin",
            asset_name=resolve_exact_market_hash_name(record),
            detail=record.wear,
            amount_sold=amount_sold,
            buy_price_eur=round(buy_price_eur, 4),
            sell_price_eur=round(sell_price_eur, 4),
            pnl_eur=round(pnl_eur, 2),
            pnl_percentage=round(pnl_percentage, 2),
            sold_at=datetime.utcnow(),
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
            "remaining_amount": remaining_amount,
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
