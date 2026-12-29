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
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest import mock

_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
FOLDER = Path(_tmp.name)
os.environ["INVESTOR_DB_PATH"] = str(FOLDER / "test.db")
os.environ["BACKUP_COPY_DIR"] = ""  # aunque .env tenga una: los tests no escriben en ella

from anyio.from_thread import start_blocking_portal  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import database  # noqa: E402
import main  # noqa: E402
import proveedores  # noqa: E402
from database import (  # noqa: E402
    DEFAULT_PORTFOLIO, AlertEvent, AppSetting, MovementRow, Portfolio, PortfolioSnapshot, PriceAlert, PriceHistory, Quote, SessionLocal,
    StablecoinBalance, portfolio_session, unlocked_ledger, write_session,
)
from configuracion import read_settings  # noqa: E402
from dominio.activos import asset_key  # noqa: E402
from dominio.decimales import exact  # noqa: E402
from dominio.libro import Movement, void  # noqa: E402
from proveedores.cliente import Http, Reply  # noqa: E402
from registro import log  # noqa: E402
from services import exchange, ledger, news, portfolio_service as ps  # noqa: E402

assert FOLDER in database.DB_PATH.parents

log.addHandler(logging.NullHandler())  # los avisos esperados no ensucian la salida de los tests

MODELS = (MovementRow, Quote, PortfolioSnapshot, PriceHistory, StablecoinBalance, PriceAlert, AlertEvent, AppSetting)
QUOTE_FIELDS = {c.name for c in Quote.__table__.columns}


def new_providers(**settings):
    """Los proveedores sin nada en memoria. settings cambia la configuración: disabled_sources, claves…"""
    proveedores.current = proveedores.Providers(replace(read_settings(), **settings))
    return proveedores.current


def private_session():
    """La cartera que usa la aplicación."""
    return portfolio_session(DEFAULT_PORTFOLIO)


def clear_tables(*models, portfolio_id=DEFAULT_PORTFOLIO):
    with write_session(portfolio_id) as s, unlocked_ledger(s):
        for model in models:
            s.query(model).delete()


class FakeNetwork:
    """Respuestas de las APIs externas. Por defecto, sin conexión."""

    def __init__(self):
        self.coins, self.search, self.csfloat, self.urls = None, [], None, []
        self.steam = None  # precio en EUR o, si es un entero, el código HTTP de error
        self.markets = None
        self.series = {}  # {fuente: función(url, params) -> JSON o None}, para el histórico

    def get(self, url, source, context="", headers=None, params=None, timeout=10):
        return Reply(*self._answer(url, source, params))

    def _answer(self, url, source, params):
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
        return (0,)


class PageClient(TestClient):
    """Si un test no indica la versión de lo que cambia, envía la actual, como una página recién cargada."""

    fill_version = True
    TARGET = re.compile(r"/api/(?:inversiones/(crypto|skin)|(estables))/(\w+)(?:/vender)?")

    def request(self, method, url, **kwargs):
        body = kwargs.get("json")
        target = self.TARGET.fullmatch(str(url))
        if self.fill_version and target:
            version = self._version(target[3], stable=bool(target[2]))
            if method == "DELETE":
                url = f"{url}?version={version}"
            else:
                kwargs["json"] = {"version": version, **body}
        elif self.fill_version and url == "/api/inversiones/fechas-compra":
            dates = [{"version": self._version(d["id"]), **d} for d in body["fechas"]]
            kwargs["json"] = {**body, "fechas": dates}
        return super().request(method, url, **kwargs)

    @staticmethod
    def _version(item_id, stable=False):
        with private_session() as s:
            row = s.get(StablecoinBalance, int(item_id)) if stable else ledger.load_lot(s, item_id)
            return row.version if row else "ninguna"


class AppTestCase(unittest.TestCase):
    fx_history = {"2024-01-02": 0.80}

    def fx_rates(self, days):
        return {day: self.fx_history[day] for day in days if day in self.fx_history}

    def setUp(self):
        database.init_db()
        clear_tables(*MODELS)
        with SessionLocal.begin() as s:
            s.query(Portfolio).filter(Portfolio.id != DEFAULT_PORTFOLIO).delete()
            s.query(Portfolio).update({"alert_settings_json": None})
            s.add(AppSetting(key="usd_eur_rate", value="0.9", updated_at=datetime.utcnow()))
        self.net = FakeNetwork()
        new_providers()
        exchange._retry_at = 0.0
        for kind in ("crypto", "skins"):
            ps._last_full_start[kind] = 0.0
        self.toasts = []
        patches = [
            mock.patch("services.alerts.notify_windows", lambda *text: self.toasts.append(text)),
            mock.patch.object(Http, "get", lambda http, *a, **k: self.net.get(*a, **k)),
            mock.patch.object(exchange, "rates_on", self.fx_rates),
            mock.patch("services.news_feeds.http_get", side_effect=ConnectionError("sin conexión")),
            mock.patch("proveedores.cliente.time.sleep", lambda s: None),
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
        # Al terminar, el refresco aún guarda el valor del día
        for thread in threading.enumerate():
            if thread.name.startswith("refresh-"):
                thread.join(10)

    def add(self, model, **values):
        with write_session(DEFAULT_PORTFOLIO) as s:
            row = model(**values)
            s.add(row)
            s.flush()
            return row.id

    def crypto(self, **values):
        base = dict(coin_id="btc", symbol="BTC", amount=1, buy_price=100, buy_fx_rate=0.9)
        return self._buy("crypto", {**base, **values})

    def skin(self, **values):
        return self._buy("skin", {**dict(market_hash_name="Caja", amount=1, buy_price=10), **values})

    def _buy(self, kind, values, portfolio_id=DEFAULT_PORTFOLIO):
        """Registra una compra sin pasar por la API. Los campos de Quote son la cotización de su artículo."""
        quote = {name: values.pop(name) for name in QUOTE_FIELDS & set(values)}
        paid, rate, estimated = (values.pop(name, None) for name in ("paid_price_eur", "buy_fx_rate", "buy_fx_estimated"))
        in_eur = kind == "skin" or paid is not None
        new = ledger.stamp()
        purchase = Movement(
            **new, kind="purchase", lot_id=new["id"], asset_type=kind, quantity=exact(values.pop("amount")), currency="EUR" if in_eur else "USD",
            unit_price=exact(paid if paid is not None else values.pop("buy_price")), fee_eur=exact(values.pop("fee_eur", 0)),
            operation_on=values.pop("buy_date", None), fx_rate=rate and exact(rate),
            fx_source=None if not rate else "estimated" if estimated else "historical",
            **{name: value for name, value in values.items() if name != "buy_price"},
        )
        with write_session(portfolio_id) as s:
            lot = ledger.record(s, purchase)
            if quote:
                s.merge(Quote(**asset_key(lot)._asdict(), **quote))
        return lot.id

    def set_quote(self, item_id, **values):
        """Cambia la cotización del artículo de una compra."""
        with write_session(DEFAULT_PORTFOLIO) as s:
            s.merge(Quote(**asset_key(ledger.load_lot(s, item_id))._asdict(), **values))

    def discard(self, item_id):
        """Manda una compra a la papelera sin pasar por la API."""
        with write_session(DEFAULT_PORTFOLIO) as s:
            ledger.record(s, void(ledger.load_lot(s, item_id).data, **ledger.stamp()))

    def correct(self, item_id, **values):
        """Corrige una compra sin pasar por la API."""
        with write_session(DEFAULT_PORTFOLIO) as s:
            data = ledger.load_lot(s, item_id).data
            ledger.record(s, replace(data, **ledger.stamp(), kind="correction", target_id=item_id, **values))

    def lot(self, item_id):
        """La compra, o None si no quedan unidades en la cartera."""
        with private_session() as s:
            lot = ledger.load_lot(s, item_id)
            return lot if lot and ledger.held([lot]) else None

    def quote(self, item_id):
        with private_session() as s:
            key = asset_key(ledger.load_lot(s, item_id))
            return ledger.load_quotes(s, [key])[key]

    def get(self, model, item_id):
        with private_session() as s:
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
