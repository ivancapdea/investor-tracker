from typing import Literal

from fastapi import APIRouter, HTTPException, status

from database import CryptoInvestment, PriceHistory, SessionLocal, SkinInvestment
from services import portfolio_service, price_series

router = APIRouter(prefix="/api", tags=["History"])


@router.get("/historico")
def get_history(asset_type: Literal["crypto", "skin"], asset_key: str):
    """
    Precio diario en EUR de un activo de la cartera: [[día, precio], ...]. La primera consulta de
    cada activo tarda unos segundos, mientras se descarga.
    """
    with SessionLocal() as session:
        if asset_type == "crypto":
            positions = [
                c for c in session.query(CryptoInvestment)
                if portfolio_service.resolve_coingecko_id(c) == asset_key
            ]
        else:
            positions = [
                s for s in session.query(SkinInvestment)
                if portfolio_service.resolve_exact_market_hash_name(s) == asset_key
            ]
        if not positions:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese activo no está en tu cartera.")
        own_prices = {
            row.day: float(row.price_eur)
            for row in session.query(PriceHistory).filter_by(asset_type=asset_type, asset_key=asset_key)
        }

    # Sin sesión abierta: la descarga puede tardar
    client = portfolio_service.api_client
    if asset_type == "crypto":
        prices, sources = price_series.load_prices(
            client, asset_type, asset_key,
            symbol=positions[0].symbol.strip().upper(),
            start=price_series.first_day([c.buy_date for c in positions if c.buy_date]),
            current_price_eur=float(max(c.last_price_eur or 0 for c in positions)),
        )
    else:
        prices, sources = price_series.load_prices(client, asset_type, asset_key)
        prices = price_series.without_unusual_sales(prices)
    if not prices:
        prices, sources = own_prices, ["app"] if own_prices else []
    return {"points": sorted(prices.items()), "sources": sources}
