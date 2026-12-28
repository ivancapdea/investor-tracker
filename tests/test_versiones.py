"""Una página con datos antiguos no puede editar, vender ni borrar lo que ha cambiado desde que se cargó."""
import unittest
from datetime import date
from decimal import Decimal as D
from unittest import mock

from tests.base import AppTestCase, SessionLocal, ps  # primero: elige la base de datos temporal

from database import CryptoInvestment, RealizedTrade, SkinInvestment, StablecoinBalance


class VersionTests(AppTestCase):
    def version(self, model, item):
        return self.get(model, item).version

    def sell(self, kind, item, amount, version):
        return self.client.post(f"/api/inversiones/{kind}/{item}/vender",
                                json={"amount_sold": amount, "sell_price": 20, "version": version})

    def edit(self, kind, item, version, **changes):
        return self.client.put(f"/api/inversiones/{kind}/{item}",
                               json={"amount": 1, "buy_price": 10, "version": version, **changes})

    def assertConflict(self, response):
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("ha cambiado desde que se cargó la página", response.json()["detail"])

    def test_la_pagina_recibe_la_version_de_cada_registro(self):
        self.crypto(), self.skin(), self.add(StablecoinBalance, symbol="USDT", amount=1)
        data = self.portfolio()
        versions = {data[kind][0]["version"] for kind in ("cryptos", "skins", "stablecoins")}
        self.assertEqual(len(versions), 3)
        self.assertTrue(all(versions))

    def test_editar_tras_vender_no_devuelve_unidades_vendidas(self):
        item = self.crypto(amount=1)
        old = self.version(CryptoInvestment, item)
        self.assertEqual(self.sell("crypto", item, 0.4, old).status_code, 200)
        self.assertConflict(self.edit("crypto", item, old))
        self.assertEqual(self.get(CryptoInvestment, item).amount, D("0.6"))

    def test_una_venta_repetida_desde_la_misma_pagina_no_se_registra(self):
        item = self.skin(amount=3)
        old = self.version(SkinInvestment, item)
        self.assertEqual(self.sell("skin", item, 1, old).status_code, 200)
        self.assertConflict(self.sell("skin", item, 1, old))
        with SessionLocal() as s:
            self.assertEqual(s.query(RealizedTrade).count(), 1)

    def test_borrar_lo_que_se_ha_editado(self):
        item = self.skin(amount=3)
        old = self.version(SkinInvestment, item)
        self.assertEqual(self.edit("skin", item, old, amount=2).status_code, 200)
        self.assertConflict(self.client.delete(f"/api/inversiones/skin/{item}?version={old}"))
        new = self.version(SkinInvestment, item)
        self.assertEqual(self.client.delete(f"/api/inversiones/skin/{item}?version={new}").status_code, 200)

    def test_las_fechas_se_guardan_todas_o_ninguna(self):
        same, edited = self.crypto(), self.crypto()
        dates = [{"id": i, "buy_date": "2024-01-02", "version": self.version(CryptoInvestment, i)} for i in (same, edited)]
        self.edit("crypto", edited, dates[1]["version"], amount=2)
        r = self.client.put("/api/inversiones/fechas-compra", json={"fechas": dates})
        self.assertConflict(r)
        self.assertIsNone(self.get(CryptoInvestment, same).buy_date)

    def test_deshacer_una_venta_cambia_la_version(self):
        item = self.crypto(amount=2)
        self.sell("crypto", item, 1, self.version(CryptoInvestment, item))
        old = self.version(CryptoInvestment, item)
        trade = self.portfolio()["realized_trades"][0]
        self.client.post(f"/api/realized-trades/{trade['id']}/deshacer", json={"sale_ref": trade["sale_ref"]})
        self.assertConflict(self.edit("crypto", item, old))

    def test_un_id_reutilizado_es_otra_compra(self):
        item = self.skin()
        old = self.version(SkinInvestment, item)
        self.client.delete(f"/api/inversiones/skin/{item}?version={old}")
        self.assertEqual(self.skin(), item)  # SQLite reutiliza el último ID
        self.assertConflict(self.client.delete(f"/api/inversiones/skin/{item}?version={old}"))

    def test_actualizar_el_precio_no_cambia_la_version(self):
        item = self.crypto(coin_id="bitcoin", coingecko_id="bitcoin")
        old = self.version(CryptoInvestment, item)
        self.net.coins = {"bitcoin": {"usd": 200, "eur": 180}}
        ps.start_refresh("crypto", force=True)
        self.wait_idle()
        self.assertEqual(self.get(CryptoInvestment, item).last_price_usd, 200)
        self.assertEqual(self.version(CryptoInvestment, item), old)

    def test_guardar_sin_cambios_no_cambia_la_version(self):
        item = self.skin()
        old = self.version(SkinInvestment, item)
        self.assertEqual(self.edit("skin", item, old).status_code, 200)
        self.assertEqual(self.version(SkinInvestment, item), old)

    def test_una_venta_mientras_se_consulta_el_cambio(self):
        """La consulta del cambio va antes de bloquear la base: lo vendido entretanto se detecta al guardar."""
        for edit_dates in (False, True):
            with self.subTest(edit_dates=edit_dates):
                item = self.crypto(amount=1)
                old = self.version(CryptoInvestment, item)

                def rates(days):
                    self.assertEqual(self.sell("crypto", item, 0.4, old).status_code, 200)
                    return {day: 0.8 for day in days}

                with mock.patch("casos_de_uso.comun.get_usd_to_eur_rates_on", rates):
                    if edit_dates:
                        r = self.client.put("/api/inversiones/fechas-compra",
                                            json={"fechas": [{"id": item, "buy_date": "2024-01-02", "version": old}]})
                    else:
                        r = self.edit("crypto", item, old, buy_date="2024-01-02")
                self.assertConflict(r)
                self.assertEqual(self.get(CryptoInvestment, item).amount, D("0.6"))

    def test_sin_version_no_se_toca_nada(self):
        item = self.skin()
        url = f"/api/inversiones/skin/{item}"
        with self.without_version():
            for r in (self.client.put(url, json={"amount": 1, "buy_price": 1}), self.client.delete(url),
                      self.client.post(f"{url}/vender", json={"amount_sold": 1, "sell_price": 1}),
                      self.client.put("/api/inversiones/fechas-compra",
                                      json={"fechas": [{"id": item, "buy_date": date.today().isoformat()}]})):
                self.assertEqual(r.status_code, 422)

    def test_monedas_estables(self):
        item = self.add(StablecoinBalance, symbol="USDT", amount=10)
        old = self.version(StablecoinBalance, item)
        body = {"symbol": "USDT", "amount": 20, "version": old}
        self.assertEqual(self.client.put(f"/api/estables/{item}", json=body).status_code, 200)
        self.assertConflict(self.client.put(f"/api/estables/{item}", json={**body, "amount": 5}))
        self.assertConflict(self.client.delete(f"/api/estables/{item}?version={old}"))
        self.assertEqual(self.get(StablecoinBalance, item).amount, 20)


if __name__ == "__main__":
    unittest.main()
