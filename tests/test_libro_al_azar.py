"""Muchas operaciones al azar por la API: el libro debe dar siempre lo mismo que una cuenta hecha aparte."""
import random
import unittest
from fractions import Fraction as F

from tests.base import AppTestCase, clear_tables, ledger, private_session  # primero: elige la base de datos temporal

from database import MovementRow, Quote


class RandomOperationsTests(AppTestCase):
    """La cuenta aparte guarda cada compra entera, sus ventas y si está en la papelera, con fracciones exactas."""

    def setUp(self):
        super().setUp()
        self.client.fill_version = False
        self.book = {}

    def left(self, lot):
        return lot["amount"] - sum(sale["amount"] for sale in lot["sales"].values())

    def expected(self):
        """Lo que debe quedar de cada compra y el beneficio de cada venta."""
        lots, sales = {}, {}
        for item, lot in self.book.items():
            if lot["trash"]:
                continue
            fee_per_unit = lot["fee"] / lot["amount"]
            if self.left(lot):
                lots[item] = (self.left(lot), lot["price"], fee_per_unit * self.left(lot))
            for trade, sale in lot["sales"].items():
                sales[trade] = sale["amount"] * (sale["price"] - lot["price"] - fee_per_unit) - sale["fee"]
        return lots, sales

    def found(self):
        with private_session() as s:
            lots = ledger.load_lots(s)
        return ({lot.id: (F(lot.amount), F(lot.buy_price), F(lot.fee_eur)) for lot in ledger.held(lots)},
                {sale.id: F(sale.result(1).pnl) for _, sale in ledger.closed_sales(lots)})

    def assert_same(self):
        for expected, found in zip(self.expected(), self.found()):
            self.assertEqual(expected.keys(), found.keys())
            for item, values in expected.items():
                pairs = zip(values, found[item]) if isinstance(values, tuple) else [(values, found[item])]
                for a, b in pairs:
                    self.assertLess(abs(a - b), F(1, 10**15))

    def request(self, method, url, **body):
        r = self.client.request(method, url, json=body or None)
        self.assertLess(r.status_code, 300, r.text)
        return r.json()

    def step(self, r):
        held = {s["id"]: s for s in self.portfolio()["skins"]}
        trash = [item for item, lot in self.book.items() if lot["trash"]]
        sold = [(item, trade) for item, lot in self.book.items() if not lot["trash"] for trade in lot["sales"]]
        action = r.choice(("buy", "sell", "sell", "undo", "undo", "edit", "edit", "delete", "restore", "purge"))
        price, fee = r.randrange(1, 9000) / 100, r.choice((0, 0.77, 1.1))
        if action == "buy" or not held:
            amount = r.randrange(1, 12)
            item = self.request("POST", "/api/inversiones", tipo="skin", market_hash_name=f"Caja {r.randrange(5)}", amount=amount,
                                buy_price=price, fee_eur=fee)["id"]
            self.book[item] = dict(amount=F(amount), price=F(str(price)), fee=F(str(fee)), sales={}, trash=False)
            return
        item = r.choice(sorted(held))
        lot, url, version = self.book[item], f"/api/inversiones/skin/{item}", held[item]["version"]
        if action == "sell":
            amount = r.randrange(1, held[item]["amount"] + 1)
            trade = self.request("POST", f"{url}/vender", amount_sold=amount, sell_price=price, fee_eur=fee, version=version)["trade_id"]
            lot["sales"][trade] = dict(amount=F(amount), price=F(str(price)), fee=F(str(fee)))
        elif action == "undo" and sold:
            item, trade = r.choice(sold)
            self.request("POST", f"/api/realized-trades/{trade}/deshacer")
            del self.book[item]["sales"][trade]
        elif action == "edit":
            amount = r.randrange(1, 12)
            self.request("PUT", url, amount=amount, buy_price=price, fee_eur=fee, version=version, confirm_sales_change=True)
            # El formulario enseña y corrige lo que queda: la comisión de lo vendido va en proporción
            whole = F(amount) + lot["amount"] - self.left(lot)
            lot.update(price=F(str(price)), fee=F(str(fee)) * whole / amount, amount=whole)
        elif action == "delete" and not lot["sales"]:
            self.request("DELETE", f"{url}?version={version}")
            lot["trash"] = True
        elif action == "restore" and trash:
            item = r.choice(trash)
            self.request("POST", f"/api/papelera/{item}/restaurar")
            self.book[item]["trash"] = False
        elif action == "purge" and trash:
            item = r.choice(trash)
            self.request("DELETE", f"/api/papelera/{item}")
            del self.book[item]

    def test_el_libro_coincide_con_una_cuenta_aparte(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                clear_tables(MovementRow, Quote)
                self.book, r = {}, random.Random(seed)
                for _ in range(120):
                    self.step(r)
                    self.assert_same()
                # Desde cero: el libro de una copia, en una base vacía, da las mismas compras y ventas
                before, copy = self.found(), self.client.get("/api/export/json").json()
                clear_tables(MovementRow, Quote)
                self.request("POST", "/api/import/json", **copy)
                self.assertEqual(self.found(), before)


if __name__ == "__main__":
    unittest.main()
