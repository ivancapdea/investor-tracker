"""
Tests del backend: python -m unittest
Usan una base temporal y sustituyen las APIs externas; nunca tocan inversiones.db.
"""
import asyncio
import functools
import itertools
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from tests.base import FOLDER, AppTestCase, clear_tables, private_session  # primero: elige la base de datos temporal

from fastapi.testclient import TestClient
from sqlalchemy import event

import database
import importar_datos
import main
import proveedores
from database import AlertEvent, AppSetting, MovementRow, PortfolioSnapshot, PriceAlert, PriceHistory, Quote, SessionLocal, StablecoinBalance, DEFAULT_PORTFOLIO, write_session
from dominio.decimales import exact
from dominio.libro import Movement
from proveedores.cliente import Price
from proveedores.coingecko import CoinPrice
from routers.investments import API_VERSION
from services import alerts, exchange, ledger, news, notifications, portfolio_service as ps, price_series, skin_prices
from services.exchange import rates_on  # el real: los tests lo sustituyen en su módulo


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
        c = self.lot(item)
        self.assertEqual((c.buy_fx_rate, c.buy_fx_estimated), (D("0.9"), True))

    def test_sin_cambio_real_no_fija_uno_inventado(self):
        with SessionLocal.begin() as s:
            s.query(AppSetting).delete()
        item = self.crypto(buy_fx_rate=None)
        ps.backfill_buy_fx_rates()
        self.assertIsNone(self.lot(item).buy_fx_rate)

    def test_editar_fecha_recalcula_el_cambio(self):
        item = self.crypto(buy_fx_estimated=True)
        self.client.put(f"/api/inversiones/crypto/{item}", json=dict(amount=1, buy_price=100, buy_date="2024-01-02"))
        c = self.lot(item)
        self.assertEqual((c.buy_fx_rate, c.buy_fx_estimated), (D("0.8"), False))

    def save_dates(self, **dates):
        fechas = [{"id": key[1:], "buy_date": day} for key, day in dates.items()]
        return self.client.put("/api/inversiones/fechas-compra", json={"fechas": fechas})

    def test_varias_fechas_a_la_vez(self):
        old, today, other = (self.crypto(amount=2, buy_fx_estimated=True) for _ in range(3))
        r = self.save_dates(**{f"c{old}": "2024-01-02", f"c{today}": date.today().isoformat()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"message": "2 fechas guardadas.", "warning": None, "cost_change_eur": -20.0})
        saved = [self.lot(i) for i in (old, today, other)]
        self.assertEqual([(c.buy_date, c.buy_fx_rate, c.buy_fx_estimated) for c in saved],
                         [("2024-01-02", D("0.8"), False), (date.today().isoformat(), D("0.9"), False), (None, D("0.9"), True)])

    def test_varias_fechas_sin_cambio_disponible(self):
        known, unknown = self.crypto(buy_fx_estimated=True), self.crypto(buy_fx_estimated=True)
        r = self.save_dates(**{f"c{known}": "2024-01-02", f"c{unknown}": "2023-05-05"}).json()
        self.assertIn("de 1 de ellas", r["warning"])
        c = self.lot(unknown)
        self.assertEqual((c.buy_date, c.buy_fx_rate, c.buy_fx_estimated), ("2023-05-05", D("0.9"), True))

    def test_varias_fechas_todo_o_nada(self):
        item = self.crypto(buy_fx_estimated=True)
        self.assertEqual(self.save_dates(**{f"c{item}": "2024-01-02", "c99999": "2024-01-02"}).status_code, 404)
        self.assertEqual(self.save_dates(**{f"c{item}": "2999-01-01"}).status_code, 422)
        self.assertEqual(self.client.put("/api/inversiones/fechas-compra", json={"fechas": []}).status_code, 422)
        self.assertIsNone(self.lot(item).buy_date)

    def test_cambio_historico_en_una_sola_consulta(self):
        series = {"2024-01-04": 0.91, "2024-01-05": 0.92, "2024-01-08": 0.93}
        self.net.series["Frankfurter"] = lambda url, params: {"rates": {d: {"EUR": r} for d, r in series.items()}}
        with mock.patch.object(exchange, "_history", {}):
            # Domingo: vale el cambio del viernes. Antes del primer dato no se inventa ninguno
            days = ["2024-01-08", "2024-01-07", "2024-01-01"]
            self.assertEqual(rates_on(days), {"2024-01-08": 0.93, "2024-01-07": 0.92})
            self.assertEqual(rates_on(days[:2]), {"2024-01-08": 0.93, "2024-01-07": 0.92})
            [(_, url)] = self.net.urls
            self.assertIn("2023-12-22..2024-01-08", url)
            del self.net.series["Frankfurter"]  # sin conexión
            self.assertEqual(rates_on(["2024-02-01"]), {})

    def test_editar_cantidad_conserva_fecha_y_cambio(self):
        item = self.crypto(buy_date="2024-01-02", buy_fx_rate=0.8, buy_fx_estimated=False, fee_eur=3)
        self.client.put(f"/api/inversiones/crypto/{item}", json=dict(amount=5, buy_price=100))
        c = self.lot(item)
        self.assertEqual((c.amount, c.buy_fx_rate, c.buy_date, c.fee_eur), (5, D("0.8"), "2024-01-02", 3))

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
        c = self.lot(item)
        self.assertEqual((c.buy_price, c.buy_fx_rate, c.buy_fx_estimated), (125, D("0.8"), False))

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
        self.assertTrue(self.lot(r["id"]).buy_fx_estimated)
        # Al volver la conexión, guardar la misma fecha fija el cambio real
        self.set_rate_age(hours=0)
        self.assertIsNone(self.save_dates(**{f"c{r['id']}": today["buy_date"]}).json()["warning"])
        self.assertFalse(self.lot(r["id"]).buy_fx_estimated)


class ValuationTests(AppTestCase):
    priced = dict(price_usd=200, price_eur=180, coingecko_id="bitcoin", updated_at=datetime.utcnow())

    def snapshot(self):
        ps.record_daily_snapshot()
        with private_session() as s:
            row = s.query(PortfolioSnapshot).one_or_none()
            return row and (row.total_value_eur, row.total_invested_eur, row.min_value_eur)

    def test_sin_cotizacion_se_valora_a_su_coste(self):
        self.crypto(fee_eur=5)
        self.skin(amount=2)
        data = self.portfolio()
        for item, cost in ((data["cryptos"][0], 95), (data["skins"][0], 20)):
            self.assertEqual(tuple(item["gross"].get(k) for k in ("value_eur", "pnl_eur", "pnl_percentage")), (cost, 0, 0))
        self.assertEqual((data["cryptos"][0]["gross"]["price_eur"], data["skins"][0]["gross"]["price_eur"]), (0, 0))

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
            return {**self.priced, "updated_at": datetime.utcnow() - timedelta(hours=hours)}

        for hours in (1, 3):
            self.crypto(symbol=f"C{hours}", **ago(hours))
        self.crypto()  # sin cotización: se avisa aparte
        for hours in (3, 25):
            self.skin(market_hash_name=f"Caja {hours}", steam_price=5, updated_at=datetime.utcnow() - timedelta(hours=hours))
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
        item = self.crypto(**self.priced)
        self.snapshot()
        self.discard(item)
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
        self.assertEqual((self.lot(item).amount, self.lot(item).fee_eur), (3, 6))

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
        s = self.lot(item)
        self.assertEqual((s.wear, s.float_value), (None, None))

    def test_campos_ausentes_se_conservan(self):
        item = self.skin(wear="Field-Tested", float_value=0.2)
        self.client.put(f"/api/inversiones/skin/{item}", json=dict(amount=1, buy_price=1))
        s = self.lot(item)
        self.assertEqual((s.wear, s.float_value), ("Field-Tested", 0.2))


def asset(**values):
    return Movement(id="x", kind="purchase", lot_id="x", asset_type="skin", recorded_at=datetime(2026, 1, 1), **values)


class PriceTests(AppTestCase):
    def test_dos_altas_seguidas_tienen_precio(self):
        self.net.csfloat = 1000
        for name in ("A", "B"):
            self.post(tipo="skin", market_hash_name=name, amount=1, buy_price=1)
        self.assertEqual([s["gross"]["price_eur"] for s in self.portfolio()["skins"]], [9.0, 9.0])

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
        item = self.skin(csfloat_price=5, updated_at=old)
        ps.refresh_skin_prices(force=True)
        s = self.quote(item)
        self.assertEqual((s.csfloat_price, s.updated_at), (5, old))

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
            proveedores.current.coingecko.blocked_until = 0
            ps.refresh_crypto_prices(force=True)
        self.assertEqual(self.quote(known).coingecko_id, "bitcoin")
        self.assertIsNone(self.quote(unknown).coingecko_id)

    def test_id_verificado_no_se_sustituye_aunque_falte(self):
        self.net.coins, self.net.search = {}, [{"id": "otra", "symbol": "ZZZ"}]
        item = self.crypto(coin_id="zzz", symbol="ZZZ", coingecko_id="zzz-original")
        ps.refresh_crypto_prices(force=True)
        self.assertEqual(self.quote(item).coingecko_id, "zzz-original")

    def test_moneda_desconocida_solo_por_coincidencia_exacta(self):
        self.net.coins = {"zzz-coin": {"usd": 2, "eur": 1.8}}
        item = self.crypto(coin_id="zzz", symbol="ZZZ")
        self.net.search = [{"id": "zzz-coin", "symbol": "ZZZINU", "name": "Zzz Inu"}]
        ps.refresh_crypto_prices(force=True)
        self.assertIsNone(self.quote(item).price_usd)
        self.net.search = [{"id": "zzz-coin", "symbol": "zzz"}]
        ps.refresh_crypto_prices(force=True)
        self.assertEqual(self.quote(item).price_usd, 2)

    def test_id_escrito_por_el_usuario_tiene_prioridad(self):
        self.assertEqual(ps.resolve_coingecko_id(asset(symbol="SONIC", coin_id="sonic-svm")), "sonic-svm")
        self.assertEqual(ps.resolve_coingecko_id(asset(symbol="BTC", coin_id="btc")), "bitcoin")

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
            skin = asset(market_hash_name=name, wear=wear)
            self.assertEqual(ps.resolve_exact_market_hash_name(skin), official)
        # Los nombres que ya son oficiales no cambian
        for name in ("AWP | Asiimov (Field-Tested)", "Rio 2022 Legends Sticker Capsule", "Revolution Case",
                     "Rio 2022 Dust II Souvenir Package", "Sticker | AWP Country", "★ Karambit | Doppler (Factory New)"):
            self.assertEqual(ps.resolve_exact_market_hash_name(asset(market_hash_name=name)), name)

    def test_lectura_pendiente_se_guarda(self):
        self.net.csfloat = 100
        item = self.skin(csfloat_price=50)
        ps.refresh_skin_prices(force=True)
        s = self.quote(item)
        self.assertEqual(s.csfloat_price, 50)
        self.assertIn("csfloat", s.pending_prices_json)

    def test_borrar_durante_el_refresco_no_pierde_el_resto(self):
        gone, kept = self.skin(market_hash_name="A"), self.skin(market_hash_name="B")
        real = skin_prices.unified_prices
        self.net.csfloat = 1000

        def fetch(*args, **kwargs):
            self.client.delete(f"/api/inversiones/skin/{gone}")
            return real(*args, **kwargs)

        with mock.patch.object(skin_prices, "unified_prices", fetch):
            ps.refresh_skin_prices(force=True)
        self.assertEqual(self.quote(kept).csfloat_price, 9)

    def test_editar_durante_el_refresco_no_mezcla_precios(self):
        item = self.skin(market_hash_name="A")
        with mock.patch.object(skin_prices, "unified_prices") as fetch:
            def rename(names, known, usd_to_eur):
                self.correct(item, market_hash_name="B")
                return {n: dict(precio_csfloat=7, precio_steam=None, precio_skinport=None,
                                external_prices={}, pending={}, dates={}, fresh=True) for n in names}
            fetch.side_effect = rename
            ps.refresh_skin_prices(force=True)
        self.assertIsNone(self.quote(item).csfloat_price)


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
        self.crypto(price_eur=50, price_usd=55), self.skin(csfloat_price=5)
        ps.refresh_crypto_prices(force=True), ps.refresh_skin_prices(force=True)
        self.assertEqual(self.history(), {})

    def test_se_inicia_una_vez_con_los_precios_guardados(self):
        old = datetime.utcnow() - timedelta(days=2)
        self.crypto(price_eur=50, price_usd=55, updated_at=old)
        self.skin()  # sin precio todavía
        ps.seed_price_history()
        self.assertEqual(list(self.history()), [("crypto", "bitcoin", self.day(2))])
        self.skin(market_hash_name="Otra", csfloat_price=5, updated_at=old)
        ps.seed_price_history()
        self.assertEqual(len(self.history()), 1)

    def test_referencia_de_la_variacion_diaria(self):
        for name, bought in (("Caja", {}), ("Nueva", {"buy_price": 7, "buy_date": self.day(0)}), ("Sin datos", {}), ("Otra", {})):
            self.skin(market_hash_name=name, csfloat_price=5, updated_at=datetime.utcnow(), **bought)
        self.past("skin", "Caja", 0, 999)  # hoy no cuenta
        self.past("skin", "Caja", 5, 4)  # no se actualizó hace 3 días: vale su último precio
        self.past("skin", "Otra", 3, 8)
        self.past("crypto", "bitcoin", 1, 80)  # las criptomonedas no usan el histórico
        data = self.portfolio()
        self.assertEqual((data["previous_day"], data["history_since"]), (self.day(3), self.day(5)))
        self.assertEqual([s["previous_price_eur"] for s in data["skins"]], [4, 7, None, 8])

    def test_solo_lee_una_fila_por_skin_aunque_el_historico_sea_largo(self):
        for name in ("Caja", "Otra"):
            for days_ago in range(1, 60):
                self.past("skin", name, days_ago, days_ago)
        read = []

        def on_load(row, _):
            read.append((row.asset_key, row.day))

        event.listen(PriceHistory, "load", on_load)
        self.addCleanup(event.remove, PriceHistory, "load", on_load)
        with SessionLocal() as s:
            references = ps.load_skin_references(s)
        self.assertEqual({r.price_eur for r in references.previous.values()}, {1})
        self.assertLessEqual(len(read), 2 * (1 + len(ps.SKIN_CHANGE_PERIODS)))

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
        self.assertEqual((item["gross"]["price_eur"], list(item["price_changes"])), (95, ["1d"]))

    def test_variacion_antigua_no_se_muestra_como_de_hoy(self):
        self.crypto(price_eur=90, price_changes_json='{"1d": 5}',
                    updated_at=datetime.utcnow() - timedelta(days=2))
        item = self.portfolio()["cryptos"][0]
        self.assertEqual((item["price_changes"], item["previous_price_eur"]), ({}, None))

    def test_posicion_sin_variacion_guardada_se_actualiza(self):
        now = datetime.utcnow()
        self.crypto(price_eur=90, updated_at=now)
        with private_session() as s:
            self.assertTrue(ps.has_stale_prices(s, "crypto"))
        self.net.coins = {"bitcoin": {"usd": 100, "eur": 90}}  # CoinGecko puede no darla
        ps.refresh_crypto_prices()
        with private_session() as s:
            self.assertFalse(ps.has_stale_prices(s, "crypto"))

    def test_variacion_de_skins_segun_el_historico(self):
        self.skin(csfloat_price=12, steam_price=18)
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
        self.skin(steam_price=15)  # antes se valoraba con CSFloat
        self.past("skin", "Caja", 1, 10, steam_price_eur=15)
        self.assertEqual(self.portfolio()["skins"][0]["price_changes"], {})

    def test_la_copia_solo_anade_el_historico_que_falta(self):
        """Los precios son comunes: restaurar una cartera no quita ni cambia los de las demás."""
        self.skin()
        self.past("skin", "Caja", 1, 4), self.past("skin", "Caja", 2, 3), self.past("skin", "De otra cartera", 1, 9)
        copy = self.client.get("/api/export/json").json()
        self.assertEqual({p["asset_key"] for p in copy["price_history"]}, {"Caja"})
        with SessionLocal.begin() as s:
            s.query(PriceHistory).filter_by(day=self.day(2)).delete()
            s.query(PriceHistory).filter_by(asset_key="Caja").update({"price_eur": 5})
        self.assertEqual(self.client.post("/api/import/json", json=copy).status_code, 200)
        self.assertEqual({(key, day): h.price_eur for (_, key, day), h in self.history().items()},
                         {("Caja", self.day(1)): 5, ("Caja", self.day(2)): 3, ("De otra cartera", self.day(1)): 9})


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
        self.crypto(price_usd=60, price_eur=50, updated_at=datetime.utcnow(), price_changes_json="{}")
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
        self.client.delete(f"/api/estables/{self.portfolio()['stablecoins'][0]['id']}")
        self.assertEqual(self.client.post("/api/import/json", json=backup).status_code, 200)
        self.assertEqual(self.client.get("/api/export/json").json()["stablecoin_balances"], backup["stablecoin_balances"])


class AlertTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.now = datetime.utcnow()

    def coin(self, price, pct=0, **values):
        return self.crypto(coingecko_id="bitcoin", price_usd=price, price_eur=price, updated_at=self.now,
                           price_changes_json=f'{{"1d": {pct}}}', **values)

    def set_price(self, price, pct=0):
        with SessionLocal.begin() as s:
            s.query(Quote).update({"price_eur": price, "price_changes_json": f'{{"1d": {pct}}}'})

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
        item = self.coin(100)
        self.new(120)
        self.discard(item)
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
        with write_session(DEFAULT_PORTFOLIO) as s:
            s.query(AlertEvent).update({"created_at": self.now - timedelta(hours=25)})
        alerts.check_alerts()
        self.assertEqual(len(self.toasts), 3)

    def test_movimientos_que_no_avisan(self):
        self.coin(100, pct=9.9)                 # por debajo del umbral
        self.crypto(symbol="DAG", coin_id="dag", coingecko_id="dag", amount=1, price_usd=0.8, price_eur=0.8,
                    updated_at=self.now, price_changes_json='{"1d": 97}')  # menos de 1 euro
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
            self.skin(market_hash_name=name, amount=100, csfloat_price=price, steam_price=13,
                      updated_at=self.now)
            with SessionLocal.begin() as s:
                s.add(PriceHistory(asset_type="skin", asset_key=name, day=yesterday, price_eur=price / 1.2,
                                   steam_price_eur=steam_before, source="csfloat"))
        alerts.check_alerts()
        self.assertEqual([t[0] for t in self.toasts], ["Confirmada sube un 20,0 %"])
        self.assertEqual(self.state()["events"][0]["since"], yesterday)

    def test_varios_avisos_en_una_notificacion(self):
        for i in range(5):
            self.crypto(symbol=f"C{i}", coin_id=f"c{i}", coingecko_id=f"c{i}", price_usd=100, price_eur=100,
                        updated_at=self.now, price_changes_json=f'{{"1d": {20 + i}}}')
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
        self.assertIsNotNone(self.lot(item))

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


class SaleHistoryTests(AppTestCase):
    """Deshacer una venta o borrarla del historial. Los ID son los de docs/SPEC.md."""

    REPEATS = 20
    PRICED = dict(coingecko_id="bitcoin", price_usd=200, price_eur=180, price_changes_json='{"1d": 1}')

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
        return self.client.post(f"/api/realized-trades/{trade['id']}/deshacer")

    def undo(self, trade):
        r = self.post_undo(trade)
        self.wait_idle()
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def forget(self, trade):
        return self.client.delete(f"/api/realized-trades/{trade['id']}")

    def lots(self, tipo):
        with private_session() as s:
            return [lot for lot in ledger.held(ledger.load_lots(s)) if lot.asset_type == tipo]

    def amounts(self, tipo="skin"):
        return [(lot.amount, lot.fee_eur) for lot in self.lots(tipo)]

    def clear(self):
        clear_tables(MovementRow, Quote)

    def rows(self, *models):
        with private_session() as s:
            return [[getattr(row, c.name) for c in m.__table__.columns]
                    for m in models for row in s.query(m).order_by(*m.__table__.primary_key)]

    # ---------------------------------------------------------- volver a la cartera

    def test_req01_se_puede_deshacer_tambien_despues_de_reiniciar(self):
        trade = self.sell("crypto", self.crypto(), 1)
        with TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000)):
            self.assertEqual(self.trades(), [trade])
        self.undo(trade)
        self.assertEqual(self.amounts("crypto"), [(1, 0)])

    def test_req02_una_venta_total_devuelve_la_compra_entera(self):
        def realized():
            ps.record_daily_snapshot()
            with private_session() as s:
                return float(s.query(PortfolioSnapshot).one().realized_pnl_eur)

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
            self.assertEqual((r["id"], r["tipo"]), (item, tipo))
            self.assertEqual((after.data, after.amount, after.fee_eur), (before.data, before.amount, before.fee_eur))
            self.assertEqual((self.trades(), realized()), ([], 0))

    def test_req03_una_venta_parcial_se_suma_a_su_compra(self):
        item = self.skin(amount=4, fee_eur=8)
        r = self.undo(self.sell("skin", item, 1, fee_eur=1))
        self.assertEqual((r["id"], r["message"]), (item, "Venta deshecha: 1 u. de Caja, de vuelta en su compra."))
        self.assertEqual(self.amounts(), [(4, 8)])

    def test_req04_vuelve_a_su_compra_aunque_se_haya_corregido(self):
        item = self.skin(amount=4, buy_date="2024-01-02")
        trade = self.sell("skin", item, 1)
        self.correct(item, unit_price=D(11), operation_on="2024-01-03")
        self.assertEqual(self.undo(trade)["id"], item)
        self.assertEqual([(x.amount, x.buy_price, x.buy_date) for x in self.lots("skin")], [(4, 11, "2024-01-03")])

    def test_req06_nunca_se_suma_a_otra_compra(self):
        item = self.skin(amount=2)
        trade = self.sell("skin", item, 2)
        other = self.skin(amount=5)
        self.assertEqual(self.undo(trade)["id"], item)
        self.assertEqual({x.id: x.amount for x in self.lots("skin")}, {item: 2, other: 5})

    def test_req07_en_cualquier_orden_queda_la_misma_compra(self):
        cases = (
            ("crypto", dict(amount=0.3, fee_eur=0.7), (0.1, 0.1, 0.1)),
            ("crypto", dict(amount=10_000_000, buy_price=0.00001, fee_eur=3.3),
             (1234567.891234, 5000000.123456, 3765431.98531)),
            ("skin", dict(amount=5, fee_eur=1), (2, 2, 1)),
        )
        for (tipo, values, parts), order in itertools.product(cases, itertools.permutations(range(3))):
            with self.subTest(parts=parts, order=order):
                self.clear()
                item = getattr(self, tipo)(**values)
                [before] = self.lots(tipo)
                sales = [self.sell(tipo, item, part) for part in parts]
                self.assertEqual(self.lots(tipo), [])
                for n in order:
                    self.undo(sales[n])
                [after] = self.lots(tipo)
                self.assertEqual((after.data, after.amount, after.fee_eur), (before.data, before.amount, before.fee_eur))
                self.assertIs(type(after.amount), type(before.amount))  # REQ-09: skins, enteras

    def test_req07_al_vender_una_compra_sin_cambio_se_fija_el_de_ese_dia(self):
        item = self.crypto(amount=4, buy_fx_rate=None)
        trade = self.sell("crypto", item, 1)
        with SessionLocal.begin() as s:
            s.get(AppSetting, "usd_eur_rate").value = "0.5"
        self.assertEqual(self.trades(), [trade])  # el beneficio no se mueve después con el dólar
        self.undo(trade)
        [lot] = self.lots("crypto")
        self.assertEqual((lot.amount, lot.buy_fx_rate, lot.buy_fx_estimated), (4, D("0.9"), True))

    def test_req10_un_fallo_no_deja_nada_a_medias(self):
        def fail(session):
            raise RuntimeError("corte")

        for amount in (1, 2):
            trade = self.sell("skin", self.skin(amount=2, fee_eur=1), amount)
            before = self.rows(MovementRow)
            for operation in (self.post_undo, self.forget):
                event.listen(SessionLocal, "before_commit", fail)
                try:
                    with self.assertRaisesRegex(RuntimeError, "corte"):
                        operation(trade)
                finally:
                    event.remove(SessionLocal, "before_commit", fail)
                self.assertEqual(self.rows(MovementRow), before)
            self.undo(trade)  # y la base no queda bloqueada

    def test_req12_borrar_del_historial_no_devuelve_nada(self):
        item = self.skin(amount=4, fee_eur=8)
        first, second = self.sell("skin", item, 1), self.sell("skin", item, 1)
        r = self.forget(first)
        self.assertEqual((r.status_code, r.json()), (200, {"status": "deleted", "id": first["id"]}))
        self.assertEqual((self.amounts(), self.trades()), ([(2, 4)], [second]))  # la otra venta no cambia
        self.undo(second)
        self.assertEqual(self.amounts(), [(3, 6)])
        self.assertEqual(self.forget(first).status_code, 404)

    def test_req12_borrar_una_venta_total_no_deja_una_compra_vacia(self):
        self.forget(self.sell("skin", self.skin(amount=4), 4))
        data = self.portfolio()
        self.assertEqual((data["skins"], data["realized_trades"]), ([], []))
        [trash] = data["trash"]
        r = self.client.post(f"/api/papelera/{trash['id']}/restaurar")  # vuelve con su venta: no se compró dos veces
        self.assertEqual(r.status_code, 200)
        self.assertEqual((self.amounts(), [t["amount_sold"] for t in self.trades()]), ([], [4]))

    # ---------------------------------------------------------- precios, snapshots y alertas

    def test_req13_al_volver_sin_red_vale_el_ultimo_precio_conocido(self):
        old = datetime.utcnow() - timedelta(days=3)
        self.undo(self.sell("crypto", self.crypto(**self.PRICED, updated_at=old, fee_eur=5), 1))
        c = self.portfolio()["cryptos"][0]
        self.assertEqual((c["gross"]["value_eur"], c["gross"]["price_eur"], c["price_stale"]), (180, 180, True))

    def test_req13_al_volver_se_consulta_solo_su_precio(self):
        trade = self.sell("crypto", self.crypto(**self.PRICED), 1)
        self.crypto(coin_id="ethereum", symbol="ETH")
        self.net.coins = {"bitcoin": {"usd": 300, "eur": 270}}
        started = datetime.utcnow()
        with mock.patch.object(proveedores.current.coingecko, "prices", wraps=proveedores.current.coingecko.prices) as fetch:
            item = self.undo(trade)["id"]
        fetch.assert_called_once_with(["bitcoin"])
        self.assertEqual(self.quote(item).price_eur, 270)
        self.assertGreaterEqual(self.quote(item).updated_at, started)

    def test_req13_si_quedaban_unidades_no_se_consulta_nada(self):
        item = self.crypto(**self.PRICED, amount=2, updated_at=datetime.utcnow() - timedelta(minutes=5))
        self.undo(self.sell("crypto", item, 1))
        self.assertEqual((self.lot(item).amount, self.quote(item).price_eur), (2, 180))
        self.assertEqual(self.net.urls, [])

    def test_req14_conserva_el_identificador_verificado_pero_no_el_precio(self):
        for coins in (None, {}):  # sin red, y con una respuesta sin esa moneda
            self.net.coins = coins
            item = self.crypto(coin_id="mia", symbol="MIA", coingecko_id="moneda-verificada", price_eur=5, price_usd=6)
            trade = self.sell("crypto", item, 1)
            ps.refresh_crypto_prices(force=True)  # ya no está en ninguna cartera
            self.undo(trade)
            coin = self.portfolio()["cryptos"][0]
            self.assertEqual((coin["asset_key"], coin["gross"]["price_eur"]), ("moneda-verificada", 0))
            self.clear()

    def test_req15_solo_se_recalcula_el_snapshot_de_hoy(self):
        S = PortfolioSnapshot

        def snapshots():
            with private_session() as s:
                return s.query(S.date, S.total_value_eur, S.total_invested_eur, S.realized_pnl_eur,
                               S.min_value_eur, S.max_value_eur).order_by(S.date).all()

        today = f"{datetime.utcnow():%Y-%m-%d}"
        self.add(S, date="2024-01-02", total_value_eur=7, min_value_eur=6, max_value_eur=8, total_invested_eur=5,
                 crypto_value_eur=7, skins_value_eur=0, realized_pnl_eur=3)
        past = snapshots()
        for amount in (1, 2):
            item = self.skin(amount=2, steam_price=15, updated_at=datetime.utcnow())
            ps.record_daily_snapshot()
            trade = self.sell("skin", item, amount)
            ps.record_daily_snapshot()
            self.assertEqual(snapshots()[1][1:4], (30 - 15 * amount, 20 - 10 * amount, 10 * amount))
            self.undo(trade)
            self.portfolio()
            self.assertEqual(snapshots(), [*past, (today, 30, 20, 0, 30 - 15 * amount, 30)])
            self.clear()

    def test_req16_no_toca_las_alertas_ni_el_historico(self):
        item = self.crypto(**self.PRICED, updated_at=datetime.utcnow())
        ps.seed_price_history()
        body = {"asset_type": "crypto", "asset_key": "bitcoin", "target_eur": 500}
        self.assertEqual(self.client.post("/api/alertas", json=body).status_code, 201)
        self.add(AlertEvent, kind="move", asset_type="crypto", asset_key="bitcoin", asset_name="BTC", direction="up",
                 price_eur=180)
        before = self.rows(PriceAlert, AlertEvent, PriceHistory)
        self.assertEqual(len(before), 3)
        trade = self.sell("crypto", item, 1)

        def alert_price():
            return self.client.get("/api/alertas").json()["alerts"][0]["price_eur"]

        self.assertIsNone(alert_price())
        self.undo(trade)
        self.assertEqual(self.rows(PriceAlert, AlertEvent, PriceHistory), before)
        self.assertEqual(alert_price(), 180)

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
        return sum(x.amount for x in self.lots(tipo)) + sum(exact(t["amount_sold"]) for t in self.trades())

    def test_tim01_una_venta_se_deshace_una_sola_vez(self):
        for tipo, sold in itertools.product(("crypto", "skin"), (1, 4)):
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

    def test_tim02_no_confunde_una_venta_con_otra_igual(self):
        item = self.skin(amount=4)
        seen = self.sell("skin", item, 1, sold_on="2024-02-01")
        self.undo(seen)
        current = self.sell("skin", item, 1, sold_on="2024-02-01")
        self.assertEqual([self.post_undo(seen).status_code, self.forget(seen).status_code], [404, 404])
        self.assertEqual(self.trades(), [current])

    def test_tim03_deshacer_y_vender_a_la_vez(self):
        for tipo in ("crypto", "skin"):
            # Al vender, la página envía la versión que tenía antes de la otra operación
            pairs = {
                "deshacer y vender": (lambda sell, a, b: (lambda: self.post_undo(a), sell), ([200, 200], [200, 409])),
                "deshacer dos": (lambda sell, a, b: (lambda: self.post_undo(a), lambda: self.post_undo(b)), ([200, 200],)),
                "vender dos": (lambda sell, a, b: (sell, sell), ([200, 409],)),
            }
            for name, (pair, expected) in pairs.items():
                with self.subTest(tipo=tipo, pair=name):
                    for _ in range(self.REPEATS):
                        self.clear()
                        item = getattr(self, tipo)(amount=6)
                        sales = self.sell(tipo, item, 1), self.sell(tipo, item, 1)
                        sell = functools.partial(self.post_sale, tipo, item, 1, version=self.lots(tipo)[0].version)
                        self.assertIn(self.at_once(*pair(sell, *sales)), expected)
                        self.assertEqual((len(self.lots(tipo)), self.total(tipo)), (1, 6))

    def test_tim03_dos_ventas_a_la_vez_no_venden_de_mas(self):
        for tipo, sold in itertools.product(("crypto", "skin"), (1, 3)):
            with self.subTest(tipo=tipo, sold=sold):
                for _ in range(self.REPEATS):
                    self.clear()
                    item = getattr(self, tipo)(amount=4)
                    sell = functools.partial(self.post_sale, tipo, item, sold, version=self.lots(tipo)[0].version)
                    self.assertEqual(self.at_once(sell, sell), [200, 409])
                    self.assertEqual((self.amounts(tipo), self.total(tipo)), ([(4 - sold, 0)], 4))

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

    def test_fijar_el_cambio_no_deshace_una_edicion_simultanea(self):
        item = self.crypto(amount=10, buy_fx_rate=None)
        with SessionLocal.begin() as s:
            s.query(AppSetting).delete()

        def fetch(url, params):  # mientras se consulta el cambio, el usuario corrige las unidades
            self.correct(item, quantity=D(20))
            return {"rates": {"EUR": 0.9}}

        self.net.series["Frankfurter"] = fetch
        ps.backfill_buy_fx_rates()
        self.assertEqual((self.lot(item).amount, self.lot(item).buy_fx_rate), (20, D("0.9")))

    def test_dos_alertas_iguales_a_la_vez(self):
        self.crypto(**self.PRICED, updated_at=datetime.utcnow())
        body = {"asset_type": "crypto", "asset_key": "bitcoin", "target_eur": 500}
        for _ in range(self.REPEATS):
            with write_session(DEFAULT_PORTFOLIO) as s:
                s.query(PriceAlert).delete()
            self.assertEqual(self.at_once(*[lambda: self.client.post("/api/alertas", json=body)] * 2), [201, 400])

    def test_tim04_no_espera_a_la_consulta_de_precios(self):
        item = self.crypto(coin_id="bitcoin", amount=4)
        trade = self.sell("crypto", item, 1)
        now = datetime.utcnow()
        prices = {"bitcoin": CoinPrice(Price(300, "USD", "coingecko", now), Price(270, "EUR", "coingecko", now), 0)}
        self.undo_while_waiting(proveedores.current.coingecko, "prices", prices,
                                lambda: ps.refresh_crypto_prices(force=True), trade)
        self.assertEqual((self.lot(item).amount, self.quote(item).price_eur), (4, 270))

    def test_tim04_no_espera_a_una_venta_que_consulta_el_cambio(self):
        item = self.crypto(amount=2)
        trade = self.sell("skin", self.skin(amount=3), 1)
        self.undo_while_waiting(exchange, "refresh_rate", None,
                                lambda: self.post_sale("crypto", item, 1), trade)
        self.assertEqual((self.amounts(), self.amounts("crypto")), ([(3, 0)], [(1, 0)]))

    # ---------------------------------------------------------- API

    def test_if01_errores_y_acceso(self):
        trade = self.sell("skin", self.skin(amount=1234), 1234)
        url = f"/api/realized-trades/{trade['id']}/deshacer"
        with mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": "clave"}):
            remote = TestClient(main.app, base_url="http://192.168.1.10:8000", client=("192.168.1.50", 5000))
            self.assertEqual(remote.post(url).status_code, 401)
        self.assertEqual(self.client.post(url, headers={"Origin": "https://evil.example"}).status_code, 403)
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

    def test_if07_un_numero_no_finito_en_cualquier_peticion_da_422(self):
        for value in ("NaN", "1e999"):
            r = self.client.post("/api/inversiones", headers={"Content-Type": "application/json"},
                                 content=f'{{"tipo": "skin", "market_hash_name": "Caja", "amount": 1, "buy_price": {value}}}')
            self.assertEqual((r.status_code, r.json()["detail"][0]["loc"]), (422, ["body", "buy_price"]))


class BackupTestCase(AppTestCase):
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


class DailyBackupTests(BackupTestCase):
    def test_una_copia_al_dia_con_los_datos(self):
        self.skin(market_hash_name="Copiada")
        self.old("20200101")
        database.daily_backup()
        database.daily_backup()
        self.assertEqual(len(self.names()), 2)
        con = sqlite3.connect(self.folder / self.names()[-1])
        self.assertEqual(con.execute("select market_hash_name from movements").fetchall(), [("Copiada",)])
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

    def test_una_fecha_imposible_en_un_nombre_no_impide_arrancar(self):
        for second in range(25):
            self.old(f"202001{second + 1:02}", "pre_migracion")
        self.old("20190231", "pre_migracion")
        self.old("20190231")
        database.daily_backup()
        self.assertEqual(len(self.names("pre_migracion")), 21)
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
        broken = FOLDER / "rota.db"
        broken.write_text("esto no es una base de datos" * 100, encoding="utf-8")
        with mock.patch.object(database, "DB_PATH", broken):
            database.daily_backup()
        self.assertEqual([p.name for p in self.folder.iterdir()], ["inversiones_20200101_090000_000000_diaria.db"])

    def test_la_app_dice_cuando_se_hizo_la_ultima(self):
        self.assertIsNone(self.portfolio()["last_backup_at"])
        database.daily_backup()
        saved = datetime.fromisoformat(self.portfolio()["last_backup_at"])
        self.assertLess(abs(time.time() - saved.timestamp()), 60)

    def test_de_las_hechas_antes_de_un_cambio_borra_las_viejas_menos_las_ultimas(self):
        recent = f"{datetime.now():%Y%m%d}"
        for second in range(25):
            self.old(f"202001{second + 1:02}", "pre_migracion")
        for second in range(5):
            (self.folder / f"inversiones_{recent}_0900{second:02}_000000_pre_importacion.db").touch()
        (self.folder / "inversiones_antes_de_fase6_20200101.db").touch()  # esta no la ha hecho la app
        database.daily_backup()
        self.assertEqual(len(self.names("pre_importacion")), 5)
        self.assertEqual(self.names("pre_migracion")[0][:20], "inversiones_20200111")
        self.assertEqual(len(self.names("pre_migracion")), 15)
        self.assertTrue((self.folder / "inversiones_antes_de_fase6_20200101.db").exists())

    def test_no_borra_las_hechas_antes_de_un_cambio_en_los_ultimos_30_dias(self):
        recent = f"{datetime.now() - timedelta(days=2):%Y%m%d}"
        self.folder.mkdir(exist_ok=True)
        for second in range(40):
            (self.folder / f"inversiones_{recent}_0900{second:02}_000000_pre_importacion.db").touch()
        database.daily_backup()
        self.assertEqual(len(self.names("pre_importacion")), 40)


class OutsideBackupTests(BackupTestCase):

    def setUp(self):
        super().setUp()
        self.outside = self.folder.parent / "usb"
        self.outside.mkdir()
        for patch in (
            mock.patch.dict(os.environ, {"BACKUP_COPY_DIR": str(self.outside)}),
            mock.patch.object(database, "_outside_copy", None),
            mock.patch.object(database, "_outside_failed", False),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def copy(self):
        database.daily_backup()
        database.copy_outside()

    def outside_names(self):
        return sorted(p.name for p in self.outside.iterdir())

    def status(self):
        return self.portfolio()["outside_backup"]

    def test_repite_fuera_la_ultima_copia_diaria(self):
        self.skin(market_hash_name="Copiada")
        self.old("20200101")
        self.copy()
        self.assertEqual(self.outside_names(), self.names()[-1:])
        con = sqlite3.connect(self.outside / self.outside_names()[0])
        self.assertEqual(con.execute("select market_hash_name from movements").fetchall(), [("Copiada",)])
        con.close()
        self.assertEqual(self.status(), {"enabled": True, "last_at": self.portfolio()["last_backup_at"], "failed": False})

    def test_fuera_tambien_conserva_30_y_no_toca_lo_ajeno(self):
        for day in range(1, 32):
            (self.outside / f"inversiones_202001{day:02}_090000_000000_diaria.db").touch()
        (self.outside / "fotos.zip").touch()
        self.copy()
        self.assertEqual(len(self.outside_names()), 31)
        self.assertIn("fotos.zip", self.outside_names())
        self.assertNotIn("inversiones_20200102_090000_000000_diaria.db", self.outside_names())

    def test_si_no_esta_conectada_no_la_crea_y_lo_reintenta(self):
        self.outside.rmdir()
        self.copy()
        self.assertFalse(self.outside.exists())
        self.assertEqual(len(self.names()), 1)
        self.assertEqual(self.status(), {"enabled": True, "last_at": None, "failed": True})
        self.outside.mkdir()
        self.copy()
        self.assertEqual(self.outside_names(), self.names())
        self.assertFalse(self.status()["failed"])

    def test_una_copia_a_medias_no_parece_valida_ni_detiene_la_app(self):
        def cut(source, target):
            Path(target).write_bytes(b"medio")
            raise OSError("sin espacio")

        with mock.patch("shutil.copyfile", side_effect=cut):
            self.copy()
        self.assertEqual(self.outside_names(), [])
        self.assertIsNone(self.status()["last_at"])

    def test_si_falla_la_de_hoy_lleva_fuera_la_ultima_buena(self):
        self.old("20200101")
        with mock.patch.object(database, "backup_database", side_effect=sqlite3.Error):
            self.copy()
        self.assertEqual(self.outside_names(), ["inversiones_20200101_090000_000000_diaria.db"])
        self.assertEqual(self.status()["last_at"][:10], "2020-01-01")

    def test_sin_configurar_no_copia_nada(self):
        with mock.patch.dict(os.environ, {"BACKUP_COPY_DIR": ""}):
            self.copy()
            self.assertEqual(self.status(), {"enabled": False, "last_at": None, "failed": False})
        self.assertEqual(self.outside_names(), [])

    def test_una_carpeta_lenta_no_retrasa_el_arranque(self):
        database.daily_backup()
        self.assertEqual(self.outside_names(), [])
        self.assertEqual(self.status(), {"enabled": True, "last_at": None, "failed": False})

    def test_sustituye_una_copia_incompleta(self):
        database.daily_backup()
        (self.outside / self.names()[0]).write_bytes(b"medio")
        self.copy()
        self.assertEqual((self.outside / self.names()[0]).read_bytes(), (self.folder / self.names()[0]).read_bytes())

    def test_avisa_en_cuanto_falla_y_recuerda_la_ultima_buena(self):
        self.old("20200101")
        database.copy_outside()
        with mock.patch("shutil.copyfile", side_effect=OSError):
            self.copy()
        self.assertTrue(self.status()["failed"])
        self.assertEqual(self.status()["last_at"][:10], "2020-01-01")

    def test_desconectarla_despues_de_copiar_no_es_un_fallo(self):
        self.copy()
        with mock.patch.dict(os.environ, {"BACKUP_COPY_DIR": str(self.outside / "sin-conectar")}):
            database.copy_outside()
            self.assertFalse(self.status()["failed"])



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
            mock.patch.object(price_series, "rates_on", lambda days: {
                d: 0.5 if d < day_ago(100).isoformat() else 0.8 for d in days}),
        ):
            p.start()
            self.addCleanup(p.stop)

    def coin(self, symbol="BTC", cg_id="bitcoin", price_usd=100, **values):
        base = dict(symbol=symbol, coin_id=cg_id, coingecko_id=cg_id, price_usd=price_usd,
                    price_eur=price_usd * 0.8, updated_at=datetime.utcnow(),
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
        points = {day: price for day, price, _ in data["points"]}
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
        points = {day: price for day, price, _ in self.series("sonic-3")["points"]}
        self.assertEqual(points[day_ago(301).isoformat()], 1)  # 2 USD a 0,5
        self.assertEqual(points[day_ago(295).isoformat()], 0.5)  # manda el nombre actual
        self.assertEqual(min(points), day_ago(930).isoformat())

    def test_descarta_otra_moneda_con_el_mismo_simbolo(self):
        self.coin(price_usd=100)
        self.binance(BTCUSDT=(3000, 7))
        self.net.series["CoinGecko Chart"] = lambda url, params: {
            "prices": [[epoch(day_ago(n)) * 1000, 60] for n in range(365, -1, -1)]}
        data = self.series()
        self.assertEqual({price for _, price, _ in data["points"]}, {60})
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
        points = {day: price for day, price, _ in data["points"]}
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
        self.assertEqual(data["points"], [[day_ago(900).isoformat(), 0.5, 0.49], [day_ago(1).isoformat(), 2.0, 1.96]])
        self.assertEqual(data["sources"], ["csfloat"])
        self.assertIn("AK-47%20%7C%20Redline%20%28Field-Tested%29", self.net.urls[-1][1])

    def test_skin_descarta_ventas_atipicas_pero_no_un_cambio_de_precio(self):
        self.skin(market_hash_name="AK-47 | Redline", wear="Field-Tested")
        cents = {n: 200 for n in range(60, 30, -1)} | {n: 900 for n in range(30, 0, -1)}  # sube y se mantiene
        cents |= {45: 40000, 44: 9000, 20: 10}  # unidades con pegatinas o float raros, y un error
        self.net.series["CSFloat Ventas"] = lambda url, params: [
            {"count": 1, "day": f"{day_ago(n)}T00:00:00Z", "avg_price": c} for n, c in cents.items()]
        days = {day for day, *_ in self.series("AK-47 | Redline (Field-Tested)", "skin")["points"]}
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
        self.assertEqual(data["points"], [[day_ago(2).isoformat(), 70, 69.86], [day_ago(1).isoformat(), 75, 74.85]])
        self.assertEqual(data["sources"], ["app"])

    def test_el_historico_de_la_app_descuenta_la_comision_de_cada_mercado(self):
        self.skin(csfloat_price=100)
        with SessionLocal.begin() as s:
            for days, source in ((3, "steam"), (2, "external"), (1, "csfloat")):
                s.add(PriceHistory(asset_type="skin", asset_key="Caja", day=day_ago(days).isoformat(),
                                   price_eur=115, source=source))
        self.assertEqual([round(net, 6) for _, _, net in self.series("Caja", "skin")["points"]], [100, 109.25, 112.7])

    def test_solo_consulta_activos_de_la_cartera(self):
        r = self.client.get("/api/historico", params={"asset_type": "crypto", "asset_key": "bitcoin"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.net.urls, [])


class ImporterTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch("builtins.print"))

    def test_sin_csv_no_borra_la_cartera(self):
        self.skin()
        self.assertEqual(importar_datos.main([str(FOLDER / "no.csv"), "--reemplazar"]), 1)
        self.assertEqual(len(self.portfolio()["skins"]), 1)

    def test_simula_por_defecto_y_reemplaza_si_se_pide(self):
        self.skin()
        path = FOLDER / "datos.csv"
        path.write_text('a,b,Item,d,Cant,Precio\n,,Nueva,,3,"1.234,50 €"\n', encoding="utf-8")
        self.assertEqual(importar_datos.main([str(path)]), 0)
        self.assertEqual(self.portfolio()["skins"][0]["market_hash_name"], "Caja")
        self.assertEqual(importar_datos.main([str(path), "--reemplazar"]), 0)
        skin = self.portfolio()["skins"][0]
        self.assertEqual((skin["market_hash_name"], skin["amount"], skin["buy_price_eur"]), ("Nueva", 3, 1234.5))

    def test_formatos_de_precio(self):
        for raw, value in {"1,234.56": 1234.56, "1.234,56€": 1234.56, "12,50": 12.5, "$1,234": 1234, "7": 7}.items():
            self.assertEqual(importar_datos.parse_price(raw), value)


if __name__ == "__main__":
    unittest.main()
