"""Precio de las skins: lecturas disparatadas, mercados que dejan de responder y varias compras iguales."""
import json
from datetime import datetime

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
            return [(r.price_eur, r.source) for r in s.query(PriceHistory)]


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


class FilterTests(AppTestCase):
    def test_limites(self):
        def accepted(new, last, *others):
            return api_manager.filter_anomaly(new, last, "x", others=others, now=0)[0]

        self.assertEqual(accepted(6.6, 1), 6.6)  # hasta ×6,7 no hace falta confirmarlo
        self.assertEqual(accepted(6.8, 1), 1)
        self.assertEqual(accepted(1.6, 10), 1.6)
        self.assertEqual(accepted(1.4, 10), 10)
        self.assertEqual(accepted(6.8, 1, 2), 6.8)
        self.assertEqual(accepted(6.8, 1, 0, None), 1)  # un mercado sin precio no confirma nada
