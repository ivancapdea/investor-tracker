from fastapi import APIRouter

from database import PortfolioSnapshot, portfolio_session
from routers.cartera import CurrentPortfolio
from api_manager import get_usd_to_eur_rate
from dominio.decimales import shown
from services.portfolio_service import (
    build_summary,
    ensure_fresh_prices,
    is_refreshing,
    record_daily_snapshot,
)

router = APIRouter(prefix="/api", tags=["Portfolio"])


@router.get("/resumen")
def get_resumen(portfolio: CurrentPortfolio, force: bool = False):
    with portfolio_session(portfolio) as session:
        ensure_fresh_prices(session, force=force)
        summary = build_summary(session, get_usd_to_eur_rate(session))
        # Durante un refresco hay precios a medias: el snapshot se guarda al terminar
        if not is_refreshing():
            record_daily_snapshot(session)
        return summary


@router.get("/snapshots")
def get_snapshots(portfolio: CurrentPortfolio, limit: int = 365):
    session = portfolio_session(portfolio)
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
                "total_value_eur": shown(row.total_value_eur),
                "min_value_eur": shown(row.min_value_eur) if row.min_value_eur is not None else shown(row.total_value_eur),
                "max_value_eur": shown(row.max_value_eur) if row.max_value_eur is not None else shown(row.total_value_eur),
                "total_invested_eur": shown(row.total_invested_eur),
                "crypto_value_eur": shown(row.crypto_value_eur),
                "skins_value_eur": shown(row.skins_value_eur),
                "realized_pnl_eur": shown(row.realized_pnl_eur),
            }
            for row in rows
        ]
    finally:
        session.close()
