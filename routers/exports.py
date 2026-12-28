import io
import csv
import json
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Response
from sqlalchemy import text

from database import PortfolioSnapshot, PriceAlert, PriceHistory, StablecoinBalance, portfolio_session
from api_manager import get_usd_to_eur_rate
from dominio.activos import asset_key
from dominio.decimales import json_number, shown
from dominio.ventas import amount_received
from routers.cartera import CurrentPortfolio
from services.ledger import load_lots, load_movements, load_quotes
from services.portfolio_service import build_active_positions, build_closed_sales, build_stablecoins, history_key

router = APIRouter(prefix="/api/export", tags=["Exports"])


def _text(value: str | None) -> str:
    """Texto para CSV: el apóstrofo evita que Excel ejecute como fórmula un nombre que lo parezca."""
    value = value or ""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _plain(value):
    return value.isoformat() if isinstance(value, datetime) else value


@router.get("/json")
def export_backup_json(portfolio: CurrentPortfolio):
    session = portfolio_session(portfolio)
    try:
        # Todas las tablas del mismo instante
        session.execute(text("BEGIN"))
        lots = load_lots(session)
        quotes = load_quotes(session, dict.fromkeys(asset_key(lot) for lot in lots))
        # Los precios son comunes a todas las carteras: solo los de esta
        assets = {(lot.asset_type, history_key(lot, quotes[asset_key(lot)])) for lot in lots}
        snapshots = session.query(PortfolioSnapshot).order_by(PortfolioSnapshot.date.asc()).all()

        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        payload = {
            "exported_at": datetime.utcnow().replace(tzinfo=timezone.utc).isoformat(),
            "format": 2,
            # En el orden en que se guardaron, también los de la papelera. Sin los campos vacíos
            "movements": [
                {name: _plain(value) for name, value in asdict(m).items() if value is not None} for m in load_movements(session)
            ],
            "quotes": [
                {
                    "asset_type": q.asset_type,
                    "asset_key": q.asset_key,
                    "updated_at": _plain(q.updated_at),
                    "coingecko_id": q.coingecko_id,
                    "price_usd": q.price_usd,
                    "price_eur": q.price_eur,
                    "price_changes": json.loads(q.price_changes_json or "{}"),
                    "csfloat_price": q.csfloat_price,
                    "steam_price": q.steam_price,
                    "skinport_price": q.skinport_price,
                    "external_prices": q.external_prices,
                    "price_dates": {market: day.isoformat() for market, day in q.price_dates.items()},
                }
                for q in quotes.values()
                if q.updated_at or q.coingecko_id
            ],
            "stablecoin_balances": [
                {"symbol": b.symbol, "amount": b.amount, "location": b.location}
                for b in session.query(StablecoinBalance).order_by(StablecoinBalance.id)
            ],
            "price_alerts": [
                {
                    "asset_type": a.asset_type,
                    "asset_key": a.asset_key,
                    "asset_name": a.asset_name,
                    "direction": a.direction,
                    "target_eur": a.target_eur,
                }
                for a in session.query(PriceAlert).order_by(PriceAlert.id)
            ],
            "portfolio_snapshots": [
                {
                    "date": snap.date,
                    "total_value_eur": snap.total_value_eur,
                    "min_value_eur": snap.min_value_eur,
                    "max_value_eur": snap.max_value_eur,
                    "total_invested_eur": snap.total_invested_eur,
                    "crypto_value_eur": snap.crypto_value_eur,
                    "skins_value_eur": snap.skins_value_eur,
                    "realized_pnl_eur": snap.realized_pnl_eur,
                    "created_at": snap.created_at.isoformat() if snap.created_at else None,
                }
                for snap in snapshots
            ],
            "price_history": [
                {
                    "asset_type": p.asset_type,
                    "asset_key": p.asset_key,
                    "day": p.day,
                    "price_eur": p.price_eur,
                    "price_usd": p.price_usd,
                    "steam_price_eur": p.steam_price_eur,
                    "source": p.source,
                }
                for p in session.query(PriceHistory).order_by(PriceHistory.day, PriceHistory.asset_key)
                if (p.asset_type, p.asset_key) in assets
            ],
        }

        filename = f"investment_tracker_backup_{today_str}.json"
        content = json.dumps(payload, indent=2, ensure_ascii=False, default=json_number).encode("utf-8")
        return Response(
            content=content,
            media_type="application/json; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )
    finally:
        session.close()


@router.get("/csv")
def export_csv(portfolio: CurrentPortfolio, scope: Literal["active", "trades"] = "active"):
    session = portfolio_session(portfolio)
    try:
        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        output = io.StringIO()
        writer = csv.writer(output)

        def write(row: list) -> None:
            """Los importes, como los muestra Python: 80.0"""
            writer.writerow([float(v) if isinstance(v, Decimal) else v for v in row])

        if scope == "active":
            fx_rate = get_usd_to_eur_rate(session)
            crypto_list, skin_list = build_active_positions(session, fx_rate)

            writer.writerow([
                "Tipo",
                "Activo",
                "Detalle",
                "Cantidad",
                "Precio_Compra_Original",
                "Moneda_Compra",
                "Fecha_Compra",
                "Comision_EUR",
                "Coste_Total_EUR",
                "Precio_Actual_EUR",
                "Valor_Actual_EUR",
                "PnL_EUR",
                "PnL_Porcentaje",
            ])

            for c in crypto_list:
                write([
                    "crypto",
                    _text(c["symbol"]),
                    _text(c["coin_id"]),
                    c["amount"],
                    c["buy_price"],
                    "USD",
                    c["buy_date"] or "",
                    c["fee_eur"],
                    shown(c["total_invested_eur"]),
                    shown(c["current_price_eur"], 10) or "",  # sin cotización, el valor es el coste
                    shown(c["total_value_eur"]),
                    shown(c["pnl_eur"]),
                    shown(c["pnl_percentage"]),
                ])

            for b in build_stablecoins(session, fx_rate):
                write([
                    "estable",
                    _text(b["symbol"]),
                    _text(b["location"]),
                    b["amount"],
                    "",
                    "",
                    "",
                    0.0,
                    shown(b["value_eur"]),
                    b["price_eur"],
                    shown(b["value_eur"]),
                    0.0,
                    0.0,
                ])

            for s in skin_list:
                detail_parts = []
                if s["wear"]:
                    detail_parts.append(s["wear"])
                if s["float_value"] is not None:
                    detail_parts.append(f"Float {s['float_value']:.4f}")
                detail_str = " | ".join(detail_parts) if detail_parts else ""

                write([
                    "skin",
                    _text(s["market_hash_name"]),
                    _text(detail_str),
                    s["amount"],
                    s["buy_price_eur"],
                    "EUR",
                    s["buy_date"] or "",
                    s["fee_eur"],
                    shown(s["total_invested_eur"]),
                    s["price_real_eur"] or "",
                    shown(s["total_value_eur"]),
                    shown(s["pnl_eur"]),
                    shown(s["pnl_percentage"]),
                ])

            filename = f"cartera_activa_{today_str}.csv"
        else:
            trades = build_closed_sales(session, get_usd_to_eur_rate(session))
            writer.writerow([
                "ID",
                "Fecha",
                "Tipo",
                "Activo",
                "Detalle",
                "Cantidad_Vendida",
                "Precio_Compra_EUR",
                "Precio_Venta_EUR",
                "Total_Percibido_EUR",
                "Comisiones_EUR",
                "Fecha_Compra",
                "PnL_EUR",
                "PnL_Porcentaje",
            ])

            for t in trades:
                write([
                    t["id"],
                    t["sold_at"].isoformat() if t["sold_at"] else "",
                    t["asset_type"],
                    _text(t["asset_name"]),
                    _text(t["detail"]),
                    t["amount_sold"],
                    shown(t["buy_price_eur"], 10),
                    shown(t["sell_price_eur"], 10),
                    shown(amount_received(t["sell_price_eur"], t["amount_sold"])),
                    shown(t["fees_eur"], 4),
                    t["buy_date"] or "",
                    shown(t["pnl_eur"]),
                    shown(t["pnl_percentage"]),
                ])

            filename = f"operaciones_cerradas_{today_str}.csv"

        csv_bytes = output.getvalue().encode("utf-8-sig")
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )
    finally:
        session.close()
