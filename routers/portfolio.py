from fastapi import APIRouter, BackgroundTasks

from database import SessionLocal, PortfolioSnapshot
from api_manager import get_usd_to_eur_rate
from services.portfolio_service import (
    ensure_fresh_prices_or_schedule,
    compute_portfolio_metrics,
    record_daily_snapshot,
)

router = APIRouter(prefix="/api", tags=["Portfolio"])


@router.get("/resumen")
def get_resumen(background_tasks: BackgroundTasks, force: bool = False):
    ensure_fresh_prices_or_schedule(background_tasks, force=force)

    session = SessionLocal()
    try:
        fx_rate = get_usd_to_eur_rate(session, force=force)
        metrics = compute_portfolio_metrics(session, fx_rate)

        crypto_invested = metrics["crypto_invested"]
        crypto_value = metrics["crypto_value"]
        skins_invested = metrics["skins_invested"]
        skins_value = metrics["skins_value"]
        total_portfolio_invested = metrics["total_invested"]
        total_portfolio_value = metrics["total_value"]
        total_realized_pnl = metrics["realized_pnl"]

        crypto_profit = crypto_value - crypto_invested
        crypto_profit_pct = (crypto_profit / crypto_invested * 100.0) if crypto_invested > 0 else 0.0

        skins_profit = skins_value - skins_invested
        skins_profit_pct = (skins_profit / skins_invested * 100.0) if skins_invested > 0 else 0.0

        total_profit = total_portfolio_value - total_portfolio_invested
        total_profit_pct = (total_profit / total_portfolio_invested * 100.0) if total_portfolio_invested > 0 else 0.0

        pct_crypto_balance = (crypto_value / total_portfolio_value * 100.0) if total_portfolio_value > 0 else 0.0
        pct_skins_balance = (skins_value / total_portfolio_value * 100.0) if total_portfolio_value > 0 else 0.0

        try:
            record_daily_snapshot(session)
        except Exception:
            pass

        return {
            "total_value_eur": round(total_portfolio_value, 2),
            "total_invested_eur": round(total_portfolio_invested, 2),
            "total_pnl_eur": round(total_profit, 2),
            "total_pnl_percentage": round(total_profit_pct, 2),
            "total_realized_pnl_eur": round(total_realized_pnl, 2),
            "usd_eur_rate": round(fx_rate, 6),
            "breakdown": {
                "crypto": {
                    "total_value_eur": round(crypto_value, 2),
                    "total_invested_eur": round(crypto_invested, 2),
                    "pnl_eur": round(crypto_profit, 2),
                    "pnl_percentage": round(crypto_profit_pct, 2),
                    "allocation_percentage": round(pct_crypto_balance, 2),
                },
                "skins": {
                    "total_value_eur": round(skins_value, 2),
                    "total_invested_eur": round(skins_invested, 2),
                    "pnl_eur": round(skins_profit, 2),
                    "pnl_percentage": round(skins_profit_pct, 2),
                    "allocation_percentage": round(pct_skins_balance, 2),
                },
            },
        }
    finally:
        session.close()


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
