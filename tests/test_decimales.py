"""Importes y cantidades exactos: qué se guarda, cómo se redondea y qué pasa por la API."""
import json
import unittest
from decimal import Decimal as D

from tests.base import AppTestCase, SessionLocal, database  # primero: elige la base de datos temporal

from database import CryptoInvestment, PriceAlert, RealizedTrade, SkinInvestment, StablecoinBalance
from dominio.decimales import as_text, exact, json_number, same_when_sent, shown

LONG = "1234.123456789012345678"  # 22 cifras: no caben en un float


class NumberTests(unittest.TestCase):
    def test_un_float_vale_lo_que_se_escribio(self):
        self.assertEqual(exact(0.1) + exact(0.2), D("0.3"))
        self.assertEqual([as_text(exact(v)) for v in (1e-7, 80.0, 3, "0.50", D("1E+3"), 0.0)],
                         ["0.0000001", "80", "3", "0.5", "1000", "0"])

    def test_se_guardan_18_decimales_con_redondeo_al_par(self):
        self.assertEqual(as_text(exact(D(1) / 3)), "0." + "3" * 18)
        self.assertEqual(exact("0.0000000000000000005"), 0)
        self.assertEqual(exact("0.0000000000000000015"), D("0.000000000000000002"))
        self.assertEqual(exact("99999999999999999999.5"), D("99999999999999999999.5"))

    def test_el_medio_centimo_se_muestra_hacia_arriba(self):
        self.assertEqual([shown(D(v)) for v in ("2.675", "2.665", "-2.675", "2.6749")],
                         [D("2.68"), D("2.67"), D("-2.68"), D("2.67")])
        self.assertEqual(shown(D("0.12345"), 4), D("0.1235"))

    def test_json_sin_perder_cifras(self):
        self.assertEqual(json_number(D("0.1")), 0.1)
        self.assertEqual(json_number(D(LONG)), LONG)

    def test_reconoce_lo_que_la_pagina_devuelve_sin_tocar(self):
        self.assertTrue(same_when_sent(exact(float(D(LONG))), D(LONG)))
        self.assertFalse(same_when_sent(D("1234.1234567"), D(LONG)))


class StorageTests(AppTestCase):
    def test_ninguna_columna_de_dinero_o_cantidad_es_float(self):
        floats = {f"{t.name}.{c.name}" for t in database.Base.metadata.tables.values() for c in t.columns
                  if isinstance(c.type, database.Float)}
        # El desgaste de una skin y la variación en % de un aviso no son ni dinero ni cantidad
        self.assertEqual(floats, {"skin_investments.float_value", "alert_events.change_pct"})

    def test_se_guarda_como_texto_y_se_lee_exacto(self):
        lot = self.crypto(amount=D(LONG), buy_price=1e-7)
        with SessionLocal() as s:
            [row] = s.execute(database.text("select amount, typeof(amount), buy_price from crypto_investments"))
        self.assertEqual(tuple(row), (LONG, "text", "0.0000001"))
        self.assertEqual(self.get(CryptoInvestment, lot).amount, D(LONG))

    def test_el_valor_es_exacto_desde_que_se_asigna(self):
        lot = CryptoInvestment(amount=0.1, fee_eur=None)
        lot.amount += D("0.2")
        self.assertEqual((lot.amount, lot.fee_eur), (D("0.3"), None))

    def test_vender_en_partes_no_deja_restos(self):
        lot = self.crypto(amount=0.3, fee_eur=1)
        for amount in (0.1, 0.1):
            self.client.post(f"/api/inversiones/crypto/{lot}/vender", json={"amount_sold": amount, "sell_price": 1})
        self.assertEqual(self.get(CryptoInvestment, lot).amount, D("0.1"))
        r = self.client.post(f"/api/inversiones/crypto/{lot}/vender", json={"amount_sold": 0.1, "sell_price": 1})
        self.assertEqual(r.json()["remaining_amount"], 0)
        with SessionLocal() as s:
            self.assertEqual(sum(exact(json.loads(t.undo_json)["fee_eur"]) for t in s.query(RealizedTrade)), 1)

    def test_la_api_devuelve_numeros(self):
        self.crypto(amount=0.1, buy_price=100)
        self.skin()
        self.client.post("/api/estables", json={"symbol": "USDT", "amount": 10.1})
        data = self.portfolio()
        for value in (data["cryptos"][0]["amount"], data["skins"][0]["buy_price_eur"], data["stablecoins"][0]["value_eur"],
                      data["usd_eur_rate"], self.client.get("/api/resumen").json()["total_value_eur"]):
            self.assertIsInstance(value, (int, float))
        self.assertEqual(data["cryptos"][0]["amount"], 0.1)

    def test_la_copia_json_conserva_todas_las_cifras(self):
        self.crypto(amount=D(LONG))
        self.crypto(amount=0.5)
        self.add(StablecoinBalance, symbol="USDT", amount=D(LONG))
        copy = self.client.get("/api/export/json").json()
        self.assertEqual([c["amount"] for c in copy["crypto_investments"]], [LONG, 0.5])
        self.assertEqual(self.client.post("/api/import/json", json=copy).status_code, 200)
        with SessionLocal() as s:
            self.assertEqual([c.amount for c in s.query(CryptoInvestment)], [D(LONG), D("0.5")])
            self.assertEqual(s.query(StablecoinBalance).one().amount, D(LONG))

    def test_deshacer_devuelve_lo_vendido_exacto(self):
        lot = self.crypto(amount=D(LONG), buy_price=D(LONG), fee_eur=1)
        self.client.post(f"/api/inversiones/crypto/{lot}/vender", json={"amount_sold": 0.7, "sell_price": 1})
        trade = self.portfolio()["realized_trades"][0]
        r = self.client.post(f"/api/realized-trades/{trade['id']}/deshacer", json={"sale_ref": trade["sale_ref"]})
        self.assertEqual(r.json()["result"], "merged")
        after = self.get(CryptoInvestment, lot)
        self.assertEqual((after.amount, after.fee_eur), (D(LONG), 1))

    def test_las_alertas_se_ordenan_por_precio_y_no_como_texto(self):
        for target in (100, 9, 20.5):
            self.add(PriceAlert, asset_type="skin", asset_key="Caja", asset_name="Caja", direction="up", target_eur=target)
        self.assertEqual([a["target_eur"] for a in self.client.get("/api/alertas").json()["alerts"]], [9, 20.5, 100])

    def test_cantidades_fuera_de_rango(self):
        for amount in (1e-19, 1e21, 0, -1):
            with self.subTest(amount):
                r = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=amount, buy_price=1)
                self.assertEqual(r.status_code, 422)
        self.assertEqual(self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1e-18, buy_price=1).status_code, 201)


class RoundingTests(AppTestCase):
    def sell(self, kind, lot, amount, price):
        return self.client.post(f"/api/inversiones/{kind}/{lot}/vender", json={"amount_sold": amount, "sell_price": price})

    def test_el_beneficio_se_guarda_sin_redondear(self):
        lot = self.skin(amount=5, buy_price=1, fee_eur=0.00005)
        for _ in range(4):  # cada venta gana 0,00399: redondeadas al guardar sumarían 0
            self.assertEqual(self.sell("skin", lot, 1, 1.004).status_code, 200)
        with SessionLocal() as s:
            [trade, *_] = s.query(RealizedTrade)
        self.assertEqual((trade.pnl_eur, trade.fees_eur), (D("0.00399"), D("0.00001")))
        self.assertEqual(trade.pnl_percentage, exact(D("0.00399") / D("1.00001") * 100))
        self.assertAlmostEqual(sum(t["pnl_eur"] for t in self.portfolio()["realized_trades"]), 0.01596, 12)
        self.assertEqual(self.client.get("/api/resumen").json()["total_realized_pnl_eur"], 0.02)

    def test_la_pagina_recibe_las_posiciones_sin_redondear(self):
        for _ in range(3):
            self.skin(buy_price=0.004, last_csfloat_price=0.01, fee_eur=0.0004)
        skins = self.portfolio()["skins"]
        self.assertAlmostEqual(sum(s["total_invested_eur"] for s in skins), 0.0132, 12)
        self.assertAlmostEqual(sum(s["pnl_eur"] for s in skins), 0.0168, 12)

    def test_el_csv_va_redondeado(self):
        self.crypto(amount=D(1) / 3, buy_price=100, buy_fx_rate=1, last_price_usd=200, last_price_eur=D(400) / 3)
        self.skin(buy_price=0.125, fee_eur=0.0049, last_csfloat_price=0.13)
        self.add(StablecoinBalance, symbol="USDT", amount=D("0.33"))
        lines = self.client.get("/api/export/csv").text.splitlines()
        self.assertIn(",33.33,133.3333333333,44.44,11.11,33.33", lines[1])
        self.assertIn(",0.33,", lines[2])
        self.assertIn(",0.3,0.9,0.3,", lines[2])
        self.assertIn(",0.0049,0.13,0.13,0.13,0.0,0.08", lines[3])

    def test_solo_se_cierra_lo_que_se_vende_entero(self):
        lot = self.crypto(amount=1)
        self.assertEqual(self.sell("crypto", lot, 1 + 1e-10, 1).status_code, 400)
        self.assertEqual(self.sell("crypto", lot, 1 - 1e-9, 1).json()["remaining_amount"], 1e-9)
        self.assertEqual(self.get(CryptoInvestment, lot).amount, D("1e-9"))

    def test_vender_y_deshacer_una_parte_minima_de_una_cantidad_enorme(self):
        lot = self.crypto(amount=10**12)
        self.assertEqual(self.sell("crypto", lot, 1e-18, 1).status_code, 200)
        self.assertEqual(self.get(CryptoInvestment, lot).amount, D("999999999999.999999999999999999"))
        trade = self.portfolio()["realized_trades"][0]
        self.client.post(f"/api/realized-trades/{trade['id']}/deshacer", json={"sale_ref": trade["sale_ref"]})
        self.assertEqual(self.get(CryptoInvestment, lot).amount, 10**12)

    def test_vender_todo_lo_que_muestra_la_pagina_cierra_la_posicion(self):
        for held in (LONG, "0.123456789012345678", "0.123456789012345612"):
            with self.subTest(held):
                lot = self.crypto(amount=D(held))
                shown_amount = self.portfolio()["cryptos"][0]["amount"]
                self.assertEqual(self.sell("crypto", lot, shown_amount, 1).json()["remaining_amount"], 0)
                self.assertIsNone(self.get(CryptoInvestment, lot))
                with SessionLocal() as s:
                    self.assertEqual(s.query(RealizedTrade).order_by(RealizedTrade.id.desc()).first().amount_sold, D(held))


if __name__ == "__main__":
    unittest.main()
