"""
Tests del backend: python -m unittest
Usan una base temporal y sustituyen las APIs externas; nunca tocan inversiones.db.
"""
import asyncio
import itertools
import json
import math
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import quote

_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["INVESTOR_DB_PATH"] = str(Path(_tmp.name) / "test.db")

from anyio.from_thread import start_blocking_portal  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

import api_manager  # noqa: E402
import database  # noqa: E402
import importar_datos  # noqa: E402
import main  # noqa: E402
from database import AlertEvent, AppSetting, CryptoInvestment, PortfolioSnapshot, PriceAlert, PriceHistory, RealizedTrade, SessionLocal, SkinInvestment, StablecoinBalance  # noqa: E402
from routers import investments  # noqa: E402
from routers.investments import API_VERSION  # noqa: E402
from services import alerts, news, notifications, portfolio_service as ps, price_series  # noqa: E402

assert Path(_tmp.name) in database.DB_PATH.parents

MODELS = (CryptoInvestment, SkinInvestment, RealizedTrade, PortfolioSnapshot, PriceHistory, StablecoinBalance, PriceAlert,
          AlertEvent, AppSetting)


class FakeNetwork:
    """Respuestas de las APIs externas. Por defecto, sin conexión."""

    def __init__(self):
        self.coins, self.search, self.csfloat, self.urls = None, [], None, []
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
        return 0, None, None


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
            mock.patch("routers.investments.get_usd_to_eur_rates_on", self.fx_rates),
            mock.patch("services.news_feeds.http_get", side_effect=ConnectionError("sin conexión")),
            mock.patch.object(api_manager.time, "sleep", lambda s: None),
            mock.patch("builtins.print"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.wait_idle)
        self.client = TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))
        # Un solo bucle de asyncio por test: abrir uno en cada petición puede colgarse en Windows
        self.client.portal = self.enterContext(start_blocking_portal())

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


class CostTests(AppTestCase):
    def test_precio_en_eur_se_conserva(self):
        self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100, buy_currency="EUR")
        self.assertAlmostEqual(self.portfolio()["cryptos"][0]["buy_price_eur"], 100, places=6)

    def test_usa_el_cambio_del_dia_de_compra(self):
        self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=2, buy_price=100,
                  buy_date="2024-01-02", fee_eur=5)
        c = self.portfolio()["cryptos"][0]
        self.assertEqual((c["buy_fx_rate"], c["buy_fx_estimated"], c["buy_date"]), (0.8, False, "2024-01-02"))
        self.assertEqual(c["total_invested_eur"], 165)

    def test_avisa_si_no_hay_cambio_historico(self):
        r = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=1, buy_date="2023-05-05")
        self.assertIn("No se pudo consultar", r.json()["message"])
        self.assertTrue(self.portfolio()["cryptos"][0]["buy_fx_estimated"])

    def test_invertido_no_cambia_con_el_dolar(self):
        self.crypto()
        before = self.portfolio()["cryptos"][0]["total_invested_eur"]
        with SessionLocal.begin() as s:
            s.get(AppSetting, "usd_eur_rate").value = "0.5"
        self.assertEqual(self.portfolio()["cryptos"][0]["total_invested_eur"], before)

    def test_posiciones_antiguas_fijan_cambio_estimado(self):
        item = self.crypto(buy_fx_rate=None)
        ps.backfill_buy_fx_rates()
        c = self.get(CryptoInvestment, item)
        self.assertEqual((c.buy_fx_rate, c.buy_fx_estimated), (0.9, True))

    def test_sin_cambio_real_no_fija_uno_inventado(self):
        with SessionLocal.begin() as s:
            s.query(AppSetting).delete()
        item = self.crypto(buy_fx_rate=None)
        with mock.patch.object(ps, "fetch_fresh_usd_to_eur_rate", lambda: None):
            ps.backfill_buy_fx_rates()
        self.assertIsNone(self.get(CryptoInvestment, item).buy_fx_rate)

    def test_editar_fecha_recalcula_el_cambio(self):
        item = self.crypto(buy_fx_estimated=True)
        self.client.put(f"/api/inversiones/crypto/{item}", json=dict(amount=1, buy_price=100, buy_date="2024-01-02"))
        c = self.get(CryptoInvestment, item)
        self.assertEqual((c.buy_fx_rate, c.buy_fx_estimated), (0.8, False))

    def save_dates(self, **dates):
        fechas = [{"id": int(key[1:]), "buy_date": day} for key, day in dates.items()]
        return self.client.put("/api/inversiones/fechas-compra", json={"fechas": fechas})

    def test_varias_fechas_a_la_vez(self):
        old, today, other = (self.crypto(amount=2, buy_fx_estimated=True) for _ in range(3))
        r = self.save_dates(**{f"c{old}": "2024-01-02", f"c{today}": date.today().isoformat()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"message": "2 fechas guardadas.", "warning": None, "cost_change_eur": -20.0})
        saved = [self.get(CryptoInvestment, i) for i in (old, today, other)]
        self.assertEqual([(c.buy_date, c.buy_fx_rate, c.buy_fx_estimated) for c in saved],
                         [("2024-01-02", 0.8, False), (date.today().isoformat(), 0.9, False), (None, 0.9, True)])

    def test_varias_fechas_sin_cambio_disponible(self):
        known, unknown = self.crypto(buy_fx_estimated=True), self.crypto(buy_fx_estimated=True)
        r = self.save_dates(**{f"c{known}": "2024-01-02", f"c{unknown}": "2023-05-05"}).json()
        self.assertIn("de 1 de ellas", r["warning"])
        c = self.get(CryptoInvestment, unknown)
        self.assertEqual((c.buy_date, c.buy_fx_rate, c.buy_fx_estimated), ("2023-05-05", 0.9, True))

    def test_varias_fechas_todo_o_nada(self):
        item = self.crypto(buy_fx_estimated=True)
        self.assertEqual(self.save_dates(**{f"c{item}": "2024-01-02", "c99999": "2024-01-02"}).status_code, 404)
        self.assertEqual(self.save_dates(**{f"c{item}": "2999-01-01"}).status_code, 422)
        self.assertEqual(self.client.put("/api/inversiones/fechas-compra", json={"fechas": []}).status_code, 422)
        self.assertIsNone(self.get(CryptoInvestment, item).buy_date)

    def test_cambio_historico_en_una_sola_consulta(self):
        series = {"2024-01-04": 0.91, "2024-01-05": 0.92, "2024-01-08": 0.93}
        response = mock.Mock(status_code=200, json=lambda: {"rates": {d: {"EUR": r} for d, r in series.items()}})
        with mock.patch.object(api_manager, "_fx_history", {}), \
                mock.patch.object(api_manager.cf_requests, "get", return_value=response) as get:
            # Domingo: vale el cambio del viernes. Antes del primer dato no se inventa ninguno
            days = ["2024-01-08", "2024-01-07", "2024-01-01"]
            self.assertEqual(api_manager.get_usd_to_eur_rates_on(days), {"2024-01-08": 0.93, "2024-01-07": 0.92})
            self.assertEqual(api_manager.get_usd_to_eur_rates_on(days[:2]), {"2024-01-08": 0.93, "2024-01-07": 0.92})
            self.assertEqual(get.call_count, 1)
            self.assertIn("2023-12-22..2024-01-08", get.call_args.args[0])
            get.side_effect = OSError("sin conexión")
            self.assertEqual(api_manager.get_usd_to_eur_rates_on(["2024-02-01"]), {})

    def test_editar_cantidad_conserva_fecha_y_cambio(self):
        item = self.crypto(buy_date="2024-01-02", buy_fx_rate=0.8, buy_fx_estimated=False, fee_eur=3)
        self.client.put(f"/api/inversiones/crypto/{item}", json=dict(amount=5, buy_price=100))
        c = self.get(CryptoInvestment, item)
        self.assertEqual((c.amount, c.buy_fx_rate, c.buy_date, c.fee_eur), (5, 0.8, "2024-01-02", 3))

    def buy_in_eur(self, **values):
        body = dict(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100, buy_currency="EUR")
        return self.post(**{**body, **values}).json()["id"]

    def cost_eur(self):
        return round(self.portfolio()["cryptos"][0]["buy_price_eur"], 6)

    def test_corregir_la_fecha_no_cambia_lo_pagado_en_euros(self):
        item = self.buy_in_eur()
        shown = self.portfolio()["cryptos"][0]["buy_price"]
        self.client.put(f"/api/inversiones/crypto/{item}", json=dict(amount=1, buy_price=shown, buy_date="2024-01-02"))
        self.assertEqual(self.cost_eur(), 100)
        c = self.get(CryptoInvestment, item)
        self.assertEqual((c.buy_price, c.buy_fx_rate, c.buy_fx_estimated), (125, 0.8, False))

    def test_varias_fechas_no_cambian_lo_pagado_en_euros(self):
        item = self.buy_in_eur()
        self.assertEqual(self.save_dates(**{f"c{item}": "2024-01-02"}).json()["cost_change_eur"], 0)
        self.assertEqual(self.cost_eur(), 100)

    def test_cambiar_el_precio_sustituye_lo_pagado_en_euros(self):
        item = self.buy_in_eur()
        self.client.put(f"/api/inversiones/crypto/{item}", json=dict(amount=1, buy_price=200, buy_date="2024-01-02"))
        self.assertEqual(self.cost_eur(), 160)
        self.client.put(f"/api/inversiones/crypto/{item}", json=dict(amount=1, buy_price=200, buy_date=None))
        self.assertEqual(self.cost_eur(), 160)

    def set_rate_age(self, **age):
        with SessionLocal.begin() as s:
            s.get(AppSetting, "usd_eur_rate").updated_at = datetime.utcnow() - timedelta(**age)

    def test_compra_de_hoy_sin_cambio_guardado_queda_estimada(self):
        with SessionLocal.begin() as s:
            s.query(AppSetting).delete()
        r = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100,
                      buy_date=date.today().isoformat())
        self.assertIn("aproximado", r.json()["warning"])
        self.assertTrue(self.portfolio()["cryptos"][0]["buy_fx_estimated"])

    def test_compra_de_hoy_con_un_cambio_antiguo_queda_estimada(self):
        today = dict(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100,
                     buy_date=date.today().isoformat())
        self.set_rate_age(hours=20)
        self.assertIsNone(self.post(**today).json()["warning"])
        self.set_rate_age(days=3)
        r = self.post(**today).json()
        self.assertIn("aproximado", r["warning"])
        self.assertTrue(self.get(CryptoInvestment, r["id"]).buy_fx_estimated)
        # Al volver la conexión, guardar la misma fecha fija el cambio real
        self.set_rate_age(hours=0)
        self.assertIsNone(self.save_dates(**{f"c{r['id']}": today["buy_date"]}).json()["warning"])
        self.assertFalse(self.get(CryptoInvestment, r["id"]).buy_fx_estimated)


class ValuationTests(AppTestCase):
    priced = dict(last_price_usd=200, last_price_eur=180, coingecko_id="bitcoin", prices_updated_at=datetime.utcnow())

    def snapshot(self):
        ps.record_daily_snapshot()
        with SessionLocal() as s:
            row = s.query(PortfolioSnapshot).one_or_none()
            return row and (row.total_value_eur, row.total_invested_eur, row.min_value_eur)

    def test_sin_cotizacion_se_valora_a_su_coste(self):
        self.crypto(fee_eur=5)
        self.skin(amount=2)
        data = self.portfolio()
        for item, cost in ((data["cryptos"][0], 95), (data["skins"][0], 20)):
            self.assertEqual((item["total_value_eur"], item["pnl_eur"], item["pnl_percentage"]), (cost, 0, 0))
        self.assertEqual((data["cryptos"][0]["current_price_eur"], data["skins"][0]["price_real_eur"]), (0, 0))

    def test_una_posicion_sin_cotizacion_no_hunde_la_grafica(self):
        self.crypto(**self.priced)
        self.assertEqual(self.snapshot(), (180, 90, 180))
        self.crypto(symbol="ZZZ", coin_id="zzz")
        self.assertEqual(self.snapshot(), (270, 180, 180))

    def test_sin_cotizacion_el_csv_no_inventa_un_precio(self):
        self.crypto()
        self.assertIn(",90.0,,90.0,0.0,0.0", self.client.get("/api/export/csv").text)

    def test_marca_los_precios_que_llevan_tiempo_sin_actualizarse(self):
        def ago(hours):
            return {**self.priced, "prices_updated_at": datetime.utcnow() - timedelta(hours=hours)}

        for hours in (1, 3):
            self.crypto(**ago(hours))
        self.crypto()  # sin cotización: se avisa aparte
        for hours in (3, 25):
            self.skin(last_steam_price=5, prices_updated_at=datetime.utcnow() - timedelta(hours=hours))
        # Sin lanzar el refresco, que cambiaría las fechas mientras se comprueban
        data = self.client.get("/api/inversiones?passive=true").json()
        self.assertEqual([c["price_stale"] for c in data["cryptos"]], [False, True, False])
        self.assertEqual([s["price_stale"] for s in data["skins"]], [False, True])

    def test_el_sondeo_de_la_pagina_no_consulta_los_mercados(self):
        self.crypto()
        self.assertEqual(self.client.get("/api/inversiones?passive=true").status_code, 200)
        self.wait_idle()
        self.assertEqual(self.net.urls, [])
        self.portfolio()
        self.assertNotEqual(self.net.urls, [])

    def test_al_vender_todo_la_grafica_baja_a_cero(self):
        item = self.crypto(**self.priced)
        self.snapshot()
        self.client.post(f"/api/inversiones/crypto/{item}/vender", json=dict(amount_sold=1, sell_price=200))
        self.portfolio()
        self.assertEqual(self.snapshot(), (0, 0, 0))

    def test_una_cartera_nueva_no_empieza_con_un_cero(self):
        self.assertIsNone(self.snapshot())

    def test_un_regalo_sin_cotizacion_no_borra_el_valor_guardado(self):
        self.crypto(**self.priced)
        self.snapshot()
        with SessionLocal.begin() as s:
            s.query(CryptoInvestment).delete()
        self.crypto(symbol="ZZZ", coin_id="zzz", buy_price=0)
        self.assertEqual(self.snapshot()[0], 180)


class SaleTests(AppTestCase):
    def sell(self, tipo, item, **body):
        return self.client.post(f"/api/inversiones/{tipo}/{item}/vender", json=body)

    def test_micro_precios_conservan_decimales(self):
        item = self.crypto(coin_id="pepe", symbol="PEPE", amount=10_000_000, buy_price=0.00001)
        self.assertEqual(self.sell("crypto", item, amount_sold=10_000_000, sell_price=0.00002).json()["pnl_eur"], 90)
        trade = self.portfolio()["realized_trades"][0]
        self.assertAlmostEqual(trade["buy_price_eur"], 0.000009, places=10)
        self.assertIn(",180.0,", self.client.get("/api/export/csv?scope=trades").text)

    def test_pnl_usa_cambio_de_compra_y_de_venta(self):
        item = self.crypto(buy_fx_rate=0.5)
        self.assertEqual(self.sell("crypto", item, amount_sold=1, sell_price=100).json()["pnl_eur"], 40)

    def test_avisa_si_el_cambio_de_hoy_no_es_fiable(self):
        with SessionLocal.begin() as s:
            s.query(AppSetting).delete()
        r = self.sell("crypto", self.crypto(), amount_sold=1, sell_price=100).json()
        self.assertIn("aproximado", r["warning"])

    def test_comisiones_se_reparten(self):
        item = self.skin(amount=4, fee_eur=8)
        r = self.sell("skin", item, amount_sold=1, sell_price=20, fee_eur=1).json()
        self.assertEqual(r["pnl_eur"], 7)  # 20 - 1 - (10 + 2)
        self.assertEqual((self.get(SkinInvestment, item).amount, self.get(SkinInvestment, item).fee_eur), (3, 6))

    def test_fecha_de_venta(self):
        item = self.skin(amount=2, buy_date="2024-01-02")
        self.assertEqual(self.sell("skin", item, amount_sold=1, sell_price=1, sold_on="2024-01-01").status_code, 400)
        self.assertEqual(self.sell("skin", item, amount_sold=1, sell_price=1, sold_on="2024-02-01").status_code, 200)
        self.assertEqual(self.portfolio()["realized_trades"][0]["sold_at"], "2024-02-01T12:00:00Z")

    def test_no_vende_mas_de_lo_disponible(self):
        self.assertEqual(self.sell("skin", self.skin(), amount_sold=2, sell_price=1).status_code, 400)
        self.assertEqual(self.sell("skin", self.skin(), amount_sold=0.5, sell_price=1).status_code, 400)


class ValidationTests(AppTestCase):
    def test_skins_solo_enteras(self):
        for amount in (0.5, 2.7):
            self.assertEqual(self.post(tipo="skin", market_hash_name="X", amount=amount, buy_price=1).status_code, 400)
        self.assertEqual(self.portfolio()["skins"], [])

    def test_fecha_futura_rechazada(self):
        day = (date.today() + timedelta(days=5)).isoformat()
        self.assertEqual(
            self.post(tipo="skin", market_hash_name="X", amount=1, buy_price=1, buy_date=day).status_code, 422)

    def test_se_puede_quitar_desgaste_y_float(self):
        item = self.skin(wear="Field-Tested", float_value=0.2)
        self.client.put(f"/api/inversiones/skin/{item}",
                        json=dict(amount=1, buy_price=1, wear=None, float_value=None))
        s = self.get(SkinInvestment, item)
        self.assertEqual((s.wear, s.float_value), (None, None))

    def test_campos_ausentes_se_conservan(self):
        item = self.skin(wear="Field-Tested", float_value=0.2)
        self.client.put(f"/api/inversiones/skin/{item}", json=dict(amount=1, buy_price=1))
        s = self.get(SkinInvestment, item)
        self.assertEqual((s.wear, s.float_value), ("Field-Tested", 0.2))


class PriceTests(AppTestCase):
    def test_dos_altas_seguidas_tienen_precio(self):
        self.net.csfloat = 1000
        for name in ("A", "B"):
            self.post(tipo="skin", market_hash_name=name, amount=1, buy_price=1)
        self.assertEqual([s["price_real_eur"] for s in self.portfolio()["skins"]], [9.0, 9.0])

    def test_alta_solo_consulta_la_skin_nueva(self):
        self.skin(market_hash_name="Vieja")
        self.post(tipo="skin", market_hash_name="Nueva", amount=1, buy_price=1)
        self.assertEqual([u for s, u in self.net.urls if s == "CSFloat" and "Vieja" in u], [])

    def test_csfloat_excluye_subastas(self):
        self.post(tipo="skin", market_hash_name="A", amount=1, buy_price=1)
        url = next(u for s, u in self.net.urls if s == "CSFloat")
        self.assertIn("type=buy_now", url)
        self.assertIn("sort_by=lowest_price", url)

    def test_sin_red_no_se_marca_como_actualizado(self):
        old = datetime(2020, 1, 1)
        item = self.skin(last_csfloat_price=5, prices_updated_at=old)
        ps.refresh_skin_prices(force=True)
        s = self.get(SkinInvestment, item)
        self.assertEqual((s.last_csfloat_price, s.prices_updated_at), (5, old))

    def test_sin_red_no_insiste_en_cada_peticion(self):
        self.skin()
        self.portfolio()
        self.net.urls.clear()
        self.assertFalse(self.portfolio()["refreshing"])
        self.assertEqual(self.net.urls, [])

    def test_fallo_de_coingecko_no_cambia_ids(self):
        self.net.search = [{"id": "otra", "symbol": "BTC"}, {"id": "otra", "symbol": "ZZZ"}]
        known, unknown = self.crypto(coingecko_id="bitcoin"), self.crypto(coin_id="zzz", symbol="ZZZ")
        for response in (429, 500, None):
            self.net.coins = response
            ps.api_client.crypto_blocked_until = 0
            ps.refresh_crypto_prices(force=True)
        self.assertEqual(self.get(CryptoInvestment, known).coingecko_id, "bitcoin")
        self.assertIsNone(self.get(CryptoInvestment, unknown).coingecko_id)

    def test_id_verificado_no_se_sustituye_aunque_falte(self):
        self.net.coins, self.net.search = {}, [{"id": "otra", "symbol": "ZZZ"}]
        item = self.crypto(coin_id="zzz", symbol="ZZZ", coingecko_id="zzz-original")
        ps.refresh_crypto_prices(force=True)
        self.assertEqual(self.get(CryptoInvestment, item).coingecko_id, "zzz-original")

    def test_moneda_desconocida_solo_por_coincidencia_exacta(self):
        self.net.coins = {"zzz-coin": {"usd": 2, "eur": 1.8}}
        item = self.crypto(coin_id="zzz", symbol="ZZZ")
        self.net.search = [{"id": "zzz-coin", "symbol": "ZZZINU", "name": "Zzz Inu"}]
        ps.refresh_crypto_prices(force=True)
        self.assertIsNone(self.get(CryptoInvestment, item).last_price_usd)
        self.net.search = [{"id": "zzz-coin", "symbol": "zzz"}]
        ps.refresh_crypto_prices(force=True)
        self.assertEqual(self.get(CryptoInvestment, item).last_price_usd, 2)

    def test_id_escrito_por_el_usuario_tiene_prioridad(self):
        self.assertEqual(ps.resolve_coingecko_id(CryptoInvestment(symbol="SONIC", coin_id="sonic-svm")), "sonic-svm")
        self.assertEqual(ps.resolve_coingecko_id(CryptoInvestment(symbol="BTC", coin_id="btc")), "bitcoin")

    def test_nombres_abreviados_de_skins(self):
        cases = {
            ("AWP Asiimov", "Field-Tested"): "AWP | Asiimov (Field-Tested)",
            ("StatTrak™ AK-47 Redline", None): "StatTrak™ AK-47 | Redline",
            ("MA41-S Hyper Beast", None): "M4A1-S | Hyper Beast",
            ("Rio Legends Capsule", None): "Rio 2022 Legends Sticker Capsule",
            ("Stockholm Challengers Autograph", None): "Stockholm 2021 Challengers Autograph Capsule",
            ("Rio Dust II Package", None): "Rio 2022 Dust II Souvenir Package",
            ("Weapon Case", None): "CS:GO Weapon Case",
        }
        for (name, wear), official in cases.items():
            skin = SkinInvestment(market_hash_name=name, wear=wear)
            self.assertEqual(ps.resolve_exact_market_hash_name(skin), official)
        # Los nombres que ya son oficiales no cambian
        for name in ("AWP | Asiimov (Field-Tested)", "Rio 2022 Legends Sticker Capsule", "Revolution Case",
                     "Rio 2022 Dust II Souvenir Package", "Sticker | AWP Country", "★ Karambit | Doppler (Factory New)"):
            self.assertEqual(ps.resolve_exact_market_hash_name(SkinInvestment(market_hash_name=name)), name)

    def test_caida_abrupta_se_acepta_al_confirmarse(self):
        price, pending = api_manager.filter_anomaly(1, 10, "x", now=0)
        self.assertEqual(price, 10)
        price, pending = api_manager.filter_anomaly(1.1, 10, "x", pending=pending, now=60)
        self.assertEqual(price, 10)
        self.assertEqual(api_manager.filter_anomaly(1.1, 10, "x", pending=pending, now=1900), (1.1, None))

    def test_lectura_pendiente_se_guarda(self):
        self.net.csfloat = 100
        item = self.skin(last_csfloat_price=50)
        ps.refresh_skin_prices(force=True)
        s = self.get(SkinInvestment, item)
        self.assertEqual(s.last_csfloat_price, 50)
        self.assertIn("csfloat", s.pending_prices_json)

    def test_valoracion_externa_usa_la_mediana(self):
        self.assertEqual(api_manager.pick_skin_price(None, None, {"a": 1, "b": 2, "c": 99}), (2, "external"))

    def test_borrar_durante_el_refresco_no_pierde_el_resto(self):
        gone, kept = self.skin(market_hash_name="A"), self.skin(market_hash_name="B")
        real = ps.api_client.get_unified_skin_prices
        self.net.csfloat = 1000

        def fetch(*args, **kwargs):
            self.client.delete(f"/api/inversiones/skin/{gone}")
            return real(*args, **kwargs)

        with mock.patch.object(ps.api_client, "get_unified_skin_prices", fetch):
            ps.refresh_skin_prices(force=True)
        self.assertEqual(self.get(SkinInvestment, kept).last_csfloat_price, 9)

    def test_editar_durante_el_refresco_no_mezcla_precios(self):
        item = self.skin(market_hash_name="A")
        with mock.patch.object(ps.api_client, "get_unified_skin_prices") as fetch:
            def rename(names, db_fallbacks):
                with SessionLocal.begin() as s:
                    s.get(SkinInvestment, item).market_hash_name = "B"
                return {n: dict(precio_csfloat=7, precio_steam=None, precio_skinport=None,
                                external_prices={}, pending={}, fresh=True) for n in names}
            fetch.side_effect = rename
            ps.refresh_skin_prices(force=True)
        self.assertIsNone(self.get(SkinInvestment, item).last_csfloat_price)


class PriceHistoryTests(AppTestCase):
    def day(self, days_ago):
        return (datetime.utcnow() - timedelta(days=days_ago)).strftime("%Y-%m-%d")

    def history(self):
        with SessionLocal() as s:
            return {(h.asset_type, h.asset_key, h.day): h for h in s.query(PriceHistory)}

    def past(self, kind, key, days_ago, price, **values):
        with SessionLocal.begin() as s:
            s.add(PriceHistory(asset_type=kind, asset_key=key, day=self.day(days_ago), price_eur=price,
                               **{"source": "csfloat", **values}))

    def test_guarda_un_precio_por_activo_y_dia(self):
        self.crypto(), self.crypto(amount=2), self.skin()
        self.net.coins, self.net.csfloat = {"bitcoin": {"usd": 100, "eur": 90}}, 1000
        ps.refresh_crypto_prices(force=True), ps.refresh_skin_prices(force=True)
        self.net.coins = {"bitcoin": {"usd": 110, "eur": 99}}
        ps.refresh_crypto_prices(force=True)
        rows = self.history()
        self.assertEqual(len(rows), 2)
        btc = rows["crypto", "bitcoin", self.day(0)]
        self.assertEqual((btc.price_eur, btc.price_usd, btc.source), (99, 110, "coingecko"))
        self.assertEqual(rows["skin", "Caja", self.day(0)].source, "csfloat")

    def test_sin_respuesta_no_se_inventa_historico(self):
        self.crypto(last_price_eur=50, last_price_usd=55), self.skin(last_csfloat_price=5)
        ps.refresh_crypto_prices(force=True), ps.refresh_skin_prices(force=True)
        self.assertEqual(self.history(), {})

    def test_se_inicia_una_vez_con_los_precios_guardados(self):
        old = datetime.utcnow() - timedelta(days=2)
        self.crypto(last_price_eur=50, last_price_usd=55, prices_updated_at=old)
        self.skin()  # sin precio todavía
        ps.seed_price_history()
        self.assertEqual(list(self.history()), [("crypto", "bitcoin", self.day(2))])
        self.skin(market_hash_name="Otra", last_csfloat_price=5, prices_updated_at=old)
        ps.seed_price_history()
        self.assertEqual(len(self.history()), 1)

    def test_referencia_de_la_variacion_diaria(self):
        self.skin(), self.skin(market_hash_name="Nueva", buy_price=7, buy_date=self.day(0))
        self.skin(market_hash_name="Sin datos"), self.skin(market_hash_name="Otra")
        self.past("skin", "Caja", 0, 999)  # hoy no cuenta
        self.past("skin", "Caja", 5, 4)  # no se actualizó hace 3 días: vale su último precio
        self.past("skin", "Otra", 3, 8)
        self.past("crypto", "bitcoin", 1, 80)  # las criptomonedas no usan el histórico
        data = self.portfolio()
        self.assertEqual((data["previous_day"], data["history_since"]), (self.day(3), self.day(5)))
        self.assertEqual([s["previous_price_eur"] for s in data["skins"]], [4, 7, None, 8])

    def test_sin_historico_no_hay_referencia(self):
        self.crypto(), self.skin()
        data = self.portfolio()
        self.assertEqual((data["previous_day"], data["history_since"]), (None, None))
        for item in data["cryptos"] + data["skins"]:
            self.assertEqual((item["previous_price_eur"], item["price_changes"]), (None, {}))

    def test_variacion_de_criptomonedas_segun_coingecko(self):
        old, new = self.crypto(), self.crypto(buy_date=self.day(0))
        self.net.coins = {"bitcoin": {"usd": 100, "eur": 90, "eur_24h_change": -10}}
        self.net.markets = [{"id": "bitcoin", "price_change_percentage_7d_in_currency": 5,
                             "price_change_percentage_30d_in_currency": None}]
        ps.refresh_crypto_prices(force=True)
        items = {c["id"]: c for c in self.portfolio()["cryptos"]}
        self.assertEqual({k: v["pct"] for k, v in items[old]["price_changes"].items()}, {"1d": -10, "7d": 5})
        self.assertAlmostEqual(items[old]["previous_price_eur"], 100)
        self.assertEqual(items[new]["previous_price_eur"], 90)  # comprada hoy: cuenta desde su coste

        # Si falla la segunda consulta se conserva el precio y no se muestra una variación antigua
        self.net.coins["bitcoin"].update(eur=95, eur_24h_change=1)
        self.net.markets = 429
        ps.refresh_crypto_prices(force=True)
        item = self.portfolio()["cryptos"][0]
        self.assertEqual((item["current_price_eur"], list(item["price_changes"])), (95, ["1d"]))

    def test_variacion_antigua_no_se_muestra_como_de_hoy(self):
        self.crypto(last_price_eur=90, price_changes_json='{"1d": 5}',
                    prices_updated_at=datetime.utcnow() - timedelta(days=2))
        item = self.portfolio()["cryptos"][0]
        self.assertEqual((item["price_changes"], item["previous_price_eur"]), ({}, None))

    def test_posicion_sin_variacion_guardada_se_actualiza(self):
        now = datetime.utcnow()
        self.crypto(last_price_eur=90, prices_updated_at=now)
        with SessionLocal() as s:
            self.assertTrue(ps.has_stale_prices(s, "crypto"))
        self.net.coins = {"bitcoin": {"usd": 100, "eur": 90}}  # CoinGecko puede no darla
        ps.refresh_crypto_prices()
        with SessionLocal() as s:
            self.assertFalse(ps.has_stale_prices(s, "crypto"))

    def test_variacion_de_skins_segun_el_historico(self):
        self.skin(last_csfloat_price=12, last_steam_price=18)
        self.past("skin", "Caja", 1, 10, steam_price_eur=20)
        self.past("skin", "Caja", 9, 8)  # dentro del margen de 7 días
        self.past("skin", "Caja", 38, 6)  # demasiado antiguo para 30 días
        changes = self.portfolio()["skins"][0]["price_changes"]
        self.assertEqual(sorted(changes), ["1d", "7d"])
        self.assertAlmostEqual(changes["1d"]["pct"], 20)
        self.assertAlmostEqual(changes["1d"]["steam_pct"], -10)
        self.assertAlmostEqual(changes["7d"]["pct"], 50)
        self.assertIsNone(changes["7d"]["steam_pct"])

    def test_cambiar_de_mercado_no_cuenta_como_variacion(self):
        self.skin(last_steam_price=15)  # antes se valoraba con CSFloat
        self.past("skin", "Caja", 1, 10, steam_price_eur=15)
        self.assertEqual(self.portfolio()["skins"][0]["price_changes"], {})

    def test_copia_json_incluye_el_historico(self):
        self.past("skin", "Caja", 1, 4)
        copy = self.client.get("/api/export/json").json()
        self.past("skin", "Caja", 2, 3)
        self.assertEqual(self.client.post("/api/import/json", json=copy).status_code, 200)
        self.assertEqual(list(self.history()), [("skin", "Caja", self.day(1))])
        del copy["price_history"]  # copia antigua: conserva el histórico actual
        self.assertEqual(self.client.post("/api/import/json", json=copy).status_code, 200)
        self.assertEqual(len(self.history()), 1)


class FrontendTests(unittest.TestCase):
    def test_la_pagina_y_el_servidor_son_de_la_misma_version(self):
        api = Path(main.__file__).parent / "frontend" / "src" / "services" / "api.ts"
        self.assertIn(f"const REQUIRED_API_VERSION = {API_VERSION};", api.read_text(encoding="utf-8"))

    def test_el_navegador_comprueba_si_hay_version_nueva(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "index.html"
            page.write_text("v1", encoding="utf-8")
            client = TestClient(main.FrontendFiles(directory=folder, html=True))
            first = client.get("/")
            self.assertEqual(first.headers["cache-control"], "no-cache")
            known = {"If-None-Match": first.headers["etag"]}
            again = client.get("/", headers=known)
            self.assertEqual((again.status_code, again.headers["cache-control"]), (304, "no-cache"))
            page.write_text("version 2", encoding="utf-8")
            self.assertEqual(client.get("/", headers=known).text, "version 2")
            self.assertIn("frame-ancestors 'none'", first.headers["content-security-policy"])


class StablecoinTests(AppTestCase):
    def save(self, **body):
        return self.client.post("/api/estables", json={"symbol": "USDT", "amount": 100, **body})

    def test_suman_al_valor_y_a_lo_invertido_sin_pnl(self):
        self.crypto(last_price_usd=60, last_price_eur=50, prices_updated_at=datetime.utcnow(), price_changes_json="{}")
        before = self.client.get("/api/resumen").json()
        self.assertEqual(self.save(location=" KuCoin ").status_code, 201)
        self.assertEqual(self.save(symbol="EURC", amount=5, location=" ").status_code, 201)
        usdt, eurc = self.portfolio()["stablecoins"]
        self.assertEqual((usdt["symbol"], usdt["value_eur"], usdt["location"]), ("USDT", 90, "KuCoin"))
        self.assertEqual((eurc["value_eur"], eurc["location"]), (5, None))
        after = self.client.get("/api/resumen").json()
        self.assertAlmostEqual(after["total_value_eur"] - before["total_value_eur"], 95)
        self.assertAlmostEqual(after["total_invested_eur"] - before["total_invested_eur"], 95)
        self.assertEqual(after["total_pnl_eur"], before["total_pnl_eur"])
        self.assertAlmostEqual(self.client.get("/api/snapshots").json()[-1]["crypto_value_eur"], 145)

    def test_editar_y_eliminar(self):
        item = self.save().json()["id"]
        body = {"symbol": "USDC", "amount": 2.5, "location": "Binance"}
        self.assertEqual(self.client.put(f"/api/estables/{item}", json=body).status_code, 200)
        saved = self.portfolio()["stablecoins"][0]
        self.assertEqual({k: saved[k] for k in body}, body)
        self.assertEqual(self.client.delete(f"/api/estables/{item}").status_code, 200)
        self.assertEqual(self.portfolio()["stablecoins"], [])
        self.assertEqual(self.client.put(f"/api/estables/{item}", json=body).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/estables/{item}").status_code, 404)

    def test_datos_no_validos(self):
        for bad in ({"amount": 0}, {"amount": -1}, {"symbol": "BTC"}, {"location": "x" * 41}):
            self.assertEqual(self.save(**bad).status_code, 422, bad)
        self.assertEqual(self.portfolio()["stablecoins"], [])

    def test_copia_y_csv(self):
        self.save(location="=KuCoin")
        self.assertIn("estable,USDT,'=KuCoin,100.0", self.client.get("/api/export/csv").text)
        backup = self.client.get("/api/export/json").json()
        self.client.delete(f"/api/estables/{backup['stablecoin_balances'][0]['id']}")
        self.assertEqual(self.client.post("/api/import/json", json=backup).status_code, 200)
        self.assertEqual(self.client.get("/api/export/json").json()["stablecoin_balances"], backup["stablecoin_balances"])


class AlertTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.now = datetime.utcnow()

    def coin(self, price, pct=0, **values):
        return self.crypto(coingecko_id="bitcoin", last_price_usd=price, last_price_eur=price, prices_updated_at=self.now,
                           price_changes_json=f'{{"1d": {pct}}}', **values)

    def set_price(self, price, pct=0):
        with SessionLocal.begin() as s:
            s.query(CryptoInvestment).update({"last_price_eur": price, "price_changes_json": f'{{"1d": {pct}}}'})

    def new(self, target, key="bitcoin", kind="crypto"):
        return self.client.post("/api/alertas", json={"asset_type": kind, "asset_key": key, "target_eur": target})

    def state(self):
        r = self.client.get("/api/alertas")
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_avisa_una_vez_al_llegar_al_precio(self):
        self.coin(100)
        self.assertEqual([self.new(t).status_code for t in (120, 80)], [201, 201])
        self.assertEqual([(a["target_eur"], a["direction"], a["price_eur"]) for a in self.state()["alerts"]],
                         [(80, "down", 100), (120, "up", 100)])
        alerts.check_alerts()
        self.assertEqual(self.toasts, [])
        self.set_price(121.5)
        alerts.check_alerts()
        alerts.check_alerts()
        self.assertEqual(self.toasts, [("BTC ha subido hasta 121,50 €", "Tu alerta: 120,00 €")])
        state = self.state()
        self.assertEqual((state["unread"], [a["target_eur"] for a in state["alerts"]]), (1, [80]))
        self.client.post("/api/alertas/leidos")
        self.assertEqual(self.state()["unread"], 0)
        self.set_price(80)
        alerts.check_alerts()
        self.assertEqual(self.toasts[-1], ("BTC ha bajado hasta 80,00 €", "Tu alerta: 80,00 €"))
        self.assertEqual(self.state()["alerts"], [])

    def test_indica_de_que_activo_son(self):
        self.coin(100, pct=30)
        self.new(120)
        alerts.check_alerts()
        state = self.state()
        self.assertEqual([a["asset_key"] for a in state["alerts"] + state["events"]], ["bitcoin", "bitcoin"])

    def test_alertas_no_validas(self):
        self.coin(100)
        self.assertEqual(self.new(120).status_code, 201)
        for target, key, code in ((120, "bitcoin", 400), (100, "bitcoin", 400), (0, "bitcoin", 422), (5, "otra", 404)):
            self.assertEqual(self.new(target, key).status_code, code)
        item = self.state()["alerts"][0]["id"]
        self.assertEqual([self.client.delete(f"/api/alertas/{item}").status_code for _ in range(2)], [200, 404])

    def test_activo_vendido_conserva_la_alerta_sin_precio(self):
        self.coin(100)
        self.new(120)
        with SessionLocal.begin() as s:
            s.query(CryptoInvestment).delete()
        alerts.check_alerts()
        self.assertIsNone(self.state()["alerts"][0]["price_eur"])

    def test_movimiento_brusco_se_avisa_una_vez_al_dia(self):
        self.coin(100, pct=12.34)
        self.coin(100, pct=12.34)  # otra compra del mismo activo
        alerts.check_alerts()
        alerts.check_alerts()
        self.assertEqual(self.toasts, [("BTC sube un 12,3 %", "En 24 h. Precio: 100,00 €")])
        self.set_price(80, pct=-20)
        alerts.check_alerts()
        self.assertEqual(self.toasts[-1][0], "BTC baja un 20,0 %")
        with SessionLocal.begin() as s:
            s.query(AlertEvent).update({"created_at": self.now - timedelta(hours=25)})
        alerts.check_alerts()
        self.assertEqual(len(self.toasts), 3)

    def test_movimientos_que_no_avisan(self):
        self.coin(100, pct=9.9)                 # por debajo del umbral
        self.crypto(symbol="DAG", coingecko_id="dag", amount=1, last_price_usd=0.8, last_price_eur=0.8,
                    prices_updated_at=self.now, price_changes_json='{"1d": 97}')  # menos de 1 euro
        alerts.check_alerts()
        self.assertEqual(self.state()["events"], [])
        settings = {"moves_enabled": False, "crypto_pct": 5, "skin_pct": 5, "windows_enabled": True}
        self.assertEqual(self.client.put("/api/alertas/ajustes", json=settings).status_code, 200)
        alerts.check_alerts()
        self.assertEqual(self.state()["events"], [])
        self.assertEqual(self.client.put("/api/alertas/ajustes", json={**settings, "crypto_pct": 0}).status_code, 422)
        self.client.put("/api/alertas/ajustes", json={**settings, "moves_enabled": True, "windows_enabled": False})
        alerts.check_alerts()
        self.assertEqual([e["asset_name"] for e in self.state()["events"]], ["BTC"])
        self.assertEqual(self.toasts, [])

    def test_skins_se_contrastan_con_steam(self):
        yesterday = (self.now - timedelta(days=1)).strftime("%Y-%m-%d")
        for name, price, steam_before in (("Confirmada", 12, 10), ("Solo una oferta", 12, 14), ("Céntimos", 0.3, 10)):
            self.skin(market_hash_name=name, amount=100, last_csfloat_price=price, last_steam_price=13,
                      prices_updated_at=self.now)
            with SessionLocal.begin() as s:
                s.add(PriceHistory(asset_type="skin", asset_key=name, day=yesterday, price_eur=price / 1.2,
                                   steam_price_eur=steam_before, source="csfloat"))
        alerts.check_alerts()
        self.assertEqual([t[0] for t in self.toasts], ["Confirmada sube un 20,0 %"])
        self.assertEqual(self.state()["events"][0]["since"], yesterday)

    def test_varios_avisos_en_una_notificacion(self):
        for i in range(5):
            self.crypto(symbol=f"C{i}", coingecko_id=f"c{i}", last_price_usd=100, last_price_eur=100,
                        prices_updated_at=self.now, price_changes_json=f'{{"1d": {20 + i}}}')
        alerts.check_alerts()
        self.assertEqual(self.toasts, [("5 avisos de precio", "C4 sube un 24,0 %\nC3 sube un 23,0 %\ny 3 más")])
        self.assertEqual([e["asset_name"] for e in self.state()["events"]], ["C4", "C3", "C2", "C1", "C0"])

    def test_se_comprueban_al_refrescar_precios(self):
        self.coin(100)
        self.new(120)
        self.net.coins = {"bitcoin": {"usd": 150, "eur": 130, "eur_24h_change": 1}}
        self.assertTrue(ps.start_refresh("crypto", force=True))
        self.wait_idle()
        self.assertEqual(self.toasts, [("BTC ha subido hasta 130,00 €", "Tu alerta: 120,00 €")])

    def test_refresco_periodico(self):
        started, news_turns = [], []
        backups = mock.Mock()

        async def sleep(seconds):
            self.assertEqual(seconds, 15 * 60)
            if len(started) >= 17:
                raise asyncio.CancelledError

        with mock.patch.object(main, "start_refresh", lambda kind, force: started.append(kind)), \
                mock.patch.object(main, "daily_backup", backups), \
                mock.patch.object(news, "start_refresh", lambda: news_turns.append(backups.call_count)), \
                mock.patch.object(main.asyncio, "sleep", sleep), self.assertRaises(asyncio.CancelledError):
            asyncio.run(main.periodic_refresh_loop())
        self.assertEqual(started, ["crypto"] * 16 + ["skins"])
        # Se intenta en cada vuelta: así también se hace si la app lleva días sin reiniciarse
        self.assertEqual(backups.call_count, 16)
        self.assertEqual(news_turns, [4, 8, 12, 16])

    def test_copia_json_incluye_las_alertas(self):
        self.coin(100)
        self.new(120)
        backup = self.client.get("/api/export/json").json()
        self.client.delete(f"/api/alertas/{self.state()['alerts'][0]['id']}")
        self.assertEqual(self.client.post("/api/import/json", json=backup).status_code, 200)
        self.assertEqual(self.client.get("/api/export/json").json()["price_alerts"], backup["price_alerts"])
        self.assertEqual(len(backup["price_alerts"]), 1)

    def test_el_nombre_de_un_activo_no_llega_al_comando(self):
        with mock.patch.object(notifications.subprocess, "run") as run, \
                mock.patch.object(notifications.sys, "platform", "win32"):
            run.return_value.returncode = 0
            self.assertTrue(notifications.notify_windows("$(calc) <x>", "a & b"))
        command, env = run.call_args.args[0], run.call_args.kwargs["env"]
        self.assertNotIn("calc", " ".join(command))
        self.assertIn("<text>$(calc) &lt;x&gt;</text><text>a &amp; b</text>", env["INVESTOR_TOAST_XML"])


class ExportTests(AppTestCase):
    def test_un_nombre_no_se_ejecuta_como_formula_en_excel(self):
        self.skin(market_hash_name='=HYPERLINK("x")', wear="@SUM(1)")
        self.skin(market_hash_name="AK-47 | Redline")
        text = self.client.get("/api/export/csv").text
        self.assertIn("'=HYPERLINK", text)
        self.assertIn("'@SUM(1)", text)
        self.assertIn(",AK-47 | Redline,", text)


class SecurityTests(AppTestCase):
    def remote(self, host="192.168.1.10:8000"):
        return TestClient(main.app, base_url=f"http://{host}", client=("192.168.1.50", 5000))

    def test_otra_web_no_puede_leer_ni_borrar(self):
        item = self.skin()
        evil = {"Origin": "https://evil.example"}
        self.assertEqual(self.client.get("/api/inversiones", headers=evil).status_code, 403)
        r = self.client.delete(f"/api/inversiones/skin/{item}", headers=evil)
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("access-control-allow-origin", r.headers)
        self.assertIsNotNone(self.get(SkinInvestment, item))

    def test_mismo_origen_y_vite_permitidos(self):
        for origin in ("http://localhost:8000", "http://localhost:5173"):
            self.assertEqual(self.client.get("/api/inversiones", headers={"Origin": origin}).status_code, 200)

    def test_remoto_sin_clave_configurada(self):
        with mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": ""}):
            r = self.remote().get("/api/inversiones")
        self.assertEqual((r.status_code, r.json()["code"]), (403, "remote_disabled"))

    def test_remoto_exige_la_clave_correcta(self):
        with mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": "prueba-ñ"}):
            get = self.remote().get
            self.assertEqual(get("/api/inversiones").status_code, 401)
            self.assertEqual(get("/api/inversiones", headers={"X-Access-Token": "mala"}).status_code, 401)
            ok = {"X-Access-Token": quote("prueba-ñ")}
            self.assertEqual(get("/api/export/json", headers=ok).status_code, 200)

    def tailscale(self, host="pc.tail1234.ts.net"):
        """Petición reenviada por tailscale serve: llega desde 127.0.0.1 con cabeceras de proxy."""
        client = TestClient(main.app, base_url=f"https://{host}", client=("127.0.0.1", 5000))
        client.headers.update({"X-Forwarded-For": "100.101.102.103", "X-Forwarded-Proto": "https",
                               "X-Forwarded-Host": "pc.tail1234.ts.net"})
        return client

    def test_tailscale_serve_exige_la_clave(self):
        site = {"Origin": "https://pc.tail1234.ts.net"}
        for host in ("pc.tail1234.ts.net", "127.0.0.1:8000"):  # Host conservado o reescrito
            with self.subTest(host=host), mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": "clave"}):
                client = self.tailscale(host)
                self.assertEqual(client.get("/api/inversiones").status_code, 401)
                ok = {**site, "X-Access-Token": "clave"}
                r = client.post("/api/inversiones", headers=ok, json=dict(
                    tipo="skin", market_hash_name="Caja", amount=1, buy_price=1))
                self.assertEqual(r.status_code, 201, r.text)

    def test_documentacion_solo_local_o_con_clave(self):
        self.assertEqual(self.client.get("/openapi.json").status_code, 200)
        with mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": "clave"}):
            for path in ("/docs", "/redoc", "/openapi.json"):
                self.assertEqual(self.tailscale().get(path).status_code, 401, path)
            r = self.tailscale().get("/openapi.json", headers={"X-Access-Token": "clave"})
            self.assertEqual(r.status_code, 200)

    def test_vite_solo_desde_este_equipo(self):
        r = self.client.get("/api/inversiones", headers={"Origin": "http://192.168.1.10:5173"})
        self.assertEqual(r.status_code, 403)

    def test_dns_rebinding_no_cuenta_como_local(self):
        rebound = TestClient(main.app, base_url="http://evil.example:8000", client=("127.0.0.1", 5000))
        with mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": ""}):
            self.assertEqual(rebound.get("/api/inversiones").status_code, 403)


class BackupTests(AppTestCase):
    def test_exportar_y_restaurar_es_identico(self):
        self.crypto(buy_date="2024-01-02", fee_eur=1.5, paid_price_eur=90, coingecko_id="bitcoin", last_price_usd=5, last_price_eur=4,
                    prices_updated_at=datetime.utcnow())
        self.skin(wear="Field-Tested", external_prices_json='{"DMarket": 3.5}', last_steam_price=4,
                  prices_updated_at=datetime.utcnow())
        self.add(RealizedTrade, asset_type="skin", asset_name="X", amount_sold=1, buy_price_eur=1,
                 sell_price_eur=2, pnl_eur=1, pnl_percentage=100)
        self.portfolio()
        before = self.client.get("/api/export/json").json()
        with SessionLocal.begin() as s:
            for model in MODELS[:4]:
                s.query(model).delete()
        r = self.client.post("/api/import/json", json=before)
        self.assertEqual(r.status_code, 200, r.text)
        after = self.client.get("/api/export/json").json()
        for key in ("crypto_investments", "skin_investments", "realized_trades", "portfolio_snapshots"):
            self.assertTrue(before[key])
            self.assertEqual(before[key], after[key])

    def test_copia_anterior_a_las_estables_no_mezcla_carteras(self):
        self.crypto(last_price_eur=50, last_price_usd=60)
        old = self.client.get("/api/export/json").json()
        for key in ("stablecoin_balances", "price_alerts", "price_history"):
            del old[key]
        self.assertIsNone(self.client.post("/api/import/json", json=old).json()["warning"])
        self.add(StablecoinBalance, symbol="USDT", amount=50, location="X")
        self.add(PriceAlert, asset_type="crypto", asset_key="btc", asset_name="BTC", direction="up", target_eur=99)
        r = self.client.post("/api/import/json", json=old)
        self.assertIn("monedas estables", r.json()["warning"])
        self.assertEqual(self.portfolio()["stablecoins"], [])
        # Las alertas no forman parte del patrimonio: se conservan
        self.assertEqual(len(self.client.get("/api/alertas").json()["alerts"]), 1)

    def test_copia_invalida_no_borra_nada(self):
        self.skin()
        for bad in ({}, {"crypto_investments": [{"id": 1}], "skin_investments": [], "realized_trades": [],
                         "portfolio_snapshots": []}):
            self.assertEqual(self.client.post("/api/import/json", json=bad).status_code, 422)
        self.assertEqual(len(self.portfolio()["skins"]), 1)

    def test_copia_con_ids_repetidos_se_revierte(self):
        self.skin()
        row = dict(id=1, market_hash_name="X", amount=1, buy_price=1)
        body = dict(crypto_investments=[], skin_investments=[row, row], realized_trades=[], portfolio_snapshots=[])
        self.assertEqual(self.client.post("/api/import/json", json=body).status_code, 400)
        self.assertEqual(self.portfolio()["skins"][0]["market_hash_name"], "Caja")


class UndoTests(AppTestCase):
    """Deshacer una venta. Los ID son los de docs/SPEC.md."""

    CONDITIONS = {
        "crypto": ("coin_id", "symbol", "buy_price", "paid_price_eur", "buy_fx_rate", "buy_fx_estimated", "buy_date",
                   "coingecko_id"),
        "skin": ("market_hash_name", "wear", "float_value", "buy_price", "buy_date"),
    }
    MODELS = {"crypto": CryptoInvestment, "skin": SkinInvestment}
    REPEATS = 20

    def tearDown(self):
        # IF-07: ninguna copia exportada por la app se rechaza
        self.assertEqual(self.restore(self.backup()).status_code, 200)

    def post_sale(self, tipo, item, amount, **body):
        body = dict(amount_sold=amount, sell_price=20) | body
        return self.client.post(f"/api/inversiones/{tipo}/{item}/vender", json=body)

    def sell(self, tipo, item, amount, **body):
        r = self.post_sale(tipo, item, amount, **body)
        self.assertEqual(r.status_code, 200, r.text)
        return next(t for t in self.trades() if t["id"] == r.json()["trade_id"])

    def trades(self):
        return self.client.get("/api/inversiones?passive=true").json()["realized_trades"]

    def post_undo(self, trade):
        return self.client.post(f"/api/realized-trades/{trade['id']}/deshacer", json={"sale_ref": trade["sale_ref"]})

    def undo(self, trade):
        r = self.post_undo(trade)
        self.wait_idle()
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def forget(self, trade):
        return self.client.delete(f"/api/realized-trades/{trade['id']}", params={"sale_ref": trade["sale_ref"]})

    def edit(self, tipo, item, **body):
        self.assertEqual(self.client.put(f"/api/inversiones/{tipo}/{item}", json=body).status_code, 200)
        self.wait_idle()

    def lots(self, tipo):
        with SessionLocal() as s:
            return s.query(self.MODELS[tipo]).order_by(self.MODELS[tipo].id).all()

    def amounts(self, tipo="skin"):
        return [(lot.amount, lot.fee_eur or 0) for lot in self.lots(tipo)]

    def conditions(self, tipo, lot):
        return {field: getattr(lot, field) for field in self.CONDITIONS[tipo]}

    def clear(self):
        with SessionLocal.begin() as s:
            for model in MODELS[:3]:
                s.query(model).delete()

    def rows(self, *models):
        with SessionLocal() as s:
            return [[getattr(row, c.name) for c in m.__table__.columns]
                    for m in models for row in s.query(m).order_by(*m.__table__.primary_key)]

    def backup(self):
        return self.client.get("/api/export/json").json()

    def restore(self, copy):
        # Con json.dumps, NaN e infinito llegan al servidor como texto
        return self.client.post("/api/import/json", content=json.dumps(copy), headers={"Content-Type": "application/json"})

    def old_trade(self):
        return self.add(RealizedTrade, asset_type="skin", asset_name="Caja", amount_sold=1, buy_price_eur=1,
                        sell_price_eur=2, pnl_eur=1, pnl_percentage=100)

    # ---------------------------------------------------------- volver a la cartera

    def test_req01_se_puede_deshacer_tambien_despues_de_reiniciar(self):
        trade = self.sell("crypto", self.crypto(), 1)
        self.assertTrue(trade["can_undo"])
        with TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000)):
            self.assertEqual(self.trades(), [trade])
        self.undo(trade)
        self.assertEqual(self.amounts("crypto"), [(1, 0)])

    def test_req02_una_venta_total_recrea_la_compra(self):
        def realized():
            ps.record_daily_snapshot()
            with SessionLocal() as s:
                return s.query(PortfolioSnapshot).one().realized_pnl_eur

        bought = {
            "crypto": dict(coin_id="btc", symbol="BTC", amount=0.7, buy_price=100, buy_currency="EUR",
                           buy_date="2024-01-02", fee_eur=1.3),
            "skin": dict(market_hash_name="AK-47 | Redline", wear="Field-Tested", float_value=0.1234567890123, amount=3,
                         buy_price=9.99, buy_date="2024-01-02", fee_eur=0.7),
        }
        for tipo, values in bought.items():
            item = self.post(tipo=tipo, **values).json()["id"]
            [before] = self.lots(tipo)
            trade = self.sell(tipo, item, values["amount"], fee_eur=2)
            self.assertEqual((self.lots(tipo), realized()), ([], trade["pnl_eur"]))
            r = self.undo(trade)
            [after] = self.lots(tipo)
            self.assertEqual((r["result"], r["id"], r["tipo"]), ("recreated", after.id, tipo))
            self.assertEqual(self.conditions(tipo, after), self.conditions(tipo, before))
            self.assertEqual((after.amount, after.fee_eur), (before.amount, before.fee_eur))
            self.assertEqual((self.trades(), realized()), ([], 0))

    def test_req03_una_venta_parcial_se_suma_a_su_compra(self):
        item = self.skin(amount=4, fee_eur=8)
        trade = self.sell("skin", item, 1, fee_eur=1)
        r = self.undo(trade)
        self.assertEqual((r["result"], r["id"]), ("merged", item))
        self.assertEqual(r["message"], "Venta deshecha: 1 u. de Caja, de vuelta en su compra.")
        self.assertEqual(self.amounts(), [(4, 8)])

    def test_req04_si_la_compra_se_edito_vuelve_aparte(self):
        original = dict(amount=3, buy_price=10, buy_date="2024-01-02")
        for change in (dict(buy_price=11), dict(buy_date="2024-01-03")):
            with self.subTest(change):
                self.clear()
                item = self.skin(amount=4, buy_date="2024-01-02")
                trade = self.sell("skin", item, 1)
                self.edit("skin", item, **original | change)
                r = self.undo(trade)
                self.assertEqual((r["result"], r["message"]), (
                    "separate", "Venta deshecha: la compra de Caja se había editado; 1 u. añadidas como compra aparte."))
                self.assertEqual([(x.amount, x.buy_price, x.buy_date) for x in self.lots("skin")],
                                 [tuple((original | change).values()), (1, 10, "2024-01-02")])

    def test_req04_cada_condicion_cuenta(self):
        bought = {
            "crypto": dict(amount=4, paid_price_eur=90, buy_fx_estimated=False, buy_date="2024-01-02"),
            "skin": dict(amount=4, wear="Field-Tested", float_value=0.1, buy_date="2024-01-02"),
        }
        changes = {
            "crypto": dict(coin_id="ethereum", symbol="ETH", buy_price=101, paid_price_eur=91, buy_fx_rate=0.8,
                           buy_fx_estimated=True, buy_date="2024-01-03"),
            "skin": dict(market_hash_name="Otra", wear="Minimal Wear", float_value=0.2, buy_price=11, buy_date="2024-01-03"),
        }
        for tipo, model in self.MODELS.items():
            for field, value in changes[tipo].items():
                with self.subTest(tipo=tipo, field=field):
                    self.clear()
                    item = getattr(self, tipo)(**bought[tipo])
                    original = self.conditions(tipo, self.get(model, item))
                    trade = self.sell(tipo, item, 1)
                    with SessionLocal.begin() as s:
                        setattr(s.get(model, item), field, value)
                    [edited] = self.rows(model)
                    self.assertEqual(self.undo(trade)["result"], "separate")
                    self.assertEqual(self.rows(model)[0], edited)
                    [_, separate] = self.lots(tipo)
                    self.assertEqual((separate.amount, self.conditions(tipo, separate)), (1, original))

    def test_req04_si_la_compra_se_borro_vuelve_solo_lo_vendido(self):
        item = self.skin(amount=4)
        trade = self.sell("skin", item, 1)
        self.client.delete(f"/api/inversiones/skin/{item}")
        self.assertEqual(self.undo(trade)["message"], "Venta deshecha: compra de Caja creada de nuevo, con 1 u.")
        self.assertEqual(self.amounts(), [(1, 0)])

    def test_req04_quitar_un_float_de_cero_es_editar(self):
        for start, change, result in ((dict(float_value=0.0), dict(float_value=None), "separate"),
                                      (dict(wear=""), dict(wear=None), "merged")):
            item = self.skin(amount=2, **start)
            trade = self.sell("skin", item, 1)
            self.edit("skin", item, amount=1, buy_price=10, **change)
            self.assertEqual(self.undo(trade)["result"], result)

    def test_req05_cambiar_unidades_o_comision_no_es_editar(self):
        # El formulario devuelve el precio de las skins con 10 decimales
        for price in (10, 1 / 30):
            with self.subTest(price):
                self.clear()
                item = self.skin(amount=4, buy_price=price)
                trade = self.sell("skin", item, 1)
                shown = self.portfolio()["skins"][0]["buy_price_eur"]
                self.edit("skin", item, amount=5, buy_price=shown, fee_eur=3)
                self.assertEqual(self.undo(trade)["result"], "merged")
                self.assertEqual(self.amounts(), [(6, 3)])

    def test_req06_nunca_se_suma_a_otra_compra(self):
        for name in ("Otra", "Caja"):
            with self.subTest(name):
                self.clear()
                item = self.skin(amount=2)
                trade = self.sell("skin", item, 2)
                self.assertEqual(self.skin(market_hash_name=name, amount=5), item)
                self.assertEqual(self.undo(trade)["result"], "recreated")
                self.assertEqual([(x.market_hash_name, x.amount) for x in self.lots("skin")], [(name, 5), ("Caja", 2)])

    def test_req06_ni_tras_reemplazar_la_cartera(self):
        item = self.skin(amount=4)
        trade = self.sell("skin", item, 1)
        importar_datos.replace_positions([dict(market_hash_name="Caja", amount=3, buy_price=10)], [])
        self.assertEqual(self.lots("skin")[0].id, item)
        self.assertEqual(self.undo(trade)["result"], "recreated")
        self.assertEqual(self.amounts(), [(3, 0), (1, 0)])

    def test_req07_en_cualquier_orden_queda_una_compra(self):
        cases = (
            ("crypto", dict(amount=0.3, fee_eur=0.7), (0.1, 0.1, 0.1)),
            ("crypto", dict(amount=10_000_000, buy_price=0.00001, fee_eur=3.3),
             (1234567.891234, 5000000.123456, 3765431.98531)),
            ("skin", dict(amount=5, fee_eur=1), (2, 2, 1)),
        )
        orders = itertools.permutations(range(3))
        for (tipo, values, parts), order, sell_again in itertools.product(cases, orders, (False, True)):
            with self.subTest(parts=parts, order=order, sell_again=sell_again):
                self.clear()
                item = getattr(self, tipo)(**values)
                [before] = self.lots(tipo)
                sales = [self.sell(tipo, item, part) for part in parts]
                self.assertEqual(self.lots(tipo), [])
                for n in order:
                    lot = self.undo(sales[n])["id"]
                    if sell_again:
                        self.undo(self.sell(tipo, lot, parts[n]))
                [after] = self.lots(tipo)
                self.assertEqual(self.conditions(tipo, after), self.conditions(tipo, before))
                self.assertTrue(math.isclose(after.amount, before.amount, rel_tol=1e-9))
                self.assertAlmostEqual(after.fee_eur, before.fee_eur, delta=0.0001)
                self.assertIs(type(after.amount), type(before.amount))  # REQ-09: skins, enteras

    def test_req07_compra_sin_cambio_guardado(self):
        def restart():
            ps.backfill_buy_fx_rates()

        def restore():
            self.assertEqual(self.restore(self.backup()).status_code, 200)

        for fill_rate, order in itertools.product((restart, restore), (None, (0, 1), (1, 0))):
            with self.subTest(fill_rate=fill_rate.__name__, order=order):
                self.clear()
                item = self.crypto(amount=4, buy_fx_rate=None)
                sales = [self.sell("crypto", item, 1)]
                fill_rate()
                if order is None:
                    self.assertIn("de vuelta en su compra", self.undo(sales[0])["message"])
                else:
                    sales.append(self.sell("crypto", item, 3))
                    for n in order:
                        self.undo(sales[n])
                [lot] = self.lots("crypto")
                self.assertEqual((lot.amount, lot.buy_fx_rate, lot.buy_fx_estimated), (4, 0.9, True))

    def test_req08_vuelve_el_resto_que_se_descarta_al_vender(self):
        self.undo(self.sell("crypto", self.crypto(fee_eur=5), 0.999999995))
        [lot] = self.lots("crypto")
        self.assertAlmostEqual(lot.amount, 1, delta=1e-12)
        self.assertEqual(lot.fee_eur, 5)

    def test_req09_las_skins_vuelven_enteras(self):
        item = self.skin(amount=3)
        for amount in (1, 3):  # sumada y recreada
            self.undo(self.sell("skin", item, amount))
            with database.engine.connect() as c:
                stored = c.execute(database.text("select amount, typeof(amount) from skin_investments")).all()
            self.assertEqual(stored, [(3, "integer")])
            self.assertIs(type(self.portfolio()["skins"][0]["amount"]), int)
            item = self.lots("skin")[0].id

    def test_req10_un_fallo_no_deja_nada_a_medias(self):
        def fail(session):
            raise RuntimeError("corte")

        for amount in (1, 2):
            trade = self.sell("skin", self.skin(amount=2, fee_eur=1), amount)
            before = self.rows(*MODELS)
            event.listen(SessionLocal, "before_commit", fail)
            try:
                with self.assertRaisesRegex(RuntimeError, "corte"):
                    self.post_undo(trade)
            finally:
                event.remove(SessionLocal, "before_commit", fail)
            self.assertEqual(self.rows(*MODELS), before)
            self.undo(trade)  # y la base no queda bloqueada

    def test_req11_una_venta_sin_datos_no_se_deshace(self):
        self.skin(amount=3)
        self.old_trade()
        [trade] = self.trades()
        self.assertFalse(trade["can_undo"])
        before = self.rows(*MODELS)
        r = self.post_undo(trade)
        self.assertEqual((r.status_code, r.json()["detail"]), (409, (
            "Esta venta se registró antes de que la app pudiera deshacerlas. "
            "Si fue un error, añade las unidades a mano y borra la venta del historial.")))
        self.assertEqual(self.rows(*MODELS), before)
        self.assertEqual(self.forget(trade).status_code, 200)
        self.assertEqual(self.trades(), [])

    def test_req12_borrar_del_historial_no_toca_la_cartera(self):
        item = self.skin(amount=4)
        for delete in (self.forget, lambda trade: self.client.delete(f"/api/realized-trades/{trade['id']}")):
            trade = self.sell("skin", item, 1)
            before = self.rows(SkinInvestment)
            r = delete(trade)
            self.assertEqual((r.status_code, r.json()), (200, {"status": "deleted", "id": trade["id"]}))
            self.assertEqual((self.trades(), self.rows(SkinInvestment)), ([], before))

    # ---------------------------------------------------------- precios, snapshots y alertas

    PRICED = dict(coingecko_id="bitcoin", last_price_usd=200, last_price_eur=180, price_changes_json='{"1d": 1}')

    def test_req13_recreada_sin_red_se_valora_a_su_coste(self):
        old = datetime.utcnow() - timedelta(days=3)
        self.undo(self.sell("crypto", self.crypto(**self.PRICED, prices_updated_at=old, fee_eur=5), 1))
        c = self.portfolio()["cryptos"][0]
        fields = ("total_value_eur", "pnl_eur", "current_price_eur", "prices_updated_at", "price_stale")
        self.assertEqual([c[field] for field in fields], [95, 0, 0, None, False])

    def test_req13_recreada_consulta_solo_su_precio(self):
        trade = self.sell("crypto", self.crypto(**self.PRICED), 1)
        self.crypto(coin_id="ethereum", symbol="ETH")
        self.net.coins = {"bitcoin": {"usd": 300, "eur": 270}}
        started = datetime.utcnow()
        with mock.patch.object(ps.api_client, "get_crypto_prices", wraps=ps.api_client.get_crypto_prices) as fetch:
            item = self.undo(trade)["id"]
        fetch.assert_called_once_with(["bitcoin"])
        c = self.get(CryptoInvestment, item)
        self.assertEqual(c.last_price_eur, 270)
        self.assertGreaterEqual(c.prices_updated_at, started)

    def test_req13_al_sumarse_no_cambian_los_precios(self):
        updated = datetime.utcnow() - timedelta(minutes=5)
        item = self.crypto(**self.PRICED, amount=2, prices_updated_at=updated)
        self.undo(self.sell("crypto", item, 1))
        c = self.get(CryptoInvestment, item)
        self.assertEqual((c.amount, c.last_price_eur, c.prices_updated_at), (2, 180, updated))
        self.assertEqual(self.net.urls, [])

    def test_req14_conserva_el_identificador_verificado(self):
        for coins in (None, {}):  # sin red, y con una respuesta sin esa moneda
            self.net.coins = coins
            item = self.crypto(coin_id="mia", symbol="MIA", coingecko_id="moneda-verificada")
            before = self.portfolio()["cryptos"][0]["asset_key"]
            self.undo(self.sell("crypto", item, 1))
            after = self.portfolio()["cryptos"][0]["asset_key"]
            self.assertEqual((before, after), ("moneda-verificada", "moneda-verificada"))
            self.clear()

    def test_req15_solo_se_recalcula_el_snapshot_de_hoy(self):
        S = PortfolioSnapshot

        def snapshots():
            with SessionLocal() as s:
                return s.query(S.date, S.total_value_eur, S.total_invested_eur, S.realized_pnl_eur,
                               S.min_value_eur, S.max_value_eur).order_by(S.date).all()

        today = f"{datetime.utcnow():%Y-%m-%d}"
        self.add(S, date="2024-01-02", total_value_eur=7, min_value_eur=6, max_value_eur=8, total_invested_eur=5,
                 crypto_value_eur=7, skins_value_eur=0, realized_pnl_eur=3)
        past = snapshots()
        for amount in (1, 2):  # sumada y recreada
            item = self.skin(amount=2, last_steam_price=15, prices_updated_at=datetime.utcnow())
            ps.record_daily_snapshot()
            trade = self.sell("skin", item, amount)
            ps.record_daily_snapshot()
            self.assertEqual(snapshots()[1][1:4], (30 - 15 * amount, 20 - 10 * amount, 10 * amount))
            self.undo(trade)
            self.portfolio()
            value = 30 if amount == 1 else 20  # recreada y sin red, vale su coste
            self.assertEqual(snapshots(), [*past, (today, value, 20, 0, 30 - 15 * amount, 30)])
            self.clear()

    def test_req16_no_toca_las_alertas_ni_el_historico(self):
        item = self.crypto(**self.PRICED, prices_updated_at=datetime.utcnow())
        ps.seed_price_history()
        body = {"asset_type": "crypto", "asset_key": "bitcoin", "target_eur": 500}
        self.assertEqual(self.client.post("/api/alertas", json=body).status_code, 201)
        self.add(AlertEvent, kind="move", asset_type="crypto", asset_key="bitcoin", asset_name="BTC", direction="up",
                 price_eur=180)
        before = self.rows(PriceAlert, AlertEvent, PriceHistory)
        self.assertEqual(len(before), 3)
        trade = self.sell("crypto", item, 1)
        with mock.patch("routers.investments.start_refresh") as refresh:
            item = self.undo(trade)["id"]
        refresh.assert_called_once_with("crypto", ids=[item], force=True)
        self.assertEqual(self.rows(PriceAlert, AlertEvent, PriceHistory), before)

        def alert_price():
            return self.client.get("/api/alertas").json()["alerts"][0]["price_eur"]

        self.assertIsNone(alert_price())
        self.net.coins = {"bitcoin": {"usd": 300, "eur": 270}}
        ps.refresh_crypto_prices(ids=[item], force=True)
        self.assertEqual(alert_price(), 270)

    # ---------------------------------------------------------- concurrencia

    def at_once(self, *requests):
        """Lanza las peticiones a la vez y devuelve sus códigos, ordenados."""
        barrier, codes = threading.Barrier(len(requests)), [0] * len(requests)

        def run(n):
            barrier.wait()
            try:
                codes[n] = requests[n]().status_code
            except Exception:  # un error 500 llega como excepción
                codes[n] = 500

        threads = [threading.Thread(target=run, args=(n,)) for n in range(len(requests))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.wait_idle()
        return sorted(codes)

    def total(self, tipo):
        return sum(x.amount for x in self.lots(tipo)) + sum(t["amount_sold"] for t in self.trades())

    def test_tim01_una_venta_se_deshace_una_sola_vez(self):
        for tipo, sold in itertools.product(("crypto", "skin"), (1, 4)):  # sumada y recreada
            with self.subTest(tipo=tipo, sold=sold):
                for _ in range(self.REPEATS):
                    self.clear()
                    trade = self.sell(tipo, getattr(self, tipo)(amount=4), sold)
                    self.assertEqual(self.at_once(*[lambda: self.post_undo(trade)] * 2), [200, 404])
                    self.assertEqual((self.amounts(tipo), self.trades()), ([(4, 0)], []))

    def test_tim01_deshacer_y_borrar_a_la_vez(self):
        for _ in range(self.REPEATS):
            self.clear()
            trade = self.sell("skin", self.skin(amount=4), 1)
            codes = {}

            def undo():
                codes["undo"] = self.post_undo(trade)
                return codes["undo"]

            self.assertEqual(self.at_once(undo, lambda: self.forget(trade)), [200, 404])
            left = 4 if codes["undo"].status_code == 200 else 3
            self.assertEqual((self.amounts(), self.trades()), ([(left, 0)], []))

    def test_tim02_no_confunde_una_venta_con_otra_del_mismo_id(self):
        same = dict(sold_on="2024-02-01")  # misma hora: solo las distingue su identificador
        others = (same, same | dict(sell_price=21), same | dict(amount=2))
        for tipo, other in itertools.product(("crypto", "skin"), others):
            with self.subTest(tipo=tipo, other=other):
                self.clear()
                item = getattr(self, tipo)(amount=4)
                seen = self.sell(tipo, item, 1, **same)
                self.undo(seen)
                current = self.sell(tipo, item, **dict(amount=1) | other)
                self.assertEqual(current["id"], seen["id"])
                before = self.rows(*MODELS)
                self.assertEqual([self.post_undo(seen).status_code, self.forget(seen).status_code], [409, 409])
                self.assertEqual(self.rows(*MODELS), before)

    def test_tim02_protege_tambien_las_ventas_antiguas(self):
        item = self.old_trade()
        [seen] = self.trades()
        self.forget(seen)
        self.assertEqual(self.old_trade(), item)
        self.assertEqual(self.forget(seen).status_code, 409)
        self.assertEqual(len(self.trades()), 1)

    def test_tim02_la_referencia_de_una_venta_antigua_es_una_huella_estable(self):
        self.old_trade()
        [trade] = self.trades()
        # Viaja en la URL al borrar, que el servidor escribe en su registro: sin datos legibles
        self.assertRegex(trade["sale_ref"], r"^[0-9a-f]{32}$")
        database.engine.dispose()
        self.assertEqual(self.trades(), [trade])
        self.assertEqual(self.restore(self.backup()).status_code, 200)
        self.assertEqual(self.trades(), [trade])
        self.assertEqual(self.forget(trade).status_code, 200)

    def test_tim03_deshacer_y_vender_a_la_vez(self):
        for tipo in ("crypto", "skin"):
            pairs = {
                "deshacer y vender": lambda item, a, b: (lambda: self.post_undo(a),
                                                         lambda: self.post_sale(tipo, item, 1)),
                "deshacer dos": lambda item, a, b: (lambda: self.post_undo(a), lambda: self.post_undo(b)),
                "vender dos": lambda item, a, b: [lambda: self.post_sale(tipo, item, 1)] * 2,
            }
            for name, pair in pairs.items():
                with self.subTest(tipo=tipo, pair=name):
                    for _ in range(self.REPEATS):
                        self.clear()
                        item = getattr(self, tipo)(amount=6)
                        requests = pair(item, self.sell(tipo, item, 1), self.sell(tipo, item, 1))
                        self.assertEqual(self.at_once(*requests), [200, 200])
                        self.assertEqual((len(self.lots(tipo)), self.total(tipo)), (1, 6))

    def test_tim03_dos_ventas_a_la_vez_no_venden_de_mas(self):
        cases = ((1, [200, 200], 2), (3, [200, 400], 1))
        for tipo, (sold, codes, left) in itertools.product(("crypto", "skin"), cases):
            with self.subTest(tipo=tipo, sold=sold):
                for _ in range(self.REPEATS):
                    self.clear()
                    item = getattr(self, tipo)(amount=4)
                    self.assertEqual(self.at_once(*[lambda: self.post_sale(tipo, item, sold)] * 2), codes)
                    self.assertEqual((self.amounts(tipo), self.total(tipo)), ([(left, 0)], 4))

    def undo_while_waiting(self, target, name, result, slow, trade):
        """Deshace la venta mientras slow() espera la respuesta de target.name."""
        waiting, answer = threading.Event(), threading.Event()

        def fetch(*args):
            waiting.set()
            answer.wait(10)
            return result

        with mock.patch.object(target, name, fetch):
            thread = threading.Thread(target=slow)
            thread.start()
            try:
                self.assertTrue(waiting.wait(5))
                started = time.monotonic()
                r = self.post_undo(trade)
                elapsed = time.monotonic() - started
            finally:
                answer.set()
                thread.join()
        self.wait_idle()
        self.assertEqual(r.status_code, 200)
        self.assertLess(elapsed, 2)

    def test_tim04_no_espera_a_la_consulta_de_precios(self):
        item = self.crypto(coin_id="bitcoin", amount=4)
        trade = self.sell("crypto", item, 1)
        prices = {"bitcoin": {"usd": 300, "eur": 270, "change_24h": 0}}, True
        self.undo_while_waiting(ps.api_client, "get_crypto_prices", prices,
                                lambda: ps.refresh_crypto_prices(force=True), trade)
        c = self.get(CryptoInvestment, item)
        self.assertEqual((c.amount, c.last_price_eur), (4, 270))

    def test_tim04_no_espera_a_una_venta_que_consulta_el_cambio(self):
        item = self.crypto(amount=2)
        trade = self.sell("skin", self.skin(amount=3), 1)
        self.undo_while_waiting(investments, "get_usd_to_eur_rate", 0.9,
                                lambda: self.post_sale("crypto", item, 1), trade)
        self.assertEqual((self.amounts(), self.amounts("crypto")), ([(3, 0)], [(1, 0)]))

    def test_tim04_no_toma_el_precio_de_otro_activo(self):
        trade = self.sell("crypto", self.crypto(), 1)
        other = self.crypto(coin_id="ethereum", symbol="ETH")

        def fetch(ids):
            self.client.delete(f"/api/inversiones/crypto/{other}")
            with mock.patch("routers.investments.start_refresh"):
                self.assertEqual(self.post_undo(trade).json()["id"], other)
            return {"ethereum": {"usd": 5, "eur": 4, "change_24h": 0}}, True

        with mock.patch.object(ps.api_client, "get_crypto_prices", fetch):
            ps.refresh_crypto_prices(force=True)
        c = self.get(CryptoInvestment, other)
        self.assertEqual((c.symbol, c.last_price_eur), ("BTC", None))

    # ---------------------------------------------------------- API y copia JSON

    def test_if01_errores_y_acceso(self):
        trade = self.sell("skin", self.skin(amount=1234), 1234)
        url, body = f"/api/realized-trades/{trade['id']}/deshacer", {"sale_ref": trade["sale_ref"]}
        self.assertEqual(self.client.post(url, json={}).status_code, 422)
        with mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": "clave"}):
            remote = TestClient(main.app, base_url="http://192.168.1.10:8000", client=("192.168.1.50", 5000))
            self.assertEqual(remote.post(url, json=body).status_code, 401)
        self.assertEqual(self.client.post(url, json=body, headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.trades(), [trade])
        self.undo(trade)
        r = self.post_undo(trade)
        self.assertEqual((r.status_code, r.json()["detail"]), (
            404, f"Operación con ID {trade['id']} no encontrada. Puede que ya se haya deshecho o borrado."))

    def test_if01_el_mensaje_escribe_las_unidades_en_espanol(self):
        for amount, text in ((1234567.5, "1.234.567,5"), (0.00012345, "0,00012345"), (100, "100")):
            item = self.crypto(amount=amount * 2)
            self.assertEqual(self.undo(self.sell("crypto", item, amount))["message"],
                             f"Venta deshecha: {text} u. de BTC, de vuelta en su compra.")

    def sell_some(self):
        """Dos compras con todos sus datos y varias ventas, una de ellas total."""
        coin = self.crypto(amount=1 / 3, buy_price=100 / 7, paid_price_eur=90 / 7, buy_date="2024-01-02", fee_eur=0.1,
                           buy_fx_estimated=False, coingecko_id="bitcoin")
        skin = self.skin(amount=4, fee_eur=8, wear="Field-Tested", float_value=0.1234567890123456)
        self.sell("crypto", coin, 0.1)
        self.sell("crypto", coin, self.lots("crypto")[0].amount)
        self.sell("skin", skin, 1)

    def test_if05_la_copia_conserva_los_datos_para_deshacer(self):
        self.sell_some()
        self.sell("crypto", self.crypto(amount=2, buy_fx_rate=None), 1)
        before = self.backup()
        self.assertEqual(self.restore(before).status_code, 200)
        after = self.backup()
        for old, new in zip(before["crypto_investments"], after["crypto_investments"], strict=True):
            self.assertEqual((new.pop("buy_fx_rate"), new.pop("buy_fx_estimated")), (0.9, True))
            self.assertEqual((old.pop("buy_fx_rate"), old.pop("buy_fx_estimated")), (None, None))
        for key in ("crypto_investments", "skin_investments", "realized_trades"):
            self.assertTrue(before[key])
            self.assertEqual(before[key], after[key])
        for trade in self.trades():
            self.undo(trade)
        self.assertEqual(self.amounts(), [(4, 8)])
        self.assertEqual([x.amount for x in self.lots("crypto")], [2, 1 / 3])

    def test_if05_la_copia_es_de_un_solo_instante(self):
        item = self.skin(amount=4)
        sale = threading.Thread(target=self.post_sale, args=("skin", item, 1))

        def sell_meanwhile(conn, cursor, statement, *args):
            # Las compras ya se han leído y las ventas todavía no
            if "FROM realized_trades" in statement and sale.ident is None:
                sale.start()
                sale.join(0.5)  # si la copia retiene la base, la venta termina después

        event.listen(database.engine, "before_cursor_execute", sell_meanwhile)
        try:
            copy = self.backup()
        finally:
            event.remove(database.engine, "before_cursor_execute", sell_meanwhile)
        sale.join()
        self.assertEqual(([s["amount"] for s in copy["skin_investments"]], copy["realized_trades"]), ([4], []))
        self.assertEqual((self.amounts(), len(self.trades())), ([(3, 0)], 1))

    def test_if06_una_copia_antigua_se_restaura(self):
        self.sell_some()
        old = self.backup()
        for row in old["crypto_investments"] + old["skin_investments"]:
            del row["lot_uid"]
        for row in old["realized_trades"]:
            del row["undo"]
        self.assertEqual(self.restore(old).status_code, 200)
        self.assertEqual([t["can_undo"] for t in self.trades()], [False] * 3)

    def edited_copy(self, tipo, remove=(), **change):
        copy = self.backup()
        undo = next(t for t in copy["realized_trades"] if t["asset_type"] == tipo)["undo"]
        undo.update(change)
        for field in remove:
            del undo[field]
        return copy

    def test_if07_datos_no_validos_rechazan_la_copia_entera(self):
        self.sell_some()
        before = self.rows(*MODELS)
        nan, inf = float("nan"), float("inf")
        for tipo, change in (
            *(("crypto", dict(amount=x)) for x in (0, -1, nan, inf)),
            *(("skin", dict(amount=x)) for x in (0, -1, 1.5, nan, inf)),
            *((tipo, dict(buy_price=x)) for tipo in ("crypto", "skin") for x in (-1, nan, inf)),
            *(("crypto", dict(buy_fx_rate=x)) for x in (0, -1, nan, inf)),
            *((tipo, dict(buy_date="ayer")) for tipo in ("crypto", "skin")),
            *(("crypto", dict(remove=[x])) for x in ("amount", "buy_price", "coin_id", "symbol")),
            *(("skin", dict(remove=[x])) for x in ("amount", "buy_price", "market_hash_name")),
        ):
            with self.subTest(tipo=tipo, change=change):
                r = self.restore(self.edited_copy(tipo, **change))
                self.assertEqual(r.status_code, 422)
                self.assertIsInstance(r.json()["detail"][0]["msg"], str)
        mixed = self.backup()
        for row in mixed["realized_trades"]:
            row["asset_type"] = "crypto" if row["asset_type"] == "skin" else "skin"
        self.assertEqual(self.restore(mixed).status_code, 422)
        self.assertEqual(self.rows(*MODELS), before)

    def test_if07_los_datos_opcionales_pueden_faltar(self):
        common = ("buy_date", "fee_eur", "lot_uid", "sale_uid")
        for tipo, fields in (("crypto", (*common, "buy_fx_rate", "buy_fx_estimated", "paid_price_eur", "coingecko_id")),
                             ("skin", (*common, "wear", "float_value"))):
            for change in (dict(remove=fields), dict.fromkeys(fields)):
                with self.subTest(tipo=tipo, change=change):
                    self.clear()
                    self.sell(tipo, getattr(self, tipo)(amount=2), 2)
                    other = getattr(self, tipo)(amount=7)  # sin ventas: tampoco tiene vínculo
                    self.assertEqual(self.restore(self.edited_copy(tipo, **change)).status_code, 200)
                    self.assertEqual(self.undo(self.trades()[0])["result"], "recreated")
                    self.assertEqual([x.amount for x in self.lots(tipo)], [7, 2])
                    self.assertEqual(self.lots(tipo)[0].id, other)

    def test_if07_un_numero_no_finito_en_cualquier_peticion_da_422(self):
        for value in ("NaN", "1e999"):
            r = self.client.post("/api/inversiones", headers={"Content-Type": "application/json"},
                                 content=f'{{"tipo": "skin", "market_hash_name": "Caja", "amount": 1, "buy_price": {value}}}')
            self.assertEqual((r.status_code, r.json()["detail"][0]["loc"]), (422, ["body", "buy_price"]))


class DailyBackupTests(AppTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "backups"
        patch = mock.patch.object(database, "BACKUP_DIR", self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def names(self, reason="diaria"):
        return sorted(p.name for p in self.folder.glob(f"*_{reason}.db"))

    def old(self, day, reason="diaria"):
        self.folder.mkdir(exist_ok=True)
        (self.folder / f"inversiones_{day}_090000_000000_{reason}.db").touch()

    def test_una_copia_al_dia_con_los_datos(self):
        self.skin(market_hash_name="Copiada")
        self.old("20200101")
        database.daily_backup()
        database.daily_backup()
        self.assertEqual(len(self.names()), 2)
        con = sqlite3.connect(self.folder / self.names()[-1])
        self.assertEqual(con.execute("select market_hash_name from skin_investments").fetchall(), [("Copiada",)])
        con.close()

    def test_conserva_las_ultimas_y_no_toca_las_demas(self):
        for day in range(1, 32):
            self.old(f"202001{day:02}")
        self.old("20190101", "pre_migracion")
        database.daily_backup()
        self.assertEqual(len(self.names()), 30)
        self.assertEqual(self.names()[0][:20], "inversiones_20200103")
        self.assertEqual(len(self.names("pre_migracion")), 1)

    def test_no_borra_ni_lee_archivos_que_no_ha_creado_la_app(self):
        for day in range(1, 31):
            self.old(f"202001{day:02}")
        for name in ("inversiones_20190101_archivo_diaria.db", "inversiones_manual_diaria.db"):
            (self.folder / name).touch()
        database.daily_backup()
        self.assertEqual(len(self.names()), 32)
        self.assertTrue((self.folder / "inversiones_20190101_archivo_diaria.db").exists())
        self.assertIsNotNone(self.portfolio()["last_backup_at"])

    def test_reintenta_borrar_las_antiguas_aunque_ya_este_la_de_hoy(self):
        for day in range(1, 31):
            self.old(f"202001{day:02}")
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("en uso")):
            database.daily_backup()
        self.assertEqual(len(self.names()), 31)
        database.daily_backup()
        self.assertEqual(len(self.names()), 30)

    def test_una_copia_fallida_no_cuenta_ni_detiene_la_app(self):
        self.old("20200101")
        broken = Path(_tmp.name) / "rota.db"
        broken.write_text("esto no es una base de datos" * 100, encoding="utf-8")
        with mock.patch.object(database, "DB_PATH", broken):
            database.daily_backup()
        self.assertEqual([p.name for p in self.folder.iterdir()], ["inversiones_20200101_090000_000000_diaria.db"])

    def test_la_app_dice_cuando_se_hizo_la_ultima(self):
        self.assertIsNone(self.portfolio()["last_backup_at"])
        database.daily_backup()
        saved = datetime.fromisoformat(self.portfolio()["last_backup_at"])
        self.assertLess(abs(time.time() - saved.timestamp()), 60)


def day_ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).date()


def epoch(day):
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())


class PriceSeriesTests(AppTestCase):
    """Histórico de precios de la ficha de un activo."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        for p in (
            mock.patch.object(price_series, "CACHE_DIR", Path(folder.name) / "cache"),
            # Un dólar vale 0,5 EUR hasta hace 100 días y 0,8 desde entonces
            mock.patch.object(price_series, "get_usd_to_eur_rates_on", lambda days: {
                d: 0.5 if d < day_ago(100).isoformat() else 0.8 for d in days}),
        ):
            p.start()
            self.addCleanup(p.stop)

    def coin(self, symbol="BTC", cg_id="bitcoin", price_usd=100, **values):
        base = dict(symbol=symbol, coin_id=cg_id, coingecko_id=cg_id, last_price_usd=price_usd,
                    last_price_eur=price_usd * 0.8, prices_updated_at=datetime.utcnow(),
                    price_changes_json="{}")
        return self.crypto(**{**base, **values})

    def binance(self, **pairs):
        """pairs: {par: (días desde el primer precio, precio)}; cotiza hasta hoy o hasta `end` días atrás."""
        def reply(url, params):
            if params["symbol"] not in pairs:
                return None
            first, price, end = (*pairs[params["symbol"]], 0)[:3]
            start = params["startTime"] // 1000
            days = [day_ago(n) for n in range(first, end - 1, -1) if epoch(day_ago(n)) >= start]
            return [[epoch(d) * 1000, "0", "0", "0", str(price)] for d in days[:1000]]
        self.net.series["Binance"] = reply

    def kucoin(self, **pairs):
        def reply(url, params):
            if params["symbol"] not in {p.replace("_", "-") for p in pairs}:
                return {"code": "400100", "msg": "Unsupported trading pair."}
            first, price = pairs[params["symbol"].replace("-", "_")]
            days = [day_ago(n) for n in range(0, first + 1)]
            return {"code": "200000", "data": [
                [str(epoch(d)), "0", str(price)] for d in days if params["startAt"] <= epoch(d) <= params["endAt"]]}
        self.net.series["KuCoin"] = reply

    def series(self, key="bitcoin", asset_type="crypto"):
        r = self.client.get("/api/historico", params={"asset_type": asset_type, "asset_key": key})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def requests(self, source):
        return sum(s == source for s, _ in self.net.urls)

    def test_criptomoneda_en_euros_con_el_cambio_de_cada_dia(self):
        self.coin()
        self.binance(BTCUSDT=(3000, 100))
        data = self.series()
        points = dict(data["points"])
        self.assertEqual(points[day_ago(0).isoformat()], 80)
        self.assertEqual(points[day_ago(200).isoformat()], 50)
        self.assertEqual(data["sources"], ["binance"])
        self.assertEqual(data["points"], sorted(data["points"]))
        # Sin compras más antiguas basta con un año
        self.assertEqual(data["points"][0][0], day_ago(365).isoformat())

    def test_empieza_un_mes_antes_de_la_primera_compra(self):
        self.coin(buy_date=day_ago(1500).isoformat())
        self.coin(buy_date=day_ago(20).isoformat())
        self.binance(BTCUSDT=(3000, 100))
        points = self.series()["points"]
        self.assertEqual(points[0][0], day_ago(1530).isoformat())
        self.assertEqual(len(points), 1531)  # más de una página

    def test_moneda_que_cambio_de_nombre(self):
        self.coin("SONIC", "sonic-3", 1, buy_date=day_ago(900).isoformat())
        self.binance(SUSDT=(300, 1), FTMUSDT=(2000, 2, 290))
        points = dict(self.series("sonic-3")["points"])
        self.assertEqual(points[day_ago(301).isoformat()], 1)  # 2 USD a 0,5
        self.assertEqual(points[day_ago(295).isoformat()], 0.5)  # manda el nombre actual
        self.assertEqual(min(points), day_ago(930).isoformat())

    def test_descarta_otra_moneda_con_el_mismo_simbolo(self):
        self.coin(price_usd=100)
        self.binance(BTCUSDT=(3000, 7))
        self.net.series["CoinGecko Chart"] = lambda url, params: {
            "prices": [[epoch(day_ago(n)) * 1000, 60] for n in range(365, -1, -1)]}
        data = self.series()
        self.assertEqual({p for _, p in data["points"]}, {60})
        self.assertEqual(data["sources"], ["coingecko"])

    def test_descarta_un_par_que_dejo_de_cotizar(self):
        self.coin()
        self.binance(BTCUSDT=(3000, 100, 60))
        self.kucoin(BTC_USDT=(3000, 101))
        self.assertEqual(self.series()["sources"], ["kucoin"])

    def test_completa_los_dias_que_faltan_con_otra_fuente(self):
        self.coin(buy_date=day_ago(1800).isoformat())
        self.binance(BTCUSDT=(50, 100))
        self.kucoin(BTC_USDT=(3000, 110))
        data = self.series()
        points = dict(data["points"])
        self.assertEqual(points[day_ago(50).isoformat()], 80)
        self.assertEqual(points[day_ago(51).isoformat()], 88)
        self.assertEqual(len(points), 1831)
        self.assertEqual(data["sources"], ["binance", "kucoin"])

    def test_skin_con_las_ventas_de_csfloat(self):
        self.skin(market_hash_name="AK-47 | Redline", wear="Field-Tested")
        self.net.series["CSFloat Ventas"] = lambda url, params: [
            {"count": 3, "day": f"{day_ago(1)}T00:00:00Z", "avg_price": 250},
            {"count": 1, "day": f"{day_ago(900)}T00:00:00Z", "avg_price": 100.0},
        ]
        data = self.series("AK-47 | Redline (Field-Tested)", "skin")
        self.assertEqual(data["points"], [[day_ago(900).isoformat(), 0.5], [day_ago(1).isoformat(), 2.0]])
        self.assertEqual(data["sources"], ["csfloat"])
        self.assertIn("AK-47%20%7C%20Redline%20%28Field-Tested%29", self.net.urls[-1][1])

    def test_skin_descarta_ventas_atipicas_pero_no_un_cambio_de_precio(self):
        self.skin(market_hash_name="AK-47 | Redline", wear="Field-Tested")
        cents = {n: 200 for n in range(60, 30, -1)} | {n: 900 for n in range(30, 0, -1)}  # sube y se mantiene
        cents |= {45: 40000, 44: 9000, 20: 10}  # unidades con pegatinas o float raros, y un error
        self.net.series["CSFloat Ventas"] = lambda url, params: [
            {"count": 1, "day": f"{day_ago(n)}T00:00:00Z", "avg_price": c} for n, c in cents.items()]
        days = {day for day, _ in self.series("AK-47 | Redline (Field-Tested)", "skin")["points"]}
        self.assertEqual({day_ago(n).isoformat() for n in cents} - days,
                         {day_ago(n).isoformat() for n in (45, 44, 20)})

    def test_no_repite_la_descarga_y_la_conserva_si_la_fuente_falla(self):
        self.coin()
        self.binance(BTCUSDT=(3000, 100))
        first = self.series()
        self.assertEqual(self.series(), first)
        self.assertEqual(self.requests("Binance"), 1)
        self.net.series.clear()
        with mock.patch.object(price_series, "CACHE_SECONDS", 0):
            self.assertEqual(self.series()["points"], first["points"])
        self.assertGreater(self.requests("Binance"), 1)

    def test_un_historico_incompleto_se_reintenta_antes(self):
        self.coin(buy_date=day_ago(900).isoformat())
        self.net.series["CoinGecko Chart"] = lambda url, params: {
            "prices": [[epoch(day_ago(n)) * 1000, 80] for n in range(365, -1, -1)]}
        self.assertEqual(self.series()["sources"], ["coingecko"])  # los exchanges no responden
        self.binance(BTCUSDT=(3000, 100))
        self.assertEqual(self.series()["points"][0][0], day_ago(365).isoformat())
        with mock.patch.object(price_series, "RETRY_SECONDS", 0):
            self.assertEqual(self.series()["points"][0][0], day_ago(930).isoformat())

    def test_vuelve_a_descargar_si_se_anade_una_compra_mas_antigua(self):
        self.coin()
        self.binance(BTCUSDT=(3000, 100))
        self.series()
        self.coin(buy_date=day_ago(700).isoformat())
        self.assertEqual(self.series()["points"][0][0], day_ago(730).isoformat())

    def test_una_descarga_guardada_ilegible_se_rehace(self):
        self.coin()
        self.binance(BTCUSDT=(3000, 100))
        self.series()
        for path in price_series.CACHE_DIR.iterdir():
            path.write_text("{", encoding="utf-8")
        self.assertEqual(len(self.series()["points"]), 366)

    def test_sin_fuentes_usa_los_precios_que_guarda_la_app(self):
        self.coin()
        with SessionLocal.begin() as s:
            for days, price in ((2, 70), (1, 75)):
                s.add(PriceHistory(asset_type="crypto", asset_key="bitcoin", day=day_ago(days).isoformat(),
                                   price_eur=price, source="coingecko"))
        data = self.series()
        self.assertEqual(data["points"], [[day_ago(2).isoformat(), 70], [day_ago(1).isoformat(), 75]])
        self.assertEqual(data["sources"], ["app"])

    def test_solo_consulta_activos_de_la_cartera(self):
        r = self.client.get("/api/historico", params={"asset_type": "crypto", "asset_key": "bitcoin"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.net.urls, [])


class ImporterTests(AppTestCase):
    def test_sin_csv_no_borra_la_cartera(self):
        self.skin()
        self.assertEqual(importar_datos.main([str(Path(_tmp.name) / "no.csv"), "--reemplazar"]), 1)
        self.assertEqual(len(self.portfolio()["skins"]), 1)

    def test_simula_por_defecto_y_reemplaza_si_se_pide(self):
        self.skin()
        path = Path(_tmp.name) / "datos.csv"
        path.write_text('a,b,Item,d,Cant,Precio\n,,Nueva,,3,"1.234,50 €"\n', encoding="utf-8")
        self.assertEqual(importar_datos.main([str(path)]), 0)
        self.assertEqual(self.portfolio()["skins"][0]["market_hash_name"], "Caja")
        self.assertEqual(importar_datos.main([str(path), "--reemplazar"]), 0)
        skin = self.portfolio()["skins"][0]
        self.assertEqual((skin["market_hash_name"], skin["amount"], skin["buy_price_eur"]), ("Nueva", 3, 1234.5))

    def test_formatos_de_precio(self):
        for raw, value in {"1,234.56": 1234.56, "1.234,56€": 1234.56, "12,50": 12.5, "$1,234": 1234, "7": 7}.items():
            self.assertEqual(importar_datos.parse_price(raw), value)


class MigrationTests(unittest.TestCase):
    def test_base_antigua_se_migra_con_copia_previa(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = Path(folder) / "vieja.db"
            con = sqlite3.connect(path)
            con.execute("create table crypto_investments (id integer primary key, coin_id text not null, "
                        "symbol text not null, amount float not null, buy_price float not null)")
            con.execute("insert into crypto_investments values (1, 'btc', 'BTC', 1, 100)")
            con.commit()
            con.close()
            engine = database.create_engine(f"sqlite:///{path.as_posix()}")
            with mock.patch.multiple(database, engine=engine, DB_PATH=path, BACKUP_DIR=Path(folder) / "backups"), \
                    mock.patch("builtins.print"):
                database.init_db()
                database.init_db()
            with engine.connect() as c:
                columns = [r[1] for r in c.execute(database.text("pragma table_info(crypto_investments)"))]
            engine.dispose()
            self.assertIn("buy_fx_rate", columns)
            self.assertIn("price_changes_json", columns)
            self.assertEqual(len(list((Path(folder) / "backups").glob("*.db"))), 1)

    def test_if03_la_version_11_se_migra_sin_perder_datos(self):
        added = {"crypto_investments": "lot_uid", "skin_investments": "lot_uid", "realized_trades": "undo_json"}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = Path(folder) / "v11.db"
            engine = database.create_engine(f"sqlite:///{path.as_posix()}")

            def rows():
                with engine.connect() as c:
                    return {t: [dict(r) for r in c.execute(database.text(f"select * from {t}")).mappings()] for t in added}

            with mock.patch.multiple(database, engine=engine, DB_PATH=path, BACKUP_DIR=Path(folder) / "backups"), \
                    mock.patch("builtins.print"):
                database.Base.metadata.create_all(engine)
                with engine.begin() as c:
                    for table, column in added.items():
                        c.execute(database.text(f"alter table {table} drop column {column}"))
                    for sql in (
                        "crypto_investments (coin_id, symbol, amount, buy_price, buy_fx_rate) values ('btc', 'BTC', 0.1, 100, 0.9)",
                        "skin_investments (market_hash_name, amount, buy_price, fee_eur) values ('Caja', 3, 9.99, 1.5)",
                        "realized_trades (asset_type, asset_name, amount_sold, buy_price_eur, sell_price_eur, pnl_eur, pnl_percentage) "
                        "values ('skin', 'Caja', 1, 1, 2, 1, 100)",
                    ):
                        c.execute(database.text(f"insert into {sql}"))
                before = rows()
                database.init_db()
                database.init_db()
                after = rows()
            engine.dispose()
            self.assertEqual(after, {t: [r | {added[t]: None} for r in before[t]] for t in added})
            self.assertEqual(len(list((Path(folder) / "backups").glob("*pre_migracion.db"))), 1)


if __name__ == "__main__":
    unittest.main()
