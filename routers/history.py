from typing import Literal

from fastapi import APIRouter, HTTPException, status

import respuestas
from database import PriceHistory, portfolio_session
from dominio.comisiones import after_fee
from dominio.decimales import exact
from routers.cartera import CurrentPortfolio
from services import portfolio_service, price_series
from services.ledger import load_holdings

router = APIRouter(prefix="/api", tags=["History"])


@router.get("/historico", response_model=respuestas.PriceHistoryResponse)
def get_history(portfolio: CurrentPortfolio, asset_type: Literal["crypto", "skin"], asset_key: str):
    """
    Precio diario en EUR de un activo de la cartera. La primera consulta de cada activo tarda unos
    segundos, mientras se descarga.
    """
    with portfolio_session(portfolio) as session:
        positions = [
            h for h in load_holdings(session)
            if h.lot.asset_type == asset_type and portfolio_service.history_key(*h) == asset_key
        ]
        if not positions:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese activo no está en tu cartera.")
        rows = session.query(PriceHistory).filter_by(asset_type=asset_type, asset_key=asset_key).all()
        own_prices = {row.day: float(row.price_eur) for row in rows}
        own_markets = {row.day: row.source for row in rows}

    # Sin sesión abierta: la descarga puede tardar
    if asset_type == "crypto":
        prices, sources = price_series.load_prices(
            asset_type, asset_key,
            symbol=positions[0].lot.symbol.strip().upper(),
            start=price_series.first_day([h.lot.buy_date for h in positions if h.lot.buy_date]),
            current_price_eur=float(max(h.quote.price_eur or 0 for h in positions)),
        )
    else:
        prices, sources = price_series.load_prices(asset_type, asset_key)
        prices = price_series.without_unusual_sales(prices)
    markets = {}
    if not prices:
        prices, sources = own_prices, ["app"] if own_prices else []
        markets = own_markets  # la app guarda cada día el precio del mercado con el que valoró la skin

    def net(day: str, price: float):
        market = "crypto" if asset_type == "crypto" else markets.get(day, "csfloat")
        return after_fee(exact(price), market)

    return {
        "points": [(day, price, net(day, price)) for day, price in sorted(prices.items())],
        "sources": sources,
    }
