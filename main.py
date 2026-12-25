import os
import asyncio
from contextlib import asynccontextmanager
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import uvicorn

from database import init_db, SessionLocal
from security import DEV_ORIGIN_REGEX, TOKEN_HEADER, require_access
from services.portfolio_service import (
    backfill_buy_fx_rates,
    ensure_fresh_prices,
    refresh_market_prices,
    seed_price_history,
)
from routers.investments import router as investments_router
from routers.portfolio import router as portfolio_router
from routers.stablecoins import router as stablecoins_router
from routers.exports import router as exports_router
from routers.imports import router as imports_router

SNAPSHOT_INTERVAL_SECONDS = 4 * 60 * 60  # Cada 4 horas


async def periodic_snapshot_loop():
    """
    Bucle asíncrono en segundo plano que actualiza cotizaciones y registra el snapshot diario
    automáticamente cada 4 horas mientras el servidor esté activo.
    """
    while True:
        try:
            await asyncio.sleep(SNAPSHOT_INTERVAL_SECONDS)
            await asyncio.to_thread(refresh_market_prices, True)
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[Scheduler] Error en actualización periódica automática: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    backfill_buy_fx_rates()
    seed_price_history()
    with SessionLocal() as session:
        ensure_fresh_prices(session)

    snapshot_task = asyncio.create_task(periodic_snapshot_loop())
    try:
        yield
    finally:
        snapshot_task.cancel()
        try:
            await snapshot_task
        except asyncio.CancelledError:
            pass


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


@app.get("/api/health", tags=["Sistema"])
def health():
    return {"status": "ok"}


# Registro de routers modulares
app.include_router(investments_router)
app.include_router(portfolio_router)
app.include_router(stablecoins_router)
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
