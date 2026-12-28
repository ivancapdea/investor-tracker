"""Conversión de las tablas antiguas al libro. Congelada: no cambia aunque cambie el resto de la aplicación."""
import itertools
import unittest
from datetime import datetime
from decimal import Decimal as D

from dominio.libro import Movement, read
from dominio.migracion_v1 import MigrationError, movements_from_v1, quotes_from_v1

NOW = datetime(2026, 1, 31, 12)
COIN = dict(coin_id="btc", symbol="BTC", amount=D("0.5"), buy_price=D(100), paid_price_eur=None, buy_fx_rate=D("0.8"),
            buy_fx_estimated=False, buy_date="2024-01-02", fee_eur=D(2), coingecko_id="bitcoin", last_price_usd=D(150),
            last_price_eur=D(135), prices_updated_at=NOW, price_changes_json='{"1d": 2}')
SKIN = dict(market_hash_name="AWP Asiimov", wear="Field-Tested", float_value=0.2, amount=3, buy_price=D(10), buy_date=None,
            fee_eur=None, last_csfloat_price=D(12), last_steam_price=D(15), last_skinport_price=None, external_prices_json=None,
            pending_prices_json=None, price_dates_json='{"csfloat": "2026-01-30T10:00:00"}', prices_updated_at=NOW)
TRADE = dict(asset_type="crypto", asset_name="BTC", detail="btc", amount_sold=D("0.25"), buy_price_eur=D(80), sell_price_eur=D(100),
             pnl_eur=D(3), pnl_percentage=D(14), sold_at=datetime(2024, 3, 1, 9, 30), buy_date="2024-01-02", fees_eur=D(2), undo=None)
UNDO = {k: COIN[k] for k in ("coin_id", "symbol", "buy_price", "paid_price_eur", "buy_fx_rate", "buy_fx_estimated", "buy_date",
                             "coingecko_id")} | dict(amount=D("0.25"), fee_eur=D(1))


class MigrationV1Tests(unittest.TestCase):
    def convert(self, cryptos=(), skins=(), trades=(), **options):
        ids = (f"id{n}" for n in itertools.count(1))
        movements, changed = movements_from_v1(cryptos, skins, trades, now=NOW, new_id=lambda: next(ids), **options)
        self.assertTrue(all(isinstance(m, Movement) and m.origin == "migration" and m.recorded_at == NOW for m in movements))
        self.changed = changed
        return movements

    def test_cada_compra_es_un_movimiento(self):
        coin, skin = self.convert([COIN], [SKIN])
        self.assertEqual((coin.quantity, coin.unit_price, coin.currency, coin.fee_eur, coin.fx_rate, coin.fx_source, coin.operation_on),
                         (D("0.5"), 100, "USD", 2, D("0.8"), "migration", "2024-01-02"))
        self.assertEqual((skin.market_hash_name, skin.wear, skin.float_value, skin.quantity, skin.unit_price, skin.currency, skin.fee_eur),
                         ("AWP Asiimov", "Field-Tested", 0.2, 3, 10, "EUR", 0))
        self.assertIsNone(skin.fx_source)

    def test_conserva_si_el_cambio_era_estimado_o_faltaba(self):
        estimated, missing = self.convert([{**COIN, "buy_fx_estimated": True}, {**COIN, "buy_fx_rate": None, "buy_fx_estimated": None}])
        self.assertEqual((estimated.fx_source, missing.fx_rate, missing.fx_source), ("estimated", None, None))

    def test_el_cambio_que_faltaba_se_fija_como_estimado(self):
        missing = {**COIN, "buy_fx_rate": None, "buy_fx_estimated": None}
        moves = self.convert([missing, COIN], trades=[TRADE], fx_rate=D("0.9"))
        self.assertEqual([(m.fx_rate, m.fx_source) for m in moves if m.kind == "purchase"],
                         [(D("0.9"), "estimated"), (D("0.8"), "migration"), (D("0.9"), "estimated")])

    def test_una_venta_imposible_detiene_la_migracion(self):
        skin = {**TRADE, "asset_type": "skin", "asset_name": "Caja", "detail": None}
        for trade in ({**TRADE, "amount_sold": D(-2)}, {**TRADE, "amount_sold": D(0)}, {**skin, "amount_sold": D("0.5")}):
            with self.assertRaises(MigrationError):
                self.convert(trades=[trade])

    def test_una_venta_sin_el_cambio_de_su_compra_conserva_su_beneficio_en_euros(self):
        tiny = {**TRADE, "buy_price_eur": D(0), "sell_price_eur": D(0), "pnl_eur": D(0), "fees_eur": D(0)}
        buy, _ = self.convert(trades=[{**tiny, "undo": {**UNDO, "buy_price": D("0.001"), "buy_fx_rate": None, "fee_eur": D(0)}}])
        self.assertEqual(buy.currency, "EUR")

    def test_lo_pagado_en_euros(self):
        [coin] = self.convert([{**COIN, "paid_price_eur": D(80)}])
        self.assertEqual((coin.unit_price, coin.currency), (80, "EUR"))

    def test_una_venta_con_datos_para_deshacerla(self):
        buy, sale = self.convert(trades=[{**TRADE, "undo": UNDO}])
        [lot] = read([buy, sale]).values()
        self.assertEqual((lot.amount, lot.buy_price, lot.cost_eur(D(1)), buy.fee_eur, sale.fee_eur), (0, 100, 80, 1, 1))
        self.assertEqual(lot.sales[0].result(D(1)).pnl, 3)
        self.assertEqual((sale.operation_at, sale.operation_on), (datetime(2024, 3, 1, 9, 30), "2024-03-01"))
        self.assertEqual(self.changed, 0)

    def test_una_venta_antigua_sin_datos_para_deshacerla(self):
        skin = {**TRADE, "asset_type": "skin", "asset_name": "AWP | Asiimov (Field-Tested)", "detail": "Field-Tested", "amount_sold": D(1),
                "pnl_eur": D(18)}
        for lot in read(self.convert(trades=[TRADE, skin])).values():
            with self.subTest(lot.asset_type):
                result = lot.sales[0].result(D(1))
                self.assertEqual((lot.amount, result.unit_cost, result.unit_price, result.fees), (0, 80, 100, 2))
                self.assertEqual((lot.data.fee_eur, lot.buy_date), (0, "2024-01-02"))
        self.assertEqual(self.changed, 0)

    def test_si_los_datos_para_deshacerla_no_cuadran_vale_lo_que_mostraba(self):
        [lot] = read(self.convert(trades=[{**TRADE, "undo": {**UNDO, "buy_price": D(90)}}])).values()
        self.assertEqual((lot.sales[0].result(D(1)).pnl, lot.cost_eur(D(1))), (3, 80))
        self.assertEqual(self.changed, 0)

    def test_avisa_de_las_ventas_que_no_cuadraban_ni_con_sus_datos(self):
        self.convert(trades=[{**TRADE, "pnl_eur": D(50)}, TRADE])
        self.assertEqual(self.changed, 1)

    def test_el_mediodia_exacto_era_una_fecha_sin_hora(self):
        [_, sale] = self.convert(trades=[{**TRADE, "sold_at": datetime(2024, 3, 1, 12)}])
        self.assertEqual((sale.operation_at, sale.operation_on), (None, "2024-03-01"))
        [_, sale] = self.convert(trades=[{**TRADE, "sold_at": None}])
        self.assertEqual((sale.operation_at, sale.operation_on), (None, None))

    def test_una_compra_que_no_da_las_mismas_cifras_detiene_la_migracion(self):
        with self.assertRaises(MigrationError):
            self.convert([{**COIN, "amount": D(0)}])

    def test_cotizaciones_una_por_activo(self):
        old = datetime(2026, 1, 1)
        other = {**COIN, "symbol": " btc", "last_price_eur": D(1), "last_price_usd": D(1), "prices_updated_at": old}
        rows = quotes_from_v1([other, COIN, {**COIN, "coin_id": "nueva", "coingecko_id": None, "last_price_usd": None,
                                             "last_price_eur": None, "prices_updated_at": None}], [])
        self.assertEqual([(q["asset_key"], q["price_eur"], q["coingecko_id"]) for q in rows], [("BTC:btc", 135, "bitcoin")])

    def test_de_cada_mercado_el_dato_mas_reciente(self):
        second = {**SKIN, "market_hash_name": "AWP | Asiimov", "last_csfloat_price": D(11), "last_steam_price": None,
                  "price_dates_json": '{"csfloat": "2026-01-31T10:00:00"}', "external_prices_json": '{"Skinport": 9}',
                  "pending_prices_json": '{"steam": {"price": 99, "first_seen": 5}}', "prices_updated_at": datetime(2026, 1, 30)}
        for lots in ([SKIN, second], [second, SKIN]):
            [q] = quotes_from_v1([], lots)
            self.assertEqual((q["asset_key"], q["csfloat_price"], q["steam_price"], q["updated_at"]),
                             ("AWP | Asiimov (Field-Tested)", 11, 15, NOW))
            self.assertEqual((q["external_prices_json"], q["price_dates_json"], q["pending_prices_json"]),
                             ('{"Skinport": 9}', '{"csfloat": "2026-01-31T10:00:00"}', '{"steam": {"price": 99, "first_seen": 5}}'))


if __name__ == "__main__":
    unittest.main()
