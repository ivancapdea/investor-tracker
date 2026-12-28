from fastapi import APIRouter

import respuestas
from database import portfolio_session
from routers.cartera import CurrentPortfolio
from services import news

router = APIRouter(prefix="/api", tags=["News"])


@router.get("/noticias", response_model=respuestas.NewsResponse)
def get_news(portfolio: CurrentPortfolio, force: bool = False):
    """
    Noticias guardadas, con las destacadas según la cartera. Si toca actualizarlas, se descargan en
    segundo plano y la respuesta lo indica en `refreshing`.
    """
    news.start_refresh(force)
    with portfolio_session(portfolio) as session:
        return news.build_news(session)
