"""
Base común de los tests del backend: una base de datos temporal y las APIs externas sustituidas.
Se importa antes que cualquier módulo de la aplicación, que lee INVESTOR_DB_PATH al cargarse.
"""
import logging
import os
import re
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from unittest import mock

_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
FOLDER = Path(_tmp.name)
os.environ["INVESTOR_DB_PATH"] = str(FOLDER / "test.db")

from anyio.from_thread import start_blocking_portal  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import api_manager  # noqa: E402
import database  # noqa: E402
import main  # noqa: E402
from database import AlertEvent, AppSetting, CryptoInvestment, PortfolioSnapshot, PriceAlert, PriceHistory, RealizedTrade, SessionLocal, SkinInvestment, StablecoinBalance  # noqa: E402
from registro import log  # noqa: E402
from services import news, portfolio_service as ps  # noqa: E402

assert FOLDER in database.DB_PATH.parents

log.addHandler(logging.NullHandler())  # los avisos esperados no ensucian la salida de los tests

MODELS = (CryptoInvestment, SkinInvestment, RealizedTrade, PortfolioSnapshot, PriceHistory, StablecoinBalance, PriceAlert,
          AlertEvent, AppSetting)


class FakeNetwork:
    """Respuestas de las APIs externas. Por defecto, sin conexión."""

    def __init__(self):
        self.coins, self.search, self.csfloat, self.urls = None, [], None, []
        self.steam = None  # precio en EUR o, si es un entero, el código HTTP de error
        self.markets = None
        self.series = {}  # {fuente: función(url, params) -> JSON o None}, para el histórico

    def get(self, client, url, source, context="", headers=None, params=None, timeout=10):
        self.urls.append((source, url))
        if source in self.series:
            data = self.series[source](url, params or {})
            return (200, data, {}) if data is not None else (400, None, {})
        if source == "CoinGecko" and isinstance(self.coins, int):
            return self.coins, None, {}
        if source == "CoinGecko" and self.coins is not None:
            wanted = params["ids"].split(",")
            return 200, {k: v for k, v in self.coins.items() if k in wanted}, {}
        if source == "CoinGecko Markets" and self.markets is not None:
            return (self.markets, None, {}) if isinstance(self.markets, int) else (200, self.markets, {})
        if source == "CoinGecko Search":
            return 200, {"coins": self.search}, {}
        if source == "CSFloat" and self.csfloat is not None:
            return 200, {"data": [{"price": self.csfloat}]}, {}
        if source == "Steam Market" and self.steam is not None:
            if isinstance(self.steam, int):
                return self.steam, None, {}
            return 200, {"success": True, "lowest_price": f"{self.steam:.2f}€".replace(".", ",")}, {}
        return 0, None, None


class PageClient(TestClient):
    """Si un test no indica la versión de lo que cambia, envía la actual, como una página recién cargada."""

    fill_version = True
    TARGET = re.compile(r"/api/(?:inversiones/(crypto|skin)|(estables))/(\d+)(?:/vender)?")
    MODELS = {"crypto": CryptoInvestment, "skin": SkinInvestment, "estables": StablecoinBalance}

    def request(self, method, url, **kwargs):
        body = kwargs.get("json")
        target = self.TARGET.fullmatch(str(url))
        if self.fill_version and target:
            version = self._version(self.MODELS[target[1] or target[2]], int(target[3]))
            if method == "DELETE":
                url = f"{url}?version={version}"
            else:
                kwargs["json"] = {"version": version, **body}
        elif self.fill_version and url == "/api/inversiones/fechas-compra":
            dates = [{"version": self._version(CryptoInvestment, d["id"]), **d} for d in body["fechas"]]
            kwargs["json"] = {"fechas": dates}
        return super().request(method, url, **kwargs)

    @staticmethod
    def _version(model, item_id):
        with SessionLocal() as s:
            row = s.get(model, item_id)
            return row.version if row else "ninguna"


class AppTestCase(unittest.TestCase):
    fx_history = {"2024-01-02": 0.80}

    def fx_rates(self, days):
        return {day: self.fx_history[day] for day in days if day in self.fx_history}

    def setUp(self):
        database.init_db()
        with SessionLocal.begin() as s:
            for model in MODELS:
                s.query(model).delete()
            s.add(AppSetting(key="usd_eur_rate", value="0.9", updated_at=datetime.utcnow()))
        self.net = FakeNetwork()
        ps.api_client = api_manager.APIManager()
        for kind in ("crypto", "skins"):
            ps._last_full_start[kind] = 0.0
        self.toasts = []
        patches = [
            mock.patch("services.alerts.notify_windows", lambda *text: self.toasts.append(text)),
            mock.patch.object(api_manager.APIManager, "_safe_json_get", lambda c, *a, **k: self.net.get(c, *a, **k)),
            mock.patch.object(api_manager, "fetch_fresh_usd_to_eur_rate", lambda: None),
            mock.patch("casos_de_uso.comun.get_usd_to_eur_rates_on", self.fx_rates),
            mock.patch("services.news_feeds.http_get", side_effect=ConnectionError("sin conexión")),
            mock.patch.object(api_manager.time, "sleep", lambda s: None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.wait_idle)
        self.client = PageClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))
        # Un solo bucle de asyncio por test: abrir uno en cada petición puede colgarse en Windows
        self.client.portal = self.enterContext(start_blocking_portal())

    @contextmanager
    def without_version(self):
        self.client.fill_version = False
        yield
        self.client.fill_version = True

    def wait_idle(self):
        deadline = time.monotonic() + 10
        while ps.is_refreshing() or news.is_refreshing():
            if time.monotonic() > deadline:
                self.fail("El refresco no terminó")
            threading.Event().wait(0.005)
        with ps.snapshot_lock:
            pass

    def add(self, model, **values):
        with SessionLocal.begin() as s:
            row = model(**values)
            s.add(row)
            s.flush()
            return row.id

    def crypto(self, **values):
        base = dict(coin_id="btc", symbol="BTC", amount=1, buy_price=100, buy_fx_rate=0.9)
        return self.add(CryptoInvestment, **{**base, **values})

    def skin(self, **values):
        return self.add(SkinInvestment, **{**dict(market_hash_name="Caja", amount=1, buy_price=10), **values})

    def get(self, model, item_id):
        with SessionLocal() as s:
            return s.get(model, item_id)

    def post(self, **body):
        r = self.client.post("/api/inversiones", json=body)
        self.wait_idle()
        return r

    def portfolio(self):
        r = self.client.get("/api/inversiones")
        self.assertEqual(r.status_code, 200)
        self.wait_idle()
        return r.json()
