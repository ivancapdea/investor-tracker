"""Dónde está cada criptomoneda y qué se lleva la comisión de un traspaso. Sin base de datos."""
import random
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext

from dominio.decimales import LOSSLESS, exact
from dominio.errores import Invalid
from dominio.libro import Movement, check, read, read_flows, read_transfers, void, whole_purchase
from dominio.ubicacion import balances, is_clean_undo, share_fee

NOW = datetime(2026, 1, 31, 12)  # a igual hora, primero las compras


def buy(id="c", quantity=4, fee=8, day="2024-01-02", **values):
    return Movement(id=id, kind="purchase", lot_id=id, asset_type="crypto", recorded_at=NOW, symbol="BTC", coin_id="btc", quantity=D(quantity),
                    unit_price=D(100), currency="EUR", fee_eur=D(fee), operation_on=day, **values)


def sell(id, quantity, lot="c", **values):
    return Movement(id=id, kind="sale", lot_id=lot, asset_type="crypto", recorded_at=NOW, quantity=D(quantity), unit_price=D(150),
                    currency="EUR", operation_on="2024-02-01", **values)


def lose(id, quantity, lot="c", group="t"):
    return Movement(id=id, kind="transfer", lot_id=lot, asset_type="crypto", recorded_at=NOW, quantity=D(quantity), group_id=group)


def transfer(id, sent, received, origin, to):
    return Movement(id=id, kind="transfer", lot_id=id, asset_type="crypto", recorded_at=NOW, symbol="BTC", coin_id="btc", quantity=D(sent),
                    received=D(received), location=origin, destination=to, operation_on="2024-01-05", group_id=id)


class FeeTests(unittest.TestCase):
    """Las unidades que se lleva la comisión de un traspaso, en la compra de la que salen."""

    def lot(self, *movements):
        lot = read([buy(), *movements])["c"]
        check(lot)
        return lot

    def invested(self, lot):
        return lot.cost_eur(D(1)) * lot.amount + lot.added_cost_eur(D(1))

    def test_quita_unidades_y_conserva_lo_pagado(self):
        lot = self.lot(lose("x", 1))
        self.assertEqual((lot.amount, lot.carried, lot.fee_eur), (3, 1, 8))
        self.assertEqual((lot.added_cost_eur(D(1)), self.invested(lot)), (108, 408))

    def test_sin_traspasos_el_coste_es_el_de_siempre(self):
        self.assertEqual(self.invested(self.lot()), 408)

    def test_una_venta_posterior_se_lleva_su_parte(self):
        lot = self.lot(lose("x", 1), sell("v", "1.5"))
        [sale] = lot.sales
        result = sale.result(D(1))
        # La mitad de lo que quedaba: la mitad de los 408 €
        self.assertEqual((sale.carried, sale.buy_fee, result.fees, result.pnl), (D("0.5"), 4, 54, 225 - 204))
        self.assertEqual((lot.amount, self.invested(lot)), (D("1.5"), 204))

    def test_una_venta_anterior_no_cambia(self):
        before = self.lot(sell("v", 2)).sales[0].result(D(1))
        lot = self.lot(sell("v", 2), lose("x", 1))
        self.assertEqual(lot.sales[0].result(D(1)), before)
        self.assertEqual((lot.amount, self.invested(lot)), (1, 204))

    def test_vender_todo_lo_que_queda_reparte_todo_el_coste(self):
        third = D("0.333333333333333333")
        lot = self.lot(lose("x", third), sell("v1", third), lose("y", third), sell("v2", 4 - 3 * third))
        self.assertEqual((lot.amount, lot.carried, lot.fee_eur, sum(s.carried for s in lot.sales)), (0, 0, 0, 2 * third))
        self.assertEqual(sum(s.buy_fee for s in lot.sales), 8)

    def test_deshacerlo_devuelve_las_unidades(self):
        lost = lose("x", 1)
        lot = self.lot(lost, void(lost, id="a", recorded_at=NOW))
        self.assertEqual((lot.amount, lot.carried, lot.version), (4, 0, "a"))

    def test_no_puede_llevarse_la_compra_entera(self):
        with self.assertRaises(Invalid):
            self.lot(lose("x", 4))
        with self.assertRaises(Invalid):
            self.lot(sell("v", 2), lose("x", 3))

    def test_corregir_la_cantidad_que_queda(self):
        lot = self.lot(sell("v", 1), lose("x", 1))
        self.assertEqual(whole_purchase(lot, D(2), D(6)), (4, 8))  # lo que enseña el formulario: no cambia nada
        quantity, fee = whole_purchase(lot, D(5), D(12))
        self.assertEqual((quantity, fee), (7, 14))  # 12 € por las 5 que quedan y la perdida
        after = read([buy(quantity=quantity, fee=fee), sell("v", 1), lose("x", 1)])["c"]
        self.assertEqual((after.amount, after.fee_eur), (5, 12))

    def test_corregir_la_cantidad_si_la_venta_es_posterior_al_traspaso(self):
        lot = self.lot(lose("x", 1), sell("v", 1))
        quantity, fee = whole_purchase(lot, D(6), lot.fee_eur)
        after = read([buy(quantity=quantity, fee=fee), lose("x", 1), sell("v", 1)])["c"]
        self.assertEqual(after.amount, 6)
        self.assertAlmostEqual(after.fee_eur, lot.fee_eur, 20)

    def test_en_la_papelera_con_su_traspaso(self):
        lot = self.lot(lose("x", 1), void(buy(), id="a", recorded_at=NOW))
        self.assertTrue(lot.trashed)


class LedgerTests(unittest.TestCase):
    def test_un_traspaso_no_es_una_compra_ni_una_aportacion(self):
        book = [buy(), transfer("t", 2, "1.5", "KuCoin", "Ledger"), lose("x", "0.5")]
        self.assertEqual((list(read(book)), read_flows(book)), (["c"], {}))
        [found] = read_transfers(book).values()
        self.assertEqual((found.id, found.fee, found.undone), ("t", D("0.5"), None))

    def test_deshecho(self):
        moved = transfer("t", 2, 2, None, "Ledger")
        undone = void(moved, id="a", recorded_at=NOW)
        self.assertEqual(read_transfers([buy(), moved, undone])["t"].undone, undone)

    def test_rechaza_los_imposibles(self):
        for sent, received, origin, to in ((1, 2, "A", "B"), (1, 0, "A", "B"), (1, 1, "A", "A"), (1, "0.9", None, "B"), (1, 1, "A", None)):
            with self.subTest(sent=sent, received=received, origin=origin, to=to), self.assertRaises(Invalid):
                check(read_transfers([transfer("t", sent, received, origin, to)])["t"])

    def test_un_traspaso_no_se_corrige_ni_lo_lleva_una_compra_ausente(self):
        moved = transfer("t", 2, 2, None, "Ledger")
        fixed = Movement(id="k", kind="correction", lot_id="t", target_id="t", asset_type="crypto", recorded_at=NOW, quantity=D(1))
        for book in ([moved, fixed], [lose("x", 1)], [moved, lose("x", 1, lot="t")]):
            with self.subTest(book[-1].id), self.assertRaises(Invalid):
                read(book)


class BalanceTests(unittest.TestCase):
    def at(self, *movements):
        lots = [lot for lot in read(movements).values()]
        return balances(lots, read_transfers(movements).values())

    def test_lo_que_no_se_ha_indicado_queda_sin_ubicar(self):
        self.assertEqual(self.at(buy()), {None: 4})
        self.assertEqual(self.at(buy(location="KuCoin"), buy("d", 1)), {"KuCoin": 4, None: 1})

    def test_mover_con_comision(self):
        book = [buy(), transfer("t", 4, 4, None, "KuCoin"), transfer("u", 2, "1.5", "KuCoin", "Ledger"), lose("x", "0.5")]
        self.assertEqual(self.at(*book), {"KuCoin": 2, "Ledger": D("1.5")})

    def test_una_venta_sale_de_su_lugar(self):
        book = [buy(), transfer("t", 3, 3, None, "KuCoin"), sell("v", 1, location="KuCoin")]
        self.assertEqual(self.at(*book), {"KuCoin": 2, None: 1})
        self.assertEqual(self.at(*book[:2], sell("v", 1)), {"KuCoin": 3})

    def test_la_suma_es_siempre_lo_que_hay(self):
        """Si faltan unidades y no se sabe dónde, se descuentan de donde más hay."""
        moved = transfer("t", 3, 3, None, "KuCoin"), transfer("u", 1, 1, None, "Ledger")
        self.assertEqual(self.at(buy(), *moved, sell("v", 2)), {"KuCoin": 1, "Ledger": 1})
        self.assertEqual(self.at(buy(), *moved, sell("v", "3.5")), {"Ledger": D("0.5")})
        self.assertEqual(self.at(buy(), *moved, sell("v", 4)), {})
        # Una compra corregida a la baja después de moverla
        self.assertEqual(self.at(buy(quantity=2, location="A"), transfer("t", 3, 3, "A", "B")), {"B": 2})

    def test_lo_vendido_sin_decir_de_donde_ya_no_se_puede_mover(self):
        book = [buy(), transfer("t", 4, 4, None, "KuCoin"), sell("v", 1), transfer("u", 3, 3, "KuCoin", "Ledger")]
        book = [replace(m, recorded_at=NOW + timedelta(minutes=n)) for n, m in enumerate(book)]
        self.assertEqual(self.at(*book), {"Ledger": 3})

    def test_el_orden_es_el_del_libro(self):
        book = [buy(quantity=1, location="KuCoin"), sell("v", 1), buy("d", 2, location="Ledger")]
        book = [replace(m, recorded_at=NOW + timedelta(minutes=n)) for n, m in enumerate(book)]
        self.assertEqual(self.at(*book), {"Ledger": 2})

    def test_un_lugar_escrito_de_dos_formas_es_el_mismo(self):
        self.assertEqual(self.at(buy("a", 2, location="Kraken"), buy("b", 3, location="kraken"), sell("v", 1, "b", location="KRAKEN")),
                         {"Kraken": 4})

    def test_las_de_la_papelera_no_cuentan(self):
        self.assertEqual(self.at(buy(location="KuCoin"), void(buy(), id="a", recorded_at=NOW)), {})

    def test_deshacer_lo_que_ya_se_ha_movido(self):
        t, u = transfer("t", 4, 4, None, "KuCoin"), transfer("u", 2, "1.5", "KuCoin", "Ledger")
        lost = lose("x", "0.5", group="u")
        now = self.at(buy(), t, u, lost)

        def clean(undone, *without):
            return is_clean_undo(now, self.at(*without), read_transfers([undone])[undone.id])

        self.assertTrue(clean(u, buy(), t))
        self.assertFalse(clean(t, buy(), u, lost))


class ShareFeeTests(unittest.TestCase):
    def shares(self, fee, *lots):
        return {lot.id: amount for lot, amount in share_fee(read(lots).values(), D(fee))}

    def test_la_paga_la_compra_mas_antigua_que_puede(self):
        lots = buy("nueva", 5, day="2024-05-01"), buy("vieja", 3, day="2024-01-01"), buy("mota", "0.01", day="2023-01-01"), buy("sin", 9, day=None)
        self.assertEqual(self.shares("0.5", *lots), {"vieja": D("0.5")})
        self.assertEqual(self.shares(3, *lots), {"nueva": 3})

    def test_si_ninguna_puede_sola_se_reparte(self):
        lots = buy("a", 1), buy("b", 2)
        shares = self.shares("2.4", *lots)
        self.assertEqual(sum(shares.values()), D("2.4"))
        self.assertTrue(shares["a"] < 1 and shares["b"] < 2)

    def test_no_puede_llevarse_todo(self):
        with self.assertRaises(Invalid):
            self.shares(3, buy("a", 1), buy("b", 2))


class RandomTests(unittest.TestCase):
    def test_ni_se_pierde_coste_ni_unidades(self):
        """Lo pagado está siempre en lo que queda o en lo vendido, y los lugares suman lo que queda."""
        places = (None, "A", "B", "C")
        for seed in range(30):
            r, book = random.Random(seed), []

            def add(movement):
                book.append(replace(movement, recorded_at=NOW + timedelta(minutes=len(book))))

            for n in range(r.randrange(1, 4)):
                add(buy(f"c{n}", D(r.randrange(1, 10**9)) / 10**6, fee=r.choice(("0", "1.1", "7")), day=r.choice((None, "2024-01-02")),
                        location=r.choice(places)))
            for n in range(40):
                lots, moved = list(read(book).values()), read_transfers(book)
                where = balances(lots, moved.values())
                held = [lot for lot in lots if lot.amount]
                with localcontext(LOSSLESS):
                    self.assertEqual(sum(where.values()), sum(lot.amount for lot in lots))
                    for lot in lots:
                        check(lot)
                        paid = lot.data.quantity * 100 + lot.data.fee_eur
                        kept = lot.amount * 100 + lot.added_cost_eur(D(1))
                        sold = sum(((s.amount + s.carried) * 100 + s.buy_fee for s in lot.sales), D(0))
                        self.assertEqual(kept + sold, paid)
                if not held:
                    break
                origin = r.choice(list(where))
                part = exact(where[origin] * r.randrange(1, 101) / 100) or where[origin]
                if r.random() < 0.3:
                    lot = r.choice(held)
                    add(sell(f"v{n}", min(part, lot.amount), lot=lot.id, location=r.choice((None, origin))))
                    continue
                to = r.choice([place for place in places if place not in (None, origin)])
                fee = exact(part * r.randrange(0, 50) / 100) if origin else D(0)
                add(transfer(f"t{n}", part, LOSSLESS.subtract(part, fee), origin, to))
                for lot, units in share_fee(held, fee) if fee else ():
                    add(lose(f"x{n}{lot.id}", units, lot=lot.id, group=f"t{n}"))


if __name__ == "__main__":
    unittest.main()
