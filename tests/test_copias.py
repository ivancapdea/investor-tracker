"""Copias JSON: las que hace la app y las que hacían las versiones anteriores."""
import json
import threading
import unittest
from datetime import datetime
from decimal import Decimal as D

from tests.base import MODELS, AppTestCase, clear_tables, database, ledger, private_session  # primero: elige la base de datos temporal

from sqlalchemy import event

from database import MovementRow, PriceAlert, Quote, StablecoinBalance

UNDO = {"coin_id": "btc", "symbol": "BTC", "coingecko_id": "bitcoin", "amount": 0.25, "buy_price": 100, "paid_price_eur": None,
        "buy_fx_rate": 0.8, "buy_fx_estimated": False, "buy_date": "2024-01-02", "fee_eur": 1, "lot_uid": "x", "sale_uid": "y"}


def old_copy(**changes):
    """Copia del formato 1, como la exportaba la versión 13 de la API."""
    copy = {
        "exported_at": "2026-01-31T10:00:00+00:00", "usd_eur_rate": 0.9,
        "crypto_investments": [{
            "id": 1, "coin_id": "btc", "symbol": "BTC", "coingecko_id": "bitcoin", "amount": "0.123456789012345678", "buy_price": 100,
            "paid_price_eur": None, "buy_fx_rate": None, "buy_fx_estimated": None, "buy_date": None, "fee_eur": None, "lot_uid": None,
            "last_price_usd": 150, "last_price_eur": 135, "prices_updated_at": "2026-01-31T10:00:00"}],
        "skin_investments": [{
            "id": 1, "market_hash_name": "Caja", "wear": None, "float_value": None, "amount": 3, "buy_price": 10, "buy_date": "2024-01-02",
            "fee_eur": 1.5, "lot_uid": "z", "last_csfloat_price": None, "last_steam_price": 12, "last_skinport_price": None,
            "external_prices": {"DMarket": 11}, "price_dates": {"steam": "2026-01-31T10:00:00"}, "prices_updated_at": "2026-01-31T10:00:00"}],
        "stablecoin_balances": [{"id": 4, "symbol": "USDT", "amount": 5, "location": "X"}],
        "price_alerts": [],
        "realized_trades": [
            {"id": 2, "asset_type": "skin", "asset_name": "Otra", "detail": None, "amount_sold": 1, "buy_price_eur": 1, "sell_price_eur": 2,
             "pnl_eur": 1, "pnl_percentage": 100, "buy_date": None, "fees_eur": None, "sold_at": "2024-03-01T12:00:00", "undo": None},
            {"id": 1, "asset_type": "crypto", "asset_name": "BTC", "detail": "btc", "amount_sold": 0.25, "buy_price_eur": 80,
             "sell_price_eur": 100, "pnl_eur": 3, "pnl_percentage": 14, "buy_date": "2024-01-02", "fees_eur": 2,
             "sold_at": "2024-03-01T12:00:00", "undo": UNDO}],
        "portfolio_snapshots": [{
            "id": 9, "date": "2026-01-30", "total_value_eur": 7, "min_value_eur": 6, "max_value_eur": 8, "total_invested_eur": 5,
            "crypto_value_eur": 7, "skins_value_eur": 0, "realized_pnl_eur": 3, "created_at": None}],
        "price_history": [{"asset_type": "skin", "asset_key": "Caja", "day": "2026-01-30", "price_eur": 9, "price_usd": None,
                           "steam_price_eur": 9, "source": "steam"}],
    }
    return {**copy, **changes}


class CopyTestCase(AppTestCase):
    def backup(self):
        return self.client.get("/api/export/json").json()

    def restore(self, copy):
        # Con json.dumps, NaN e infinito llegan al servidor como texto
        return self.client.post("/api/import/json", content=json.dumps(copy), headers={"Content-Type": "application/json"})

    def rows(self):
        with private_session() as s:
            return [[getattr(row, c.name) for c in m.__table__.columns] for m in MODELS for row in s.query(m)]

    def without_time(self, copy):
        return {k: v for k, v in copy.items() if k != "exported_at"}


class CurrentFormatTests(CopyTestCase):
    def fill(self):
        """Dos compras con todos sus datos, ventas, correcciones, una venta deshecha y una compra en la papelera."""
        coin = self.crypto(amount=D(1) / 3, paid_price_eur=D(90) / 7, buy_date="2024-01-02", fee_eur=0.1, coingecko_id="bitcoin",
                           price_usd=5, price_eur=4, price_changes_json='{"1d": 1}', updated_at=datetime.utcnow())
        skin = self.skin(amount=4, fee_eur=8, wear="Field-Tested", float_value=0.1234567890123456, steam_price=4,
                         external_prices_json='{"DMarket": 3.5}', price_dates_json='{"steam": "2026-01-31T10:00:00"}',
                         updated_at=datetime.utcnow())
        self.correct(skin, unit_price=D(9))
        for kind, item, amount in (("crypto", coin, 0.1), ("skin", skin, 1), ("skin", skin, 1)):
            r = self.client.post(f"/api/inversiones/{kind}/{item}/vender", json={"amount_sold": amount, "sell_price": 20, "fee_eur": 0.5})
        self.client.post(f"/api/realized-trades/{r.json()['trade_id']}/deshacer")
        self.discard(self.skin(market_hash_name="Tirada"))
        self.portfolio()

    def test_exportar_y_restaurar_es_identico(self):
        self.fill()
        before, page = self.backup(), self.portfolio()
        clear_tables(MovementRow, Quote)
        r = self.restore(before)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([r.json()[k] for k in ("cryptos", "skins", "realized_trades")], [1, 1, 2])
        self.assertEqual(self.without_time(self.backup()), self.without_time(before))
        self.assertEqual(self.portfolio(), page)

    def test_restaurarla_dos_veces_no_duplica_nada(self):
        self.fill()
        before = self.backup()
        for _ in range(2):
            self.assertEqual(self.restore(before).status_code, 200)
        self.assertEqual(self.without_time(self.backup()), self.without_time(before))

    def test_no_pisa_una_cotizacion_mas_reciente(self):
        item = self.skin(steam_price=5, updated_at=datetime(2026, 1, 1))
        copy = self.backup()
        self.set_quote(item, steam_price=9, updated_at=datetime(2026, 1, 2))
        self.restore(copy)
        self.assertEqual(self.quote(item).steam_price, 9)

    def test_un_libro_que_no_cuadra_se_rechaza_entero(self):
        self.fill()
        before = self.rows()
        nan = float("nan")

        def broken(which, **change):
            copy = self.backup()
            next(m for m in copy["movements"] if m["kind"] == which).update(change)
            return copy

        def edited(change):
            copy = self.backup()
            change(copy["movements"])
            return copy

        cases = [
            *((422, broken("purchase", **c)) for c in (
                {"quantity": 0}, {"quantity": nan}, {"quantity": None}, {"unit_price": -1}, {"currency": "GBP"}, {"currency": None},
                {"symbol": None}, {"fx_rate": 0}, {"fee_eur": -1}, {"operation_on": "ayer"}, {"kind": "deposit"}, {"asset_type": "bono"})),
            (400, broken("purchase", quantity=0.05)),  # se vendió más
            (400, broken("purchase", operation_on="2999-01-01")),  # después de su venta
            (400, broken("sale", lot_id="otra")),
            (400, broken("void", target_id="otro")),
            (400, broken("correction", asset_type="crypto", symbol="X", coin_id="x")),
            (400, edited(lambda moves: moves.append(moves[-1]))),  # repetido
            (400, edited(lambda moves: moves.reverse())),
            (422, {**self.backup(), "format": 5}),
            (422, broken("sale", operation_on="2026-01-11", operation_at="2026-01-05T10:00:00")),
            (400, broken("sale", currency="USD", fx_rate=None)),  # su beneficio cambiaría con el dólar de cada día
        ]
        for number, (status, copy) in enumerate(cases):
            with self.subTest(number):
                r = self.restore(copy)
                self.assertEqual(r.status_code, status, r.text)
                self.assertEqual(self.rows(), before)

    def test_es_de_un_solo_instante(self):
        item = self.skin(amount=4)
        body = {"amount_sold": 1, "sell_price": 20}
        sale = threading.Thread(target=self.client.post, args=(f"/api/inversiones/skin/{item}/vender",), kwargs={"json": body})

        def sell_meanwhile(conn, cursor, statement, *args):
            # El libro ya se ha leído una vez y el resto todavía no
            if "FROM quotes" in statement and sale.ident is None:
                sale.start()
                sale.join(0.5)  # si la copia retiene la base, la venta termina después

        event.listen(database.engine, "before_cursor_execute", sell_meanwhile)
        try:
            copy = self.backup()
        finally:
            event.remove(database.engine, "before_cursor_execute", sell_meanwhile)
        sale.join()
        self.assertEqual([m["kind"] for m in copy["movements"]], ["purchase"])
        self.assertEqual(self.lot(item).amount, 3)


class OldFormatTests(CopyTestCase):
    def test_se_restaura_con_las_mismas_cifras(self):
        self.skin(market_hash_name="Anterior")
        r = self.restore(old_copy())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([r.json()[k] for k in ("cryptos", "skins", "realized_trades", "portfolio_snapshots", "warning")], [1, 1, 2, 1, None])
        data = self.client.get("/api/inversiones?passive=true").json()
        [coin], [skin] = data["cryptos"], data["skins"]
        self.assertEqual((str(coin["amount"]), coin["buy_price_eur"], coin["buy_fx_estimated"], coin["gross"]["price_eur"]),
                         ("0.12345678901234568", 90, True, 135))
        self.assertEqual((skin["amount"], skin["total_invested_eur"], skin["buy_date"], skin["gross"]["price_eur"], skin["external_prices"]),
                         (3, 31.5, "2024-01-02", 12, {"DMarket": 11}))
        self.assertEqual([(t["asset_name"], t["pnl_eur"], t["fees_eur"], t["sold_at"]) for t in data["realized_trades"]],
                         [("Otra", 1, 0, "2024-03-01T12:00:00Z"), ("BTC", 3, 2, "2024-03-01T12:00:00Z")])
        self.assertEqual([b["amount"] for b in data["stablecoins"]], [5])
        with private_session() as s:
            self.assertEqual(ledger.held(ledger.load_lots(s))[0].amount, D("0.123456789012345678"))

    def test_sus_ventas_se_pueden_deshacer(self):
        self.restore(old_copy())
        for trade in self.portfolio()["realized_trades"]:
            self.assertEqual(self.client.post(f"/api/realized-trades/{trade['id']}/deshacer").status_code, 200)
        self.wait_idle()
        data = self.portfolio()
        self.assertEqual([[p["amount"] for p in data[k]] for k in ("cryptos", "skins")], [[0.12345678901234568, 0.25], [3, 1]])

    def test_anterior_a_las_estables_no_mezcla_carteras(self):
        old = old_copy()
        for key in ("stablecoin_balances", "price_alerts", "price_history"):
            del old[key]
        self.assertIsNone(self.restore(old).json()["warning"])
        self.add(StablecoinBalance, symbol="USDT", amount=50, location="X")
        self.add(PriceAlert, asset_type="crypto", asset_key="btc", asset_name="BTC", direction="up", target_eur=99)
        self.assertIn("monedas estables", self.restore(old).json()["warning"])
        self.assertEqual(self.portfolio()["stablecoins"], [])
        # Las alertas no forman parte del patrimonio: se conservan
        self.assertEqual(len(self.client.get("/api/alertas").json()["alerts"]), 1)

    def test_los_datos_opcionales_pueden_faltar(self):
        old = old_copy()
        required = {"crypto_investments": {"id", "coin_id", "symbol", "amount", "buy_price"},
                    "skin_investments": {"id", "market_hash_name", "amount", "buy_price"}}
        for table, fields in required.items():
            old[table] = [{k: v for k, v in row.items() if k in fields} for row in old[table]]
        old["realized_trades"][1]["undo"] = {k: UNDO[k] for k in ("coin_id", "symbol", "amount", "buy_price")}
        old["realized_trades"][0] = {k: v for k, v in old["realized_trades"][0].items()
                                     if k not in ("detail", "buy_date", "fees_eur", "sold_at", "undo")}
        r = self.restore(old)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(sorted(t["pnl_eur"] for t in self.portfolio()["realized_trades"]), [1, 3])

    def test_datos_no_validos_rechazan_la_copia_entera(self):
        self.skin()
        before = self.rows()
        nan, inf = float("nan"), float("inf")
        row = old_copy()["skin_investments"][0]
        bad = [{}, {"format": 1}, *(old_copy(skin_investments=[{**row, **change}]) for change in (
            {"amount": 0}, {"amount": 1.5}, {"amount": nan}, {"buy_price": -1}, {"buy_price": inf}, {"buy_date": "ayer"},
            {"market_hash_name": None}))]
        for change in ({"amount": 0}, {"amount": inf}, {"buy_price": -1}, {"buy_fx_rate": 0}, {"symbol": None}, {"buy_date": "ayer"}):
            copy = old_copy()
            copy["realized_trades"][1]["undo"] = {**UNDO, **change}
            bad.append(copy)
        for change in ({"amount_sold": 0}, {"amount_sold": -2}, {"amount_sold": 0.5}, {"sell_price_eur": -1}):
            copy = old_copy()
            copy["realized_trades"][0].update(change)  # una skin, sin los datos de su compra
            bad.append(copy)
        for number, copy in enumerate(bad):
            with self.subTest(number):
                r = self.restore(copy)
                self.assertEqual(r.status_code, 422)
                self.assertIsInstance(r.json()["detail"][0]["msg"], str)
                self.assertEqual(self.rows(), before)

    def test_una_grafica_con_dias_repetidos_se_rechaza(self):
        self.skin(market_hash_name="Actual")
        day = old_copy()["portfolio_snapshots"][0]
        self.assertEqual(self.restore(old_copy(portfolio_snapshots=[day, day])).status_code, 400)
        self.assertEqual([s["market_hash_name"] for s in self.portfolio()["skins"]], ["Actual"])


if __name__ == "__main__":
    unittest.main()
