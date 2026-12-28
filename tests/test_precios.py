"""Precio de las skins: lecturas disparatadas, mercados que dejan de responder y varias compras iguales."""
import json
from datetime import datetime, timedelta

from tests.base import AppTestCase  # primero: elige la base de datos temporal

import api_manager
from database import AlertEvent, PriceAlert, PriceHistory, SessionLocal, SkinInvestment
from services import alerts, portfolio_service as ps


class SkinPriceTestCase(AppTestCase):
    def read(self, csfloat=None, steam=None, skinport=None, minutes=0):
        """Refresco completo con esos precios en EUR; None = el mercado no responde."""
        ps.api_client = api_manager.APIManager()  # sin lo leído antes en memoria
        self.net.csfloat = None if csfloat is None else csfloat / 0.9 * 100
        self.net.steam = None if steam is None else float(steam)
        self.net.series.pop("Skinport", None)
        if skinport is not None:
            self.net.series["Skinport"] = lambda url, params: [{"market_hash_name": "Caja", "min_price": skinport}]
        self.forward(minutes)
        ps.refresh_skin_prices(force=True)

    def forward(self, minutes):
        """Adelanta el reloj: las lecturas pendientes se anotaron hace ese tiempo."""
        with SessionLocal.begin() as s:
            for row in s.query(SkinInvestment).filter(SkinInvestment.pending_prices_json.isnot(None)):
                pending = json.loads(row.pending_prices_json)
                for reading in pending.values():
                    reading["first_seen"] -= minutes * 60
                row.pending_prices_json = json.dumps(pending)

    def value(self, item):
        skin = next(s for s in self.portfolio()["skins"] if s["id"] == item)
        return skin["price_real_eur"], skin["price_source"]

    def history(self):
        with SessionLocal() as s:
            return [(float(r.price_eur), r.source) for r in s.query(PriceHistory)]


class AbsurdPriceTests(SkinPriceTestCase):
    def test_un_anuncio_absurdo_no_cambia_valor_historico_ni_alertas(self):
        item = self.skin(last_csfloat_price=1, last_steam_price=1.2, prices_updated_at=datetime.utcnow())
        self.add(PriceAlert, asset_type="skin", asset_key="Caja", asset_name="Caja", direction="up", target_eur=50)
        for minutes in (0, 31, 600):  # repetirlo no lo confirma: sigue siendo el mismo anuncio
            self.read(csfloat=9000, steam=1.2, minutes=minutes)
            alerts.check_alerts()
            self.assertEqual(self.value(item), (1, "csfloat"))
        self.assertEqual(self.history(), [])
        with SessionLocal() as s:
            self.assertEqual(s.query(AlertEvent).count(), 0)
            self.assertEqual(s.query(PriceAlert).count(), 1)

    def test_una_subida_real_entra_si_otro_mercado_la_confirma(self):
        item = self.skin(last_csfloat_price=1, last_steam_price=1.2)
        self.read(csfloat=9, steam=11)
        self.assertEqual(self.value(item), (9, "csfloat"))
        self.assertEqual(self.history(), [(9, "csfloat")])
        self.assertIsNone(self.get(SkinInvestment, item).pending_prices_json)

    def test_sin_otro_mercado_una_subida_se_confirma_al_repetirse(self):
        item = self.skin(last_csfloat_price=1)
        self.read(csfloat=9)
        self.assertEqual(self.value(item), (1, "csfloat"))
        self.read(csfloat=9.5, minutes=31)
        self.assertEqual(self.value(item), (9.5, "csfloat"))

    def test_una_caida_tampoco_se_confirma_contra_otro_mercado(self):
        item = self.skin(last_csfloat_price=100, last_steam_price=120)
        for minutes in (0, 31):
            self.read(csfloat=0.9, steam=120, minutes=minutes)
            self.assertEqual(self.value(item), (100, "csfloat"))
        self.read(csfloat=0.9, steam=1.1)
        self.assertEqual(self.value(item), (0.9, "csfloat"))

    def test_la_primera_lectura_se_compara_con_los_demas_mercados(self):
        item = self.skin()
        self.read(csfloat=9000, steam=1.2)
        self.assertEqual(self.value(item), (1.2, "steam"))
        self.assertEqual(self.history(), [(1.2, "steam")])
        self.assertIsNone(self.get(SkinInvestment, item).last_csfloat_price)

    def test_la_primera_lectura_barata_se_descarta_si_dos_mercados_la_desmienten(self):
        item = self.skin()
        self.read(csfloat=0.05, steam=60, skinport=50)
        self.assertEqual(self.value(item), (60, "steam"))

    def test_la_primera_lectura_sin_otro_mercado_se_acepta(self):
        item = self.skin()
        self.read(csfloat=9)
        self.assertEqual(self.value(item), (9, "csfloat"))

    def test_los_demas_mercados_tambien_se_comprueban(self):
        for market, reading in (("last_steam_price", {"steam": 9000}), ("last_skinport_price", {"skinport": 9000})):
            with self.subTest(market), SessionLocal.begin() as s:
                s.query(SkinInvestment).delete()
            item = self.skin(last_steam_price=1.2, last_skinport_price=1, external_prices_json='{"Skinport": 1}')
            before = getattr(self.get(SkinInvestment, item), market)
            self.read(csfloat=1.1, **reading)
            self.assertEqual(getattr(self.get(SkinInvestment, item), market), before)


    def test_una_lectura_guardada_en_memoria_no_se_confirma_a_si_misma(self):
        item = self.skin(last_csfloat_price=10)
        self.read(csfloat=1000)
        ps.api_client.csfloat_cache["Caja"]["timestamp"] -= 1860
        self.forward(31)
        self.net.csfloat = None  # CSFloat ya no responde: solo queda la lectura de antes
        ps.refresh_skin_prices(force=True)
        self.assertEqual(self.value(item), (10, "csfloat"))

    def test_si_ningun_mercado_coincide_vale_el_mas_barato(self):
        item = self.skin()
        self.read(csfloat=1, steam=10, skinport=100)
        self.assertEqual(self.value(item), (1, "csfloat"))


class ExpiredPriceTests(SkinPriceTestCase):
    def dated(self, csfloat_days=None, steam_days=None, **values):
        now = datetime.utcnow()
        dates = {"csfloat": csfloat_days, "steam": steam_days}
        dates = {k: (now - timedelta(days=d)).isoformat() for k, d in dates.items() if d is not None}
        return self.skin(**{"last_csfloat_price": 100, "last_steam_price": 50, "prices_updated_at": now,
                            "price_dates_json": json.dumps(dates), **values})

    def test_un_precio_antiguo_de_csfloat_deja_paso_a_uno_actual(self):
        item = self.dated(csfloat_days=60)
        self.read(steam=50)
        self.assertEqual(self.value(item), (50, "steam"))
        self.assertEqual(self.history(), [(50, "steam")])
        self.assertEqual(self.get(SkinInvestment, item).last_csfloat_price, 100)  # se conserva por si es el único

    def test_el_plazo_es_de_siete_dias(self):
        self.assertEqual(self.value(self.dated(csfloat_days=6.9, steam_days=0)), (100, "csfloat"))
        self.assertEqual(self.value(self.dated(csfloat_days=7.1, steam_days=0)), (50, "steam"))

    def test_si_no_hay_otro_precio_reciente_se_mantiene(self):
        self.assertEqual(self.value(self.dated(csfloat_days=60, steam_days=30)), (100, "csfloat"))
        self.assertEqual(self.value(self.dated(csfloat_days=60, last_steam_price=None)), (100, "csfloat"))

    def test_una_respuesta_antigua_de_steamwebapi_no_es_un_precio_reciente(self):
        item = self.dated(csfloat_days=8, steam_days=8)
        ps.api_client = api_manager.APIManager()
        ps.api_client.steamwebapi_key = "de-prueba"
        ps.api_client.steamwebapi_cache["Caja"] = {"data": {"steam_price": 50, "external_prices": {}}, "timestamp": 0}
        ps.refresh_skin_prices(force=True)
        self.assertEqual(self.value(item), (100, "csfloat"))
        self.assertEqual(self.history(), [])

    def test_vale_cualquier_otro_mercado_reciente(self):
        item = self.dated(csfloat_days=60, steam_days=30, external_prices_json='{"Waxpeer": 42}')
        self.assertEqual(self.value(item), (42, "external"))

    def test_vuelve_a_usarse_al_confirmarse(self):
        item = self.dated(csfloat_days=60)
        self.read(csfloat=70, steam=50)
        self.assertEqual(self.value(item), (70, "csfloat"))

    def test_una_lectura_dudosa_no_renueva_la_fecha(self):
        item = self.dated(csfloat_days=60)
        self.read(csfloat=9000, steam=50)
        self.assertEqual(self.value(item), (50, "steam"))

    def test_sin_fecha_el_plazo_empieza_con_el_primer_refresco(self):
        item = self.skin(last_csfloat_price=100, last_steam_price=50, prices_updated_at=datetime(2020, 1, 1))
        self.read(steam=50)
        self.assertEqual(self.value(item), (100, "csfloat"))
        started = self.get(SkinInvestment, item).price_dates["csfloat"]
        self.assertLess(datetime.utcnow() - started, timedelta(minutes=1))
        self.read(steam=50)
        self.assertEqual(self.get(SkinInvestment, item).price_dates["csfloat"], started)

    def test_un_precio_antiguo_de_otro_mercado_no_desmiente_una_lectura(self):
        item = self.dated(csfloat_days=0, steam_days=30, last_csfloat_price=10, last_steam_price=11)
        self.read(csfloat=90)
        self.assertEqual(self.value(item), (10, "csfloat"))
        self.read(csfloat=90, minutes=31)
        self.assertEqual(self.value(item), (90, "csfloat"))

    def test_cambiar_de_articulo_olvida_las_fechas(self):
        item = self.dated(csfloat_days=60)
        self.client.put(f"/api/inversiones/skin/{item}", json={"amount": 1, "buy_price": 1, "market_hash_name": "Otra"})
        self.wait_idle()
        self.assertEqual(self.get(SkinInvestment, item).price_dates, {})

    def test_la_copia_conserva_las_fechas(self):
        item = self.dated(csfloat_days=60, steam_days=0)
        dates = self.get(SkinInvestment, item).price_dates
        copy = self.client.get("/api/export/json").json()
        self.assertEqual(self.client.post("/api/import/json", json=copy).status_code, 200)
        self.assertEqual(self.get(SkinInvestment, item).price_dates, dates)
        self.assertEqual(self.value(item), (50, "steam"))
        del copy["skin_investments"][0]["price_dates"]  # copia anterior a las fechas
        self.assertEqual(self.client.post("/api/import/json", json=copy).status_code, 200)
        self.assertEqual(self.value(item), (100, "csfloat"))


class SeveralLotsTests(SkinPriceTestCase):
    """Varias compras de la misma skin: el precio es del artículo, no de cada compra."""

    def dated(self, days, **values):
        moment = datetime.utcnow() - timedelta(days=days)
        markets = {"last_csfloat_price": "csfloat", "last_steam_price": "steam"}
        dates = {market: moment.isoformat() for field, market in markets.items() if field in values}
        return self.skin(**{"prices_updated_at": moment, "price_dates_json": json.dumps(dates), **values})

    def test_una_compra_nueva_no_borra_la_referencia_de_la_anterior(self):
        for order in ((0, None), (None, 0)):
            with self.subTest(order), SessionLocal.begin() as s:
                s.query(SkinInvestment).delete()
            lots = [self.skin() if days is None else self.dated(days, last_csfloat_price=100, last_steam_price=110)
                    for days in order]
            self.read(csfloat=0.9)
            self.assertEqual([self.value(item)[0] for item in lots], [100, 100])

    def test_al_consultar_solo_la_compra_nueva_tambien_cuenta_lo_guardado(self):
        old = self.dated(0, last_csfloat_price=100, last_steam_price=110)
        ps.api_client = api_manager.APIManager()
        self.net.csfloat = 100  # 0,90 €
        new = self.post(tipo="skin", market_hash_name="Caja", amount=1, buy_price=90).json()["id"]
        self.assertEqual([self.value(item)[0] for item in (old, new)], [100, 100])

    def test_se_queda_con_el_dato_mas_reciente_de_cada_mercado(self):
        lots = [
            self.dated(3, last_csfloat_price=10, last_steam_price=20),
            self.dated(1, last_csfloat_price=11),
            self.dated(5, last_csfloat_price=12, last_steam_price=25),
        ]
        for order in (lots, lots[::-1]):
            self.read()
            for item in order:
                s = self.get(SkinInvestment, item)
                self.assertEqual((s.last_csfloat_price, s.last_steam_price), (11, 20))
                self.assertEqual({(datetime.utcnow() - d).days for d in s.price_dates.values()}, {1, 3})

    def test_una_compra_nueva_sin_red_usa_el_precio_conocido(self):
        moment = datetime.utcnow() - timedelta(hours=1)
        self.dated(0, last_csfloat_price=100, prices_updated_at=moment)
        new = self.post(tipo="skin", market_hash_name="Caja", amount=1, buy_price=90).json()["id"]
        self.assertEqual(self.value(new), (100, "csfloat"))
        self.assertEqual(self.get(SkinInvestment, new).prices_updated_at, moment)

    def test_un_refresco_lento_no_pisa_otro_mas_reciente(self):
        item = self.dated(1, last_csfloat_price=10)
        ps.api_client = client = api_manager.APIManager()
        query = client.get_unified_skin_prices

        def slow(names, known):
            prices = query(names, known)  # no responde nadie: conserva los 10 €
            client.get_unified_skin_prices = query
            self.net.csfloat = 12 / 0.9 * 100
            ps.refresh_skin_prices(ids=[item], force=True)  # otro refresco empieza después y acaba antes
            return prices

        client.get_unified_skin_prices = slow
        ps.refresh_skin_prices(force=True)
        self.assertEqual(self.value(item), (12, "csfloat"))
        s = self.get(SkinInvestment, item)
        self.assertLess(datetime.utcnow() - s.price_dates["csfloat"], timedelta(minutes=1))
        self.assertLess(datetime.utcnow() - s.prices_updated_at, timedelta(minutes=1))

    def test_todas_las_compras_valen_lo_mismo(self):
        lots = [self.dated(0, last_csfloat_price=10), self.dated(0, last_csfloat_price=10)]
        self.net.csfloat = 1200  # 10,80 €
        ps.api_client = api_manager.APIManager()
        ps.refresh_skin_prices(ids=[lots[0]])
        self.assertEqual([self.value(item)[0] for item in lots], [10.8, 10.8])


class DayChangeTests(SkinPriceTestCase):
    def reference(self, price, source, steam=None):
        day = (datetime.utcnow() - timedelta(days=1)).strftime("%Y-%m-%d")
        with SessionLocal.begin() as s:
            s.add(PriceHistory(asset_type="skin", asset_key="Caja", day=day, price_eur=price, source=source,
                               steam_price_eur=steam))

    def previous(self):
        return self.portfolio()["skins"][0]["previous_price_eur"]

    def test_cambiar_de_mercado_no_es_una_bajada(self):
        self.reference(100, "steam", steam=100)
        self.skin(last_csfloat_price=78, last_steam_price=100, prices_updated_at=datetime.utcnow())
        self.assertIsNone(self.previous())

    def test_el_mismo_mercado_si_se_compara(self):
        self.reference(100, "csfloat", steam=120)
        self.skin(last_csfloat_price=78, last_steam_price=100, prices_updated_at=datetime.utcnow())
        self.assertEqual(self.previous(), 100)

    def test_una_compra_posterior_se_compara_con_lo_pagado(self):
        self.reference(100, "steam", steam=100)
        self.skin(last_csfloat_price=78, buy_price=70, buy_date=f"{datetime.utcnow():%Y-%m-%d}",
                  prices_updated_at=datetime.utcnow())
        self.assertEqual(self.previous(), 70)
