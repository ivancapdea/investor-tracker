from fastapi import APIRouter

from database import SessionLocal
from services import news

router = APIRouter(prefix="/api", tags=["News"])


@router.get("/noticias")
def get_news(force: bool = False):
    """
    Noticias guardadas, con las destacadas según la cartera. Si toca actualizarlas, se descargan en
    segundo plano y la respuesta lo indica en `refreshing`.
    """
    news.start_refresh(force)
    with SessionLocal() as session:
        return news.build_news(session)
