from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, HTTPException, status

import respuestas
from casos_de_uso.deshacer import forget_sale, undo_sale
from casos_de_uso.editar import edit_purchase, set_buy_dates
from casos_de_uso.papelera import Entry, delete_purchase, purge_date, restore, trashed
from casos_de_uso.papelera import purge_from_trash as purge_entry
from casos_de_uso.registrar import register_purchase
from casos_de_uso.vender import sell_purchase
from configuracion import read_settings
from database import consistent_read, last_daily_backup, outside_backup, portfolio_session
from dominio.decimales import shown
from dominio.libro import CashFlow
from routers.cartera import CurrentPortfolio
from schemas import NuevaInversion, EditarInversion, FechasCompra, RegistrarVenta
from services.contributions import build_real_return, flow_name
from services.exchange import load_rate
from services.ledger import load_flows, load_lots, load_transfers
from services.places import build_places
from services.portfolio_service import (
    asset_name,
    build_active_positions,
    build_closed_sales,
    build_stablecoins,
    ensure_fresh_prices,
    is_refreshing,
    iso_utc,
    load_skin_references,
    record_daily_snapshot,
)
from services.portfolio_view import MIN_SKIN_CHANGE_EUR, build_assets, build_movers, build_overview

router = APIRouter(prefix="/api", tags=["Investments"])

# El frontend comprueba esta versión para avisar si el servidor en marcha es antiguo
API_VERSION = 19

# Las correcciones que cambian el beneficio de ventas ya registradas se rechazan hasta que se confirman
CONFIRM = {status.HTTP_409_CONFLICT: {"model": respuestas.SalesChange}}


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


def _entry_name(entry: Entry) -> str:
    return flow_name(entry) if isinstance(entry, CashFlow) else asset_name(entry)


def _trashed(entry: Entry, fx_rate: Decimal) -> dict:
    data = entry.data
    return {
        "id": entry.id,
        "asset_type": data.asset_type,
        "asset_name": _entry_name(entry),
        "amount": int(data.quantity) if data.asset_type == "skin" else data.quantity,
        "buy_price_eur": entry.unit_eur(fx_rate) if isinstance(entry, CashFlow) else entry.cost_eur(fx_rate),
        "buy_date": data.operation_on,
        "deleted_at": iso_utc(entry.trashed.recorded_at),
        "purge_at": iso_utc(purge_date(entry)),
    }


@router.get("/inversiones", response_model=respuestas.PortfolioResponse)
def get_inversiones(portfolio: CurrentPortfolio, force: bool = False, passive: bool = False):
    """
    Cartera completa. Con passive=true no se piden cotizaciones: la página abierta puede consultarla
    a menudo sin aumentar las peticiones a los mercados.
    """
    session = portfolio_session(portfolio)
    try:
        if not passive:
            ensure_fresh_prices(session, force=force)
        refreshing = is_refreshing()
        with consistent_read(session):
            rate = load_rate(session)
            fx_rate = rate.value
            references = load_skin_references(session)
            lots, flows = load_lots(session), load_flows(session)
            crypto_list, skin_list = build_active_positions(session, fx_rate, references, lots)
            stablecoins = build_stablecoins(session, fx_rate)
            trades = build_closed_sales(session, fx_rate, lots)
            assets = build_assets(crypto_list, skin_list)
            places = build_places(session, lots, load_transfers(session), assets, stablecoins)
        summary = build_overview(crypto_list, skin_list, stablecoins, trades)

        # Durante un refresco hay precios a medias: el snapshot se guarda al terminar
        if not refreshing:
            record_daily_snapshot(session)

        last_backup, (outside_at, outside_failed) = last_daily_backup(), outside_backup()
        return {
            "api_version": API_VERSION,
            "refreshing": refreshing,
            "cryptos": crypto_list,
            "skins": skin_list,
            "stablecoins": stablecoins,
            "assets": assets,
            **places,
            "summary": summary,
            "real_return": build_real_return(lots, flows, summary, trades, stablecoins, fx_rate, date.today()),
            "price_movers": build_movers(crypto_list, skin_list),
            "min_skin_change_eur": MIN_SKIN_CHANGE_EUR,
            "realized_trades": [{**t, "sold_at": iso_utc(t["sold_at"])} for t in trades],
            "trash": [_trashed(entry, fx_rate) for entry in trashed([*lots, *flows])],
            "usd_eur_rate": fx_rate,
            "usd_eur_rate_estimated": rate.is_emergency,
            # Histórico de skins: último día anterior a hoy, con el que se comparan, y primer día guardado
            "previous_day": references.previous_day,
            "history_since": references.since,
            "last_backup_at": last_backup.isoformat() if last_backup else None,
            "outside_backup": {
                "enabled": read_settings().backup_copy_dir is not None,
                "last_at": outside_at.isoformat() if outside_at else None,
                "failed": outside_failed,
            },
        }
    finally:
        session.close()


@router.post("/inversiones", status_code=status.HTTP_201_CREATED, response_model=respuestas.PurchaseSaved)
def post_inversion(portfolio: CurrentPortfolio, item: NuevaInversion):
    registered = register_purchase(portfolio, item)
    label = "criptomoneda" if item.tipo == "crypto" else "CS Skin"
    return {
        **_with_warning(f"Inversión de {label} registrada con éxito.", registered.warning),
        "id": registered.id,
        "tipo": item.tipo,
    }


@router.put("/inversiones/fechas-compra", response_model=respuestas.BuyDatesSaved, responses=CONFIRM)
def put_buy_dates(portfolio: CurrentPortfolio, payload: FechasCompra):
    """Pone fecha a varias compras de cripto y recalcula su coste en EUR con el cambio de cada día."""
    saved = set_buy_dates(portfolio, payload)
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


@router.put("/inversiones/{tipo}/{item_id}", response_model=respuestas.PurchaseSaved, responses=CONFIRM)
def update_inversion(portfolio: CurrentPortfolio, tipo: str, item_id: str, payload: EditarInversion):
    kind = _validate_asset_type(tipo)
    warning = edit_purchase(portfolio, kind, item_id, payload)
    return {
        **_with_warning(f"Inversión {kind} actualizada correctamente.", warning),
        "id": item_id,
        "tipo": kind,
    }


@router.delete("/inversiones/{tipo}/{item_id}", response_model=respuestas.PurchaseChanged)
def delete_inversion(portfolio: CurrentPortfolio, tipo: str, item_id: str, version: str):
    """La manda a la papelera."""
    kind = _validate_asset_type(tipo)
    delete_purchase(portfolio, kind, item_id, version)
    return {"message": "Compra enviada a la papelera.", "id": item_id, "tipo": kind}


@router.post("/inversiones/{tipo}/{item_id}/vender", response_model=respuestas.SaleSaved)
def registrar_venta(portfolio: CurrentPortfolio, tipo: str, item_id: str, payload: RegistrarVenta):
    kind = _validate_asset_type(tipo)
    sold = sell_purchase(portfolio, kind, item_id, payload)
    label = "criptomoneda" if kind == "crypto" else "skin"
    return {
        **_with_warning(f"Venta de {label} registrada con éxito.", sold.warning),
        "trade_id": sold.trade_id,
        "pnl_eur": sold.pnl_eur,
        "pnl_percentage": sold.pnl_percentage,
        "remaining_amount": sold.remaining_amount,
    }


@router.post("/realized-trades/{trade_id}/deshacer", response_model=respuestas.PurchaseChanged)
def undo_realized_trade(portfolio: CurrentPortfolio, trade_id: str):
    """Quita la venta y devuelve lo vendido a su compra."""
    undone = undo_sale(portfolio, trade_id)
    return {
        "message": f"Venta deshecha: {_units(undone.amount)} u. de {undone.name}, de vuelta en su compra.",
        "id": undone.purchase_id,
        "tipo": undone.kind,
    }


@router.delete("/realized-trades/{trade_id}", response_model=respuestas.SaleDeleted)
def delete_realized_trade(portfolio: CurrentPortfolio, trade_id: str):
    forget_sale(portfolio, trade_id)
    return {"status": "deleted", "id": trade_id}


@router.post("/papelera/{item_id}/restaurar", response_model=respuestas.TrashChanged)
def restore_from_trash(portfolio: CurrentPortfolio, item_id: str):
    return _trash_changed(restore(portfolio, item_id), "restaurada")


@router.delete("/papelera/{item_id}", response_model=respuestas.TrashChanged)
def purge_from_trash(portfolio: CurrentPortfolio, item_id: str):
    """La elimina definitivamente, con todas sus correcciones."""
    return _trash_changed(purge_entry(portfolio, item_id), "eliminada definitivamente")


def _trash_changed(entry: Entry, done: str) -> dict:
    name = _entry_name(entry) if isinstance(entry, CashFlow) else f"Compra de {_entry_name(entry)}"
    return {"message": f"{name} {done}.", "id": entry.id, "tipo": entry.data.asset_type}
