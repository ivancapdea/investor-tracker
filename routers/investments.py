from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, HTTPException, status

from api_manager import get_usd_to_eur_rate
from casos_de_uso.deshacer import forget_sale, sale_ref, undo_sale
from casos_de_uso.editar import delete_purchase, edit_purchase, set_buy_dates
from casos_de_uso.registrar import register_purchase
from casos_de_uso.vender import sell_purchase
from database import RealizedTrade, SessionLocal, last_daily_backup
from dominio.decimales import shown
from schemas import NuevaInversion, EditarInversion, FechasCompra, RegistrarVenta, DeshacerVenta
from services.portfolio_service import (
    build_active_positions,
    build_stablecoins,
    ensure_fresh_prices,
    is_refreshing,
    iso_utc,
    load_skin_references,
    record_daily_snapshot,
)

router = APIRouter(prefix="/api", tags=["Investments"])

# El frontend comprueba esta versión para avisar si el servidor en marcha es antiguo
API_VERSION = 12


def _validate_asset_type(tipo: str) -> str:
    tipo_clean = tipo.strip().lower()
    if tipo_clean not in ("crypto", "skin"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de inversión inválido. Debe ser 'crypto' o 'skin'.",
        )
    return tipo_clean


def _with_warning(message: str, warning: Optional[str]) -> dict:
    return {"message": f"{message} {warning}" if warning else message, "warning": warning}


def _units(amount: Decimal | int) -> str:
    """Unidades en español, con 8 decimales como mucho: 1234567.5 -> '1.234.567,5'."""
    return f"{amount:,.8f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,"))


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
                "buy_price_eur": shown(t.buy_price_eur, 10),
                "sell_price_eur": shown(t.sell_price_eur, 10),
                "pnl_eur": shown(t.pnl_eur),
                "pnl_percentage": shown(t.pnl_percentage),
                "buy_date": t.buy_date,
                "fees_eur": t.fees_eur or 0,
                "sold_at": iso_utc(t.sold_at),
                "sale_ref": sale_ref(t),
                "can_undo": bool(t.undo_json),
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
            "usd_eur_rate": shown(fx_rate, 6),
            # Histórico de skins: último día anterior a hoy, con el que se comparan, y primer día guardado
            "previous_day": references.previous_day,
            "history_since": references.since,
            "last_backup_at": last_backup.isoformat() if last_backup else None,
        }
    finally:
        session.close()


@router.post("/inversiones", status_code=status.HTTP_201_CREATED)
def post_inversion(item: NuevaInversion):
    registered = register_purchase(item)
    label = "criptomoneda" if item.tipo == "crypto" else "CS Skin"
    return {
        **_with_warning(f"Inversión de {label} registrada con éxito.", registered.warning),
        "id": registered.id,
        "tipo": item.tipo,
    }


@router.put("/inversiones/fechas-compra")
def put_buy_dates(payload: FechasCompra):
    """Pone fecha a varias compras de cripto y recalcula su coste en EUR con el cambio de cada día."""
    saved = set_buy_dates({f.id: f.buy_date for f in payload.fechas})
    return {
        "message": "1 fecha guardada." if saved.count == 1 else f"{saved.count} fechas guardadas.",
        "warning": (
            f"No se pudo consultar el cambio USD/EUR de {saved.without_rate} de ellas: "
            "siguen en la lista para que lo intentes más tarde."
            if saved.without_rate
            else None
        ),
        "cost_change_eur": shown(saved.cost_change_eur),
    }


@router.put("/inversiones/{tipo}/{item_id}")
def update_inversion(tipo: str, item_id: int, payload: EditarInversion):
    kind = _validate_asset_type(tipo)
    warning = edit_purchase(kind, item_id, payload)
    return {
        **_with_warning(f"Inversión {kind} actualizada correctamente.", warning),
        "id": item_id,
        "tipo": kind,
    }


@router.delete("/inversiones/{tipo}/{item_id}")
def delete_inversion(tipo: str, item_id: int):
    kind = _validate_asset_type(tipo)
    delete_purchase(kind, item_id)
    return {"message": f"Inversión {kind} eliminada correctamente.", "id": item_id, "tipo": kind}


@router.post("/inversiones/{tipo}/{item_id}/vender")
def registrar_venta(tipo: str, item_id: int, payload: RegistrarVenta):
    kind = _validate_asset_type(tipo)
    sold = sell_purchase(kind, item_id, payload)
    label = "criptomoneda" if kind == "crypto" else "skin"
    return {
        **_with_warning(f"Venta de {label} registrada con éxito.", sold.warning),
        "trade_id": sold.trade_id,
        "pnl_eur": sold.pnl_eur,
        "pnl_percentage": sold.pnl_percentage,
        "remaining_amount": shown(sold.remaining_amount, 8),
    }


@router.post("/realized-trades/{trade_id}/deshacer")
def undo_realized_trade(trade_id: int, payload: DeshacerVenta):
    """Quita la venta y devuelve lo vendido a su compra o, si ya no está o se ha editado, a una nueva."""
    undone = undo_sale(trade_id, payload.sale_ref)
    units, name = f"{_units(undone.amount)} u.", undone.name
    messages = {
        "merged": f"{units} de {name}, de vuelta en su compra.",
        "recreated": f"compra de {name} creada de nuevo, con {units}",
        "separate": f"la compra de {name} se había editado; {units} añadidas como compra aparte.",
    }
    return {
        "message": f"Venta deshecha: {messages[undone.result]}",
        "result": undone.result,
        "id": undone.purchase_id,
        "tipo": undone.kind,
    }


@router.delete("/realized-trades/{trade_id}")
def delete_realized_trade(trade_id: int, sale_ref: Optional[str] = None):
    forget_sale(trade_id, sale_ref)
    return {"status": "deleted", "id": trade_id}
