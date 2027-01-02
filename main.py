import os
import asyncio
import itertools
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

import respuestas
from casos_de_uso.papelera import empty_old_trash
from database import DB_PATH, copy_outside, daily_backup, init_db, portfolio_ids, portfolio_session
from dominio.decimales import shown
from dominio.errores import Conflict, Invalid, MissingData, NeedsConfirmation, NotFound, OperationError
from registro import log, start_logging, stop_logging
from security import DEV_ORIGIN_REGEX, TOKEN_HEADER, require_access
from services import news
from services.alerts import check_alerts
from services.portfolio_service import (
    after_refresh,
    backfill_buy_fx_rates,
    ensure_fresh_prices,
    seed_price_history,
    start_refresh,
)
from routers.alerts import router as alerts_router
from routers.contributions import router as contributions_router
from routers.investments import router as investments_router
from routers.portfolio import router as portfolio_router
from routers.stablecoins import router as stablecoins_router
from routers.transfers import router as transfers_router
from routers.history import router as history_router
from routers.news import router as news_router
from routers.exports import router as exports_router
from routers.imports import router as imports_router

# CoinGecko da todas las monedas en una consulta; las skins necesitan varias por artículo
CRYPTO_REFRESH_SECONDS = 15 * 60
CRYPTO_REFRESHES_PER_SKIN_REFRESH = 16  # las skins, cada 4 horas
CRYPTO_REFRESHES_PER_NEWS_REFRESH = 4  # las noticias, cada hora

# Un refresco registra el snapshot diario y comprueba las alertas
after_refresh.append(check_alerts)


async def periodic_refresh_loop():
    """Actualiza las cotizaciones y las noticias y hace la copia diaria mientras el servidor esté activo."""
    await asyncio.to_thread(copy_outside)
    for turn in itertools.count(1):
        await asyncio.sleep(CRYPTO_REFRESH_SECONDS)
        try:
            await asyncio.to_thread(daily_backup)
            await asyncio.to_thread(copy_outside)
            await asyncio.to_thread(empty_old_trash)
            start_refresh("crypto", force=True)
            if turn % CRYPTO_REFRESHES_PER_SKIN_REFRESH == 0:
                start_refresh("skins", force=True)
            if turn % CRYPTO_REFRESHES_PER_NEWS_REFRESH == 0:
                news.start_refresh()
        except Exception:
            log.exception("[Scheduler] Error en la actualización periódica")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Junto a la base: la demo y los tests no escriben en el registro de la aplicación
    start_logging(DB_PATH.with_name("servidor.log"))
    init_db()
    daily_backup()
    empty_old_trash()
    backfill_buy_fx_rates()
    seed_price_history()
    for portfolio_id in portfolio_ids():
        with portfolio_session(portfolio_id) as session:
            ensure_fresh_prices(session)

    refresh_task = asyncio.create_task(periodic_refresh_loop())
    try:
        yield
    finally:
        refresh_task.cancel()
        try:
            await refresh_task
        except asyncio.CancelledError:
            pass
        stop_logging()


app = FastAPI(
    title="API Gestor de Inversiones",
    description="Servidor REST para gestión de inversiones de Criptomonedas y CS Skins",
    version="1.0.0",
    lifespan=lifespan,
)

app.middleware("http")(require_access)

# En producción el frontend se sirve desde este mismo origen y no necesita CORS.
# Solo se permite el servidor de desarrollo de Vite. Se añade después para que envuelva al
# control de acceso y sus respuestas de error también lleguen al navegador.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=DEV_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", TOKEN_HEADER],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    """Como la respuesta de FastAPI, pero sin el valor recibido: NaN e infinito no se pueden devolver en JSON."""
    errors = [{k: v for k, v in e.items() if k != "input"} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


# Código HTTP con el que se responde a cada motivo de rechazo
REJECTION_STATUS = {Invalid: 400, NotFound: 404, Conflict: 409, NeedsConfirmation: 409, MissingData: 422}


@app.exception_handler(OperationError)
async def rejected_operation(request: Request, exc: OperationError):
    content = {"detail": str(exc)}
    if isinstance(exc, NeedsConfirmation):  # la página lo reconoce por code y pregunta con estos datos
        content |= {"code": exc.code, **{k: float(shown(v)) if isinstance(v, Decimal) else v for k, v in exc.details.items()}}
    return JSONResponse(status_code=REJECTION_STATUS[type(exc)], content=content)


@app.get("/api/health", tags=["Sistema"], response_model=respuestas.Health)
def health():
    return {"status": "ok"}


# Registro de routers modulares
app.include_router(investments_router)
app.include_router(portfolio_router)
app.include_router(stablecoins_router)
app.include_router(contributions_router)
app.include_router(transfers_router)
app.include_router(alerts_router)
app.include_router(history_router)
app.include_router(news_router)
app.include_router(exports_router)
app.include_router(imports_router)


class FrontendFiles(StaticFiles):
    """Archivos de la página, con las cabeceras de caché y seguridad que debe aplicar el navegador."""

    HEADERS = {
        # Preguntar si hay versión nueva antes de reutilizar la guardada
        "Cache-Control": "no-cache",
        # Solo código y conexiones de esta app; ninguna otra web puede incrustarla
        "Content-Security-Policy": (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(self.HEADERS)
        return response


# Servir el frontend compilado (Single Page Application) en producción desde FastAPI
FRONTEND_DIST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend", "dist")
if os.path.isdir(FRONTEND_DIST_DIR):
    app.mount("/", FrontendFiles(directory=FRONTEND_DIST_DIR, html=True), name="frontend")


if __name__ == "__main__":
    # Solo este equipo: los demás dispositivos entran con tailscale serve --bg 8000
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
