"""El libro de movimientos: qué compras y ventas salen de él. Sin base de datos."""
import unittest
from dataclasses import replace
from datetime import datetime
from decimal import Decimal as D

from dominio.errores import Conflict, Invalid
from dominio.libro import CashFlow, Movement, check, check_disposable, crossings, read, read_flows, sales_change, void, whole_purchase

NOW = datetime(2026, 1, 31, 12)


def move(kind, id, lot="c", target=None, **values):
    base = dict(asset_type="crypto", recorded_at=NOW)
    if kind in ("purchase", "correction"):
        base |= dict(symbol="BTC", coin_id="btc", quantity=D(4), unit_price=D(100), currency="USD", fee_eur=D(8),
                     fx_rate=D("0.8"), fx_source="historical", operation_on="2024-01-02")
    if kind == "sale":
        base |= dict(quantity=D(1), unit_price=D(150), currency="USD", fee_eur=D(1), fx_rate=D("0.9"), operation_on="2024-02-01")
    return Movement(id=id, kind=kind, lot_id=lot, target_id=target, **{**base, **values})


BUY = move("purchase", "c")


class ReadTests(unittest.TestCase):
    def lot(self, *movements):
        return read([BUY, *movements])["c"]

    def test_una_compra(self):
        lot = self.lot()
        self.assertEqual((lot.id, lot.version, lot.symbol, lot.buy_date), ("c", "c", "BTC", "2024-01-02"))
        self.assertEqual((lot.amount, lot.fee_eur, lot.buy_price, lot.paid_price_eur), (4, 8, 100, None))
        self.assertEqual((lot.cost_eur(D(1)), lot.buy_fx_rate, lot.buy_fx_estimated), (80, D("0.8"), False))
        self.assertFalse(lot.sales or lot.trashed)

    def test_una_compra_en_euros_cuesta_lo_pagado(self):
        lot = self.lot(move("correction", "k", target="c", currency="EUR", unit_price=D(100)))
        self.assertEqual((lot.cost_eur(D(1)), lot.paid_price_eur, lot.buy_price), (100, 100, 125))

    def test_sin_cambio_guardado_cuenta_el_actual(self):
        lot = self.lot(move("correction", "k", target="c", fx_rate=None, fx_source=None))
        self.assertEqual((lot.cost_eur(D("0.5")), lot.buy_fx_estimated), (50, False))

    def test_una_venta_se_lleva_su_parte_de_la_comision(self):
        lot = self.lot(move("sale", "v"))
        [sale] = lot.sales
        result = sale.result(D(1))
        self.assertEqual((lot.amount, lot.fee_eur, lot.version), (3, 6, "v"))
        self.assertEqual((result.unit_cost, result.unit_price, result.fees), (80, 135, 3))
        self.assertEqual((result.pnl, result.pnl_percentage), (52, D(52) / 82 * 100))  # 135 - 1 - (80 + 2)

    def test_las_partes_suman_siempre_el_total(self):
        third = D("0.333333333333333333")
        sales = [move("sale", f"v{n}", quantity=q) for n, q in enumerate((third, third, 4 - 2 * third))]
        lot = self.lot(*sales)
        self.assertEqual((sum(s.buy_fee for s in lot.sales), lot.fee_eur, lot.amount), (8, 0, 0))

    def test_anular_una_venta_devuelve_las_unidades(self):
        lot = self.lot(move("sale", "v"), move("void", "a", target="v"))
        self.assertEqual((lot.amount, lot.fee_eur, lot.sales, lot.version), (4, 8, (), "a"))

    def test_vale_la_ultima_correccion_no_anulada(self):
        first, second = move("correction", "k1", target="c", unit_price=D(90)), move("correction", "k2", target="c", unit_price=D(70))
        self.assertEqual(self.lot(first, second).buy_price, 70)
        self.assertEqual(self.lot(first, second, move("void", "a", target="k2")).buy_price, 90)

    def test_corregir_la_compra_recalcula_sus_ventas(self):
        sale = move("sale", "v")
        fixed = self.lot(sale, move("correction", "k", target="c", unit_price=D(50)))
        self.assertEqual((fixed.amount, fixed.sales[0].result(D(1)).pnl), (3, 92))
        self.assertEqual(sales_change(self.lot(sale), fixed, D(1)), (1, 52, 92))
        self.assertIsNone(sales_change(self.lot(sale), self.lot(sale), D(1)))
        self.assertIsNone(sales_change(self.lot(), self.lot(move("correction", "k", target="c", unit_price=D(50))), D(1)))

    def test_corregir_una_venta(self):
        fixed = self.lot(move("sale", "v"), move("correction", "k", target="v", quantity=D(2), unit_price=D(150), fx_rate=D("0.9"), fee_eur=D(1)))
        self.assertEqual((fixed.amount, fixed.sales[0].id, fixed.sales[0].amount), (2, "v", 2))

    def test_a_la_papelera_y_de_vuelta(self):
        trash = move("void", "a1", target="c")
        self.assertEqual(self.lot(trash).trashed, trash)
        back = move("void", "a2", target="a1")
        self.assertIsNone(self.lot(trash, back).trashed)
        self.assertEqual(self.lot(trash, back, move("void", "a3", target="c")).trashed.id, "a3")

    def test_las_skins_van_enteras(self):
        skin = replace(BUY, asset_type="skin", market_hash_name="Caja", currency="EUR", fx_rate=None)
        lot = read([skin, move("sale", "v", asset_type="skin", currency="EUR", fx_rate=None)])["c"]
        self.assertEqual((lot.amount, type(lot.amount), type(lot.sales[0].amount)), (3, int, int))
        self.assertEqual((lot.buy_price, lot.cost_eur(D("0.9"))), (100, 100))


def cash(kind="deposit", id="d", **values):
    base = dict(asset_type="cash", symbol="EUR", quantity=D(100), unit_price=D(1), currency="EUR", counterparty="bank",
                operation_on="2024-01-02")
    return move(kind, id, lot=id, **{**base, **values})


class CashFlowTests(unittest.TestCase):
    """Las aportaciones y las retiradas están en el mismo libro que las compras, sin mezclarse con ellas."""

    def flow(self, *movements) -> CashFlow:
        return read_flows([BUY, *movements])["d"]

    def test_no_se_mezclan_con_las_compras(self):
        self.assertEqual(list(read([BUY, cash()])), ["c"])
        self.assertEqual(list(read_flows([BUY, cash()])), ["d"])

    def test_valor_con_el_cambio_de_su_dia(self):
        self.assertEqual(self.flow(cash()).eur(D("0.5")), 100)
        coin = cash(symbol="USDT", currency="USD", unit_price=D(1), fx_rate=D("0.8"))
        self.assertEqual(self.flow(coin).eur(D("0.5")), 80)
        self.assertEqual(self.flow(cash("withdrawal")).eur(D(1)), -100)

    def test_se_corrige_y_va_a_la_papelera_como_una_compra(self):
        fixed = replace(cash(), id="k", kind="correction", target_id="d", quantity=D(70), origin="user")
        flow = self.flow(replace(cash(), origin="import:x", external_id="7"), fixed)
        self.assertEqual((flow.eur(D(1)), flow.data.kind, flow.version, flow.data.external_id), (70, "deposit", "k", "7"))
        trash = move("void", "a", lot="d", target="d", asset_type="cash")
        self.assertEqual(self.flow(cash(), trash).trashed, trash)

    def test_un_flujo_no_se_vende(self):
        for wrong in ([cash(), move("sale", "v", lot="d", asset_type="cash")], [move("correction", "k", lot="d", target="d", asset_type="cash")]):
            with self.subTest(len(wrong)), self.assertRaises(Invalid):
                read_flows([BUY, *wrong])

    def test_de_un_vistazo_lo_que_cruza_la_frontera(self):
        skin = move("purchase", "s", lot="s", asset_type="skin", market_hash_name="Caja", quantity=D(2), unit_price=D(10), currency="EUR", fx_rate=None)
        ledger = [
            BUY,  # pagada con saldo que ya estaba dentro: no aporta nada
            move("purchase", "n", lot="n", counterparty="bank"),  # con dinero nuevo: 4 x 80 + 8
            move("sale", "v1", lot="n"),  # se queda en la cuenta
            move("sale", "v2", lot="n", counterparty="bank"),  # 135 - 1
            skin, move("sale", "v3", lot="s", asset_type="skin", unit_price=D(15), currency="EUR", fx_rate=None),
            cash(), cash("withdrawal", "r", counterparty="unknown", operation_on=None),
        ]
        crypto, skins = crossings(read(ledger).values(), read_flows(ledger).values(), D(1))
        self.assertEqual(crypto, [("2024-01-02", 328, True), ("2024-02-01", -134, True), ("2024-01-02", 100, True), (None, -100, False)])
        self.assertEqual(skins, [("2024-01-02", 28, True), ("2024-02-01", -14, True)])

    def test_lo_que_esta_en_la_papelera_no_cuenta(self):
        ledger = [move("purchase", "n", lot="n", counterparty="bank"), move("void", "a", lot="n", target="n"),
                  cash(), move("void", "b", lot="d", target="d", asset_type="cash")]
        self.assertEqual(crossings(read(ledger).values(), read_flows(ledger).values(), D(1)), ([], []))

    def test_corregir_una_compra_con_dinero_nuevo_corrige_lo_aportado(self):
        ledger = [move("purchase", "n", lot="n", counterparty="bank"),
                  move("correction", "k", lot="n", target="n", counterparty="bank", quantity=D(1))]
        self.assertEqual(crossings(read(ledger).values(), [], D(1))[0], [("2024-01-02", 88, True)])


class RuleTests(unittest.TestCase):
    def test_no_se_vende_mas_de_lo_comprado(self):
        check(read([BUY, move("sale", "v", quantity=D(4))])["c"])
        for extra in ([move("sale", "v", quantity=D(5))],
                      [move("sale", "v", quantity=D(3)), move("correction", "k", target="c", quantity=D(2))]):
            with self.subTest(len(extra)), self.assertRaisesRegex(Invalid, "más unidades de las compradas"):
                check(read([BUY, *extra])["c"])

    def test_ninguna_venta_es_anterior_a_su_compra(self):
        with self.assertRaisesRegex(Invalid, r"venta del 2024-02-01"):
            check(read([BUY, move("sale", "v"), move("correction", "k", target="c", operation_on="2024-02-02")])["c"])
        check(read([BUY, move("sale", "v"), move("correction", "k", target="c", operation_on=None)])["c"])

    def test_una_compra_con_ventas_no_se_elimina(self):
        with self.assertRaisesRegex(Conflict, "deshaz"):
            check_disposable(read([BUY, move("sale", "v")])["c"])
        check_disposable(read([BUY, move("sale", "v"), move("void", "a", target="v")])["c"])

    def test_una_compra_con_ventas_no_esta_en_la_papelera(self):
        with self.assertRaises(Invalid):
            check(read([BUY, move("sale", "v"), move("void", "a", target="c")])["c"])

    def test_no_se_corrige_una_anulacion(self):
        with self.assertRaises(Invalid):
            read([BUY, move("void", "a", target="c"), move("correction", "k", target="a")])

    def test_solo_los_tipos_que_se_saben_calcular(self):
        for kind in ("deposit", "swap", "otro"):
            with self.subTest(kind), self.assertRaises(Invalid):
                read([move(kind, "x")])

    def test_un_movimiento_sin_su_compra_no_se_acepta(self):
        for orphan in (move("sale", "v", lot="z"), move("void", "a", target="z"), move("correction", "k", target="z"),
                       move("purchase", "x", lot="c"),
                       move("sale", "v", asset_type="skin")):
            with self.subTest(orphan.kind), self.assertRaises(Invalid):
                read([BUY, orphan])

    def test_anular_conserva_la_compra_y_el_tipo(self):
        v = void(BUY, id="a", recorded_at=NOW, group_id="g")
        self.assertEqual((v.kind, v.lot_id, v.target_id, v.asset_type, v.group_id, v.quantity), ("void", "c", "c", "crypto", "g", None))


class EditTests(unittest.TestCase):
    """El formulario enseña lo que queda; la corrección guarda la compra entera."""

    def setUp(self):
        self.lot = read([BUY, move("sale", "v")])["c"]  # quedan 3, con 6 de comisión

    def test_sin_tocar_nada_no_cambia(self):
        self.assertEqual(whole_purchase(self.lot, D(3), D(6)), (4, 8))

    def test_las_unidades_que_quedan_se_suman_a_las_vendidas(self):
        self.assertEqual(whole_purchase(self.lot, D(5), D(6)), (6, D("7.2")))

    def test_la_comision_es_la_de_lo_que_queda(self):
        self.assertEqual(whole_purchase(self.lot, D(3), D(3)), (4, 4))

    def test_sin_ventas_es_lo_escrito(self):
        self.assertEqual(whole_purchase(read([BUY])["c"], D(3), D("0.1")), (3, D("0.1")))


if __name__ == "__main__":
    unittest.main()
