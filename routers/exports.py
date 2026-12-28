import io
import csv
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Response
from sqlalchemy import text

from database import (
    SessionLocal,
    CryptoInvestment,
    SkinInvestment,
    StablecoinBalance,
    RealizedTrade,
    PortfolioSnapshot,
    PriceAlert,
    PriceHistory,
)
from api_manager import get_usd_to_eur_rate
from dominio.decimales import json_number, shown
from dominio.ventas import amount_received
from services.portfolio_service import build_active_positions, build_stablecoins

router = APIRouter(prefix="/api/export", tags=["Exports"])


def _text(value: str | None) -> str:
    """Texto para CSV: el apóstrofo evita que Excel ejecute como fórmula un nombre que lo parezca."""
    value = value or ""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


@router.get("/json")
def export_backup_json():
    session = SessionLocal()
    try:
        fx_rate = get_usd_to_eur_rate(session)
        # Todas las tablas del mismo instante. Después del cambio, que puede esperar a la red
        session.execute(text("BEGIN"))
        cryptos = session.query(CryptoInvestment).all()
        skins = session.query(SkinInvestment).all()
        trades = (
            session.query(RealizedTrade)
            .order_by(RealizedTrade.sold_at.desc(), RealizedTrade.id.desc())
            .all()
        )
        snapshots = session.query(PortfolioSnapshot).order_by(PortfolioSnapshot.date.asc()).all()

        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        payload = {
            "exported_at": datetime.utcnow().replace(tzinfo=timezone.utc).isoformat(),
            "usd_eur_rate": shown(fx_rate, 6),
            "crypto_investments": [
                {
                    "id": c.id,
                    "coin_id": c.coin_id,
                    "symbol": c.symbol,
                    "coingecko_id": c.coingecko_id,
                    "amount": c.amount,
                    "buy_price": c.buy_price,
                    "paid_price_eur": c.paid_price_eur,
                    "buy_fx_rate": c.buy_fx_rate,
                    "buy_fx_estimated": c.buy_fx_estimated,
                    "buy_date": c.buy_date,
                    "fee_eur": c.fee_eur,
                    "lot_uid": c.lot_uid,
                    "last_price_usd": c.last_price_usd,
                    "last_price_eur": c.last_price_eur,
                    "prices_updated_at": c.prices_updated_at.isoformat() if c.prices_updated_at else None,
                }
                for c in cryptos
            ],
            "skin_investments": [
                {
                    "id": s.id,
                    "market_hash_name": s.market_hash_name,
                    "wear": s.wear,
                    "float_value": s.float_value,
                    "amount": s.amount,
                    "buy_price": s.buy_price,
                    "buy_date": s.buy_date,
                    "fee_eur": s.fee_eur,
                    "lot_uid": s.lot_uid,
                    "last_csfloat_price": s.last_csfloat_price,
                    "last_steam_price": s.last_steam_price,
                    "last_skinport_price": s.last_skinport_price,
                    "external_prices": s.external_prices,
                    "price_dates": {market: day.isoformat() for market, day in s.price_dates.items()},
                    "prices_updated_at": s.prices_updated_at.isoformat() if s.prices_updated_at else None,
                }
                for s in skins
            ],
            "stablecoin_balances": [
                {"id": b.id, "symbol": b.symbol, "amount": b.amount, "location": b.location}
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
            "realized_trades": [
                {
                    "id": t.id,
                    "asset_type": t.asset_type,
                    "asset_name": t.asset_name,
                    "detail": t.detail,
                    "amount_sold": t.amount_sold,
                    "buy_price_eur": t.buy_price_eur,
                    "sell_price_eur": t.sell_price_eur,
                    "pnl_eur": t.pnl_eur,
                    "pnl_percentage": t.pnl_percentage,
                    "buy_date": t.buy_date,
                    "fees_eur": t.fees_eur,
                    "sold_at": t.sold_at.isoformat() if t.sold_at else None,
                    "undo": json.loads(t.undo_json) if t.undo_json else None,
                }
                for t in trades
            ],
            "portfolio_snapshots": [
                {
                    "id": snap.id,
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
def export_csv(scope: Literal["active", "trades"] = "active"):
    session = SessionLocal()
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
            trades = (
                session.query(RealizedTrade)
                .order_by(RealizedTrade.sold_at.desc(), RealizedTrade.id.desc())
                .all()
            )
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
                    t.id,
                    t.sold_at.isoformat() if t.sold_at else "",
                    t.asset_type,
                    _text(t.asset_name),
                    _text(t.detail),
                    t.amount_sold,
                    shown(t.buy_price_eur, 10),
                    shown(t.sell_price_eur, 10),
                    shown(amount_received(t.sell_price_eur, t.amount_sold)),
                    shown(t.fees_eur or 0, 4),
                    t.buy_date or "",
                    shown(t.pnl_eur),
                    shown(t.pnl_percentage),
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
