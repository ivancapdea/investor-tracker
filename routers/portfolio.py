from fastapi import APIRouter

from database import SessionLocal, PortfolioSnapshot
from api_manager import get_usd_to_eur_rate
from services.portfolio_service import (
    build_summary,
    ensure_fresh_prices,
    is_refreshing,
    record_daily_snapshot,
)

router = APIRouter(prefix="/api", tags=["Portfolio"])


@router.get("/resumen")
def get_resumen(force: bool = False):
    with SessionLocal() as session:
        ensure_fresh_prices(session, force=force)
        summary = build_summary(session, get_usd_to_eur_rate(session))
        # Durante un refresco hay precios a medias: el snapshot se guarda al terminar
        if not is_refreshing():
            record_daily_snapshot(session)
        return summary


@router.get("/snapshots")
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
                "min_value_eur": round(row.min_value_eur, 2) if row.min_value_eur is not None else round(row.total_value_eur, 2),
                "max_value_eur": round(row.max_value_eur, 2) if row.max_value_eur is not None else round(row.total_value_eur, 2),
                "total_invested_eur": round(row.total_invested_eur, 2),
                "crypto_value_eur": round(row.crypto_value_eur, 2),
                "skins_value_eur": round(row.skins_value_eur, 2),
                "realized_pnl_eur": round(row.realized_pnl_eur, 2),
            }
            for row in rows
        ]
    finally:
        session.close()
