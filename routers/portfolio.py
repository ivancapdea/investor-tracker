from fastapi import APIRouter

import respuestas
from database import portfolio_session
from routers.cartera import CurrentPortfolio
from services.exchange import usd_to_eur
from services.portfolio_service import (
    build_snapshots,
    build_summary,
    ensure_fresh_prices,
    is_refreshing,
    record_daily_snapshot,
)

router = APIRouter(prefix="/api", tags=["Portfolio"])


@router.get("/resumen", response_model=respuestas.SummaryResponse)
def get_resumen(portfolio: CurrentPortfolio, force: bool = False):
    with portfolio_session(portfolio) as session:
        ensure_fresh_prices(session, force=force)
        summary = build_summary(session, usd_to_eur(session))
        # Durante un refresco hay precios a medias: el snapshot se guarda al terminar
        if not is_refreshing():
            record_daily_snapshot(session)
        return summary


@router.get("/snapshots", response_model=list[respuestas.PortfolioSnapshot])
def get_snapshots(portfolio: CurrentPortfolio, limit: int = 365):
    with portfolio_session(portfolio) as session:
        return build_snapshots(session, max(1, min(limit, 3650)))
