import os
import asyncio
import threading
from contextlib import asynccontextmanager
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import uvicorn

from database import init_db, SessionLocal
from services.portfolio_service import (
    has_cached_crypto_prices,
    is_crypto_cache_fresh,
    has_cached_skin_prices,
    is_skins_cache_fresh,
    refresh_crypto_prices,
    refresh_skin_prices,
    refresh_market_prices,
    record_daily_snapshot,
)
from routers.investments import router as investments_router
from routers.portfolio import router as portfolio_router
from routers.exports import router as exports_router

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
            await asyncio.to_thread(record_daily_snapshot)
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[Scheduler] Error en actualización periódica automática: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    session = SessionLocal()
    try:
        if not has_cached_crypto_prices(session):
            refresh_crypto_prices(force=True)
        elif not is_crypto_cache_fresh(session):
            threading.Thread(target=refresh_crypto_prices, args=(True,), daemon=True).start()

        if not has_cached_skin_prices(session):
            refresh_skin_prices(force=True)
        elif not is_skins_cache_fresh(session):
            threading.Thread(target=refresh_skin_prices, args=(True,), daemon=True).start()
    finally:
        session.close()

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

# Configuración de CORS (compatible con localhost, LAN y Tailscale)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registro de routers modulares
app.include_router(investments_router)
app.include_router(portfolio_router)
app.include_router(exports_router)

# Servir el frontend compilado (Single Page Application) en producción desde FastAPI
FRONTEND_DIST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend", "dist")
if os.path.isdir(FRONTEND_DIST_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIST_DIR, html=True), name="frontend")


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
