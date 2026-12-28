"""Reglas de cálculo sin base de datos, red ni reloj: cada una se comprueba con números."""
import json
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

from dominio.comisiones import after_fee
from dominio.compras import same_purchase, unit_cost_eur, usd_price, whole_units
from dominio.decimales import exact
from dominio.errores import Invalid
from dominio.precios import expired_markets, filter_anomaly, is_abrupt, pick_skin_price
from dominio.valoracion import Valuation, percentage, total, value_position
from dominio.ventas import amount_received, check_sale, sell

NOW = datetime(2026, 1, 31, 12)


class PurchaseTests(unittest.TestCase):
    def test_coste_unitario_con_el_cambio_de_la_compra(self):
        self.assertEqual(unit_cost_eur(D(100), D("0.8"), D("0.9")), 80)
        self.assertEqual(unit_cost_eur(D(100), None, D("0.9")), 90)

    def test_lo_pagado_en_euros_se_pasa_a_dolares(self):
        self.assertEqual(usd_price(D(100), D("0.8")), 125)

    def test_las_skins_no_se_dividen(self):
        self.assertEqual(whole_units(D("3.0")), 3)
        for amount in (D(0), D("0.5"), D("2.7"), D(-1)):
            with self.subTest(amount), self.assertRaises(Invalid):
                whole_units(amount)

    def test_misma_compra(self):
        skin = {"market_hash_name": "Caja", "wear": None, "float_value": None, "buy_price": D(1) / 3, "buy_date": None}
        self.assertTrue(same_purchase("skin", skin, {**skin, "wear": "", "buy_price": exact(1 / 3)}))
        self.assertFalse(same_purchase("skin", skin, {**skin, "buy_price": D("0.3333333333")}))
        self.assertFalse(same_purchase("skin", {**skin, "float_value": 0.0}, skin))
        coin = {"coin_id": "btc", "symbol": "BTC", "buy_price": D(100), "paid_price_eur": None, "buy_fx_rate": D("0.9"),
                "buy_fx_estimated": False, "buy_date": "2024-01-02"}
        self.assertFalse(same_purchase("crypto", coin, {**coin, "buy_fx_rate": D("0.8")}))
        # La app rellena sola el cambio que falta: no es una edición
        self.assertTrue(same_purchase("crypto", coin, {**coin, "buy_fx_rate": None, "buy_fx_estimated": None}))


class ValuationTests(unittest.TestCase):
    def test_posicion_con_precio(self):
        v = value_position(price_eur=D(135), unit_cost=D(80), amount=D(2), fee_eur=D(4))
        self.assertEqual((v.invested, v.value, v.profit), (164, 270, 106))
        self.assertAlmostEqual(v.profit_percentage, D("64.634"), 3)

    def test_sin_precio_vale_lo_que_costo(self):
        self.assertEqual(value_position(D(0), D(10), 2, D(1)), Valuation(21, 21))

    def test_un_regalo_no_tiene_porcentaje(self):
        self.assertEqual(value_position(D(5), D(0), 1, D(0)).profit_percentage, 0)

    def test_total_y_peso(self):
        self.assertEqual(total([Valuation(10, 15), Valuation(20, 15)]), Valuation(30, 30))
        self.assertEqual(total([]), Valuation(0, 0))
        self.assertEqual((percentage(D(25), D(200)), percentage(D(1), D(0))), (12.5, 0))


class SaleTests(unittest.TestCase):
    def test_parcial_reparte_la_comision_de_compra(self):
        s = sell(held=4, lot_fee=D(8), unit_cost=D(10), amount=1, unit_price=D(20), sell_fee=D(1))
        self.assertEqual((s.pnl, s.pnl_percentage, s.fees), (7, D("58.33"), 3))
        self.assertEqual((s.taken_amount, s.taken_fee, s.remaining_amount, s.remaining_fee), (1, 2, 3, 6))
        self.assertFalse(s.closes)

    def test_total_se_lleva_la_compra_entera(self):
        s = sell(held=4, lot_fee=D(2), unit_cost=D(10), amount=4, unit_price=D(9), sell_fee=D("0.5"))
        self.assertEqual((s.pnl, s.pnl_percentage, s.fees), (D("-6.5"), D("-15.48"), D("2.5")))
        self.assertEqual((s.closes, s.taken_amount, s.taken_fee, s.remaining_amount, s.remaining_fee), (True, 4, 2, 0, 0))

    def test_un_resto_inapreciable_cierra_la_posicion(self):
        s = sell(held=D(1), lot_fee=D(3), unit_cost=D(1), amount=1 - D("1e-9"), unit_price=D(1), sell_fee=D(0))
        self.assertEqual((s.closes, s.taken_amount, s.taken_fee, s.remaining_amount), (True, 1, 3, 0))

    def test_no_se_vende_mas_de_lo_que_hay(self):
        self.assertEqual(check_sale("crypto", 1 + D("1e-10"), D(1)), 1)  # error de coma flotante al vender todo
        self.assertEqual(check_sale("skin", D(2), 3), 2)
        for tipo, amount, held in (("crypto", D("1.1"), D(1)), ("skin", D(2), 1), ("skin", D("0.5"), 1)):
            with self.subTest(tipo=tipo, amount=amount), self.assertRaises(Invalid):
                check_sale(tipo, amount, held)

    def test_no_se_vende_antes_de_comprar(self):
        self.assertEqual(check_sale("skin", D(1), 1, date(2024, 1, 2), "2024-01-02"), 1)
        with self.assertRaises(Invalid):
            check_sale("skin", D(1), 1, date(2024, 1, 1), "2024-01-02")

    def test_importe_percibido(self):
        self.assertEqual(amount_received(D(144), D("0.5")), 72)


class FeeTests(unittest.TestCase):
    def test_comision_de_cada_mercado(self):
        """Los mismos casos que frontend/src/utils/comisiones.test.ts: el servidor y la página deben coincidir."""
        for case in json.loads(Path(__file__).with_name("comisiones.json").read_text(encoding="utf-8")):
            with self.subTest(case["market"]):
                self.assertAlmostEqual(after_fee(exact(case["price"]), case["market"]), exact(case["net"]), 10)


class PriceTests(unittest.TestCase):
    def test_brusco_en_los_dos_sentidos(self):
        self.assertEqual([is_abrupt(p, 10) for p in (1, 2, 60, 70)], [True, False, False, True])

    def test_limites_del_filtro(self):
        def accepted(new, last, *others):
            return filter_anomaly(new, last, others=others, now=0)[0]

        self.assertEqual(accepted(6.6, 1), 6.6)  # hasta ×6,7 no hace falta confirmarlo
        self.assertEqual(accepted(6.8, 1), 1)
        self.assertEqual(accepted(1.6, 10), 1.6)
        self.assertEqual(accepted(1.4, 10), 10)
        self.assertEqual(accepted(6.8, 1, 2), 6.8)
        self.assertEqual(accepted(6.8, 1, 0, None), 1)  # un mercado sin precio no confirma nada

    def test_sin_otros_mercados_se_confirma_a_la_media_hora(self):
        price, pending = filter_anomaly(1, 10, now=0)
        self.assertEqual((price, pending), (10, {"price": 1, "first_seen": 0}))
        self.assertEqual(filter_anomaly(1.1, 10, pending, now=60), (10, pending))
        self.assertEqual(filter_anomaly(1.1, 10, pending, now=1900), (1.1, None))

    def test_con_otros_mercados_deciden_ellos(self):
        self.assertEqual(filter_anomaly(1, 10, others=[1.2], now=0), (1, None))
        _, pending = filter_anomaly(1, 10, others=[9], now=0)
        self.assertEqual(filter_anomaly(1, 10, pending, others=[9], now=9999)[0], 10)

    def test_primera_lectura(self):
        def accepted(new, *others):
            return filter_anomaly(new, None, others=others, now=0)[0]

        self.assertEqual([accepted(1), accepted(1, 10), accepted(10, 1)], [1, 1, None])
        self.assertEqual([accepted(1, 10, 100), accepted(10, 1, 100), accepted(100, 1, 10)], [1, None, None])
        self.assertIsNone(accepted(1, 10, 11))  # dos mercados de acuerdo desmienten al barato

    def test_orden_de_los_mercados(self):
        self.assertEqual(pick_skin_price(3, 4, {"a": 5}, 6), (3, "csfloat"))
        self.assertEqual(pick_skin_price(None, 4, {"a": 5}, 6), (4, "steam"))
        self.assertEqual(pick_skin_price(None, None, {"a": 1, "b": 2, "c": 99}, 6), (2, "external"))
        self.assertEqual(pick_skin_price(None, None, {}, 6), (6, "external"))
        self.assertEqual(pick_skin_price(None, None, None), (0, "none"))

    def test_csfloat_caducado_cede_solo_ante_un_precio_reciente(self):
        dates = {"csfloat": NOW - timedelta(days=7, seconds=1), "steam": NOW - timedelta(days=7)}
        expired = expired_markets(dates, NOW)
        self.assertEqual(expired, {"csfloat"})
        self.assertEqual(pick_skin_price(3, 4, {}, expired=expired), (4, "steam"))
        self.assertEqual(pick_skin_price(3, 4, {}, expired={"csfloat", "steam"}), (3, "csfloat"))
        self.assertEqual(pick_skin_price(3, None, {"a": 5}, expired={"csfloat", "a"}), (3, "csfloat"))


if __name__ == "__main__":
    unittest.main()
