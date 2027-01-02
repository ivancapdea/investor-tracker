"""Mover monedas entre cuentas por la API: dónde queda cada una, qué cuesta la comisión y cómo se deshace."""
import json
import unittest
from datetime import date, datetime
from decimal import Decimal as D

from tests.base import MODELS, AppTestCase, clear_tables, ledger, private_session  # primero: elige la base de datos temporal

from database import StablecoinBalance

QUOTED = {"price_usd": 200, "price_eur": 180}


class TransfersTestCase(AppTestCase):
    def coin(self, **values):
        return self.crypto(**{**QUOTED, "amount": 4, "updated_at": datetime.utcnow(), **values})

    def stable(self, **values):
        return self.add(StablecoinBalance, **{"symbol": "USDT", "amount": D(100), "location": "KuCoin", **values})

    def move(self, **values):
        body = {"asset_type": "crypto", "asset_key": "bitcoin", "sent": 1, "received": 1, "origin": None, "destination": "KuCoin", **values}
        return self.client.post("/api/traspasos", json=body)

    def moved(self, **values):
        r = self.move(**values)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def undo(self, transfer):
        return self.client.post(f"/api/traspasos/{transfer}/deshacer")

    def history(self):
        r = self.client.get("/api/traspasos")
        self.assertEqual(r.status_code, 200)
        return r.json()["transfers"]

    def places(self):
        """{lugar: {moneda: cantidad}}, también las estables."""
        return {p["name"]: {c.get("asset_name", c.get("symbol")): c["amount"] for c in (*p["coins"], *p["stablecoins"])}
                for p in self.portfolio()["places"]}


class CoinTests(TransfersTestCase):
    def test_sin_indicar_nada_esta_sin_ubicar_y_nada_cambia(self):
        self.coin()
        self.stable(location=None)
        data = self.portfolio()
        [place] = data["places"]
        self.assertEqual((place["name"], data["known_places"]), (None, []))
        self.assertEqual(place["gross"]["value_eur"], data["summary"]["gross"]["crypto"]["total_value_eur"])
        self.assertEqual(self.history(), [])

    def test_indicar_donde_esta_no_cambia_ninguna_cifra(self):
        self.coin()
        before = self.portfolio()
        self.moved(sent=3, received=3)
        after = self.portfolio()
        self.assertEqual(self.places(), {"KuCoin": {"BTC": 3}, None: {"BTC": 1}})
        for field in ("cryptos", "assets", "summary", "real_return", "realized_trades"):
            self.assertEqual(after[field], before[field], field)

    def test_mover_con_comision(self):
        self.coin(fee_eur=8)
        self.moved(sent=4, received=4)
        before = self.portfolio()["summary"]["gross"]
        self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1.5, day="2024-01-02")
        data = self.portfolio()
        self.assertEqual(self.places(), {"KuCoin": {"BTC": 2}, "Ledger": {"BTC": 1.5}})
        [lot], after = data["cryptos"], data["summary"]["gross"]
        self.assertEqual((lot["amount"], lot["total_invested_eur"], lot["fee_eur"], lot["buy_price"]), (3.5, 368, 8, 100))
        self.assertEqual(lot["added_cost_eur"], 8 + 0.5 * 90)
        self.assertEqual(after["total"]["pnl_eur"], before["total"]["pnl_eur"] - 90)
        self.assertEqual(after["total"]["total_invested_eur"], before["total"]["total_invested_eur"])
        first, last = self.history()  # por su fecha, del más reciente al más antiguo
        self.assertEqual({k: v for k, v in last.items() if k != "id"}, {
            "asset_type": "crypto", "symbol": "BTC", "day": "2024-01-02", "sent": 2, "received": 1.5, "fee": 0.5, "fee_eur": 90,
            "origin": "KuCoin", "destination": "Ledger"})
        self.assertEqual((first["origin"], first["fee"], first["day"]), (None, 0, date.today().isoformat()))

    def test_no_cuenta_como_aportacion_ni_retirada(self):
        self.coin(counterparty="bank", buy_date="2024-01-02")
        self.moved(sent=4, received=4)
        before = self.portfolio()["real_return"]["gross"]["crypto"]
        self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1.5)
        after = self.portfolio()["real_return"]["gross"]["crypto"]
        for field in ("contributed_eur", "withdrawn_eur", "unreconciled_eur"):
            self.assertEqual(after[field], before[field], field)
        self.assertEqual(after["result_eur"], before["result_eur"] - 90)

    def test_los_lugares_suman_lo_mismo_que_la_cartera(self):
        self.coin(fee_eur=3)
        self.coin(amount="0.123456789123", symbol="ETH", coin_id="eth", price_usd=2000, price_eur=1801)
        self.stable()
        self.moved(sent=3, received=3)
        self.moved(asset_key="ethereum", sent=0.1, received=0.1, destination="Ledger")
        data = self.portfolio()
        for mode in ("gross", "net"):
            total = sum(p[mode]["value_eur"] for p in data["places"])
            self.assertAlmostEqual(total, data["summary"][mode]["crypto"]["total_value_eur"], 9)
            coins = [c for p in data["places"] for c in p["coins"]]
            self.assertAlmostEqual(sum(c["total_invested_eur"] for c in coins), data["summary"][mode]["coins"]["total_invested_eur"], 9)
            self.assertAlmostEqual(sum(c[mode]["pnl_eur"] for c in coins), data["summary"][mode]["coins"]["pnl_eur"], 9)

    def test_rechaza_lo_imposible(self):
        self.coin()
        self.moved(sent=3, received=3)
        for wrong, status in (({"sent": 2, "received": 2}, 400), ({"origin": "KuCoin", "sent": 1, "received": 2, "destination": "B"}, 400),
                              ({"origin": "KuCoin", "destination": "kucoin"}, 400), ({"origin": "Kraken", "destination": "B"}, 400),
                              ({"received": 0.5}, 400), ({"asset_key": "nada"}, 404), ({"sent": 0}, 422), ({"received": 0}, 422),
                              ({"destination": " "}, 422), ({"destination": "x" * 41}, 422), ({"day": "2999-01-01"}, 422),
                              ({"asset_type": "skin"}, 422)):
            with self.subTest(wrong):
                self.assertEqual(self.move(**wrong).status_code, status)
        self.assertEqual(self.places(), {"KuCoin": {"BTC": 3}, None: {"BTC": 1}})

    def test_el_mismo_lugar_se_escribe_siempre_igual(self):
        self.coin()
        self.moved(destination=" KuCoin ")
        self.moved(destination="kucoin")
        self.moved(origin="KUCOIN", destination="Ledger")
        self.assertEqual(self.places(), {None: {"BTC": 2}, "KuCoin": {"BTC": 1}, "Ledger": {"BTC": 1}})

    def test_moverlo_todo_aunque_la_pagina_lo_reciba_con_menos_cifras(self):
        self.coin(amount="1.234567890123456789")
        self.moved(sent=1.2345678901234568, received=1.2345678901234568)
        self.assertEqual(list(self.places()), ["KuCoin"])
        self.assertEqual(self.history()[0]["fee"], 0)

    def test_dos_compras_de_la_misma_moneda(self):
        new, old = self.coin(buy_date="2024-05-01"), self.coin(buy_date="2024-01-02")
        self.moved(sent=8, received=8)
        self.moved(origin="KuCoin", destination="Ledger", sent=8, received=7.9)
        self.assertEqual((self.lot(new).amount, self.lot(old).amount), (4, D("3.9")))


class TradeTests(TransfersTestCase):
    def test_comprar_indicando_donde(self):
        r = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100, location=" KuCoin ")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.places(), {"KuCoin": {"BTC": 1}})
        self.assertEqual(self.post(tipo="skin", market_hash_name="Caja", amount=1, buy_price=1, location="KuCoin").status_code, 422)

    def sell(self, item, **values):
        return self.client.post(f"/api/inversiones/crypto/{item}/vender", json={"amount_sold": 1, "sell_price": 200, **values})

    def test_vender_indicando_de_donde(self):
        item = self.coin()
        self.moved(sent=3, received=3)
        self.assertEqual(self.sell(item, location="kucoin").status_code, 200)
        self.assertEqual(self.places(), {"KuCoin": {"BTC": 2}, None: {"BTC": 1}})
        r = self.sell(item, location="KuCoin", amount_sold=2.5)
        self.assertEqual((r.status_code, "KuCoin" in r.json()["detail"]), (400, True))
        self.assertEqual(self.sell(item).status_code, 200)
        self.assertEqual(self.places(), {"KuCoin": {"BTC": 2}})

    def test_deshacer_la_venta_la_devuelve_a_su_lugar(self):
        item = self.coin(location="KuCoin")
        trade = self.sell(item, location="KuCoin", amount_sold=4).json()["trade_id"]
        self.assertEqual(self.places(), {})
        self.client.post(f"/api/realized-trades/{trade}/deshacer")
        self.wait_idle()
        self.assertEqual(self.places(), {"KuCoin": {"BTC": 4}})

    def test_la_venta_carga_con_su_parte_de_la_comision(self):
        item = self.coin(location="KuCoin")
        self.moved(origin="KuCoin", destination="Ledger", sent=4, received=3)
        sold = self.sell(item, location="Ledger", amount_sold=3).json()
        self.assertAlmostEqual(sold["pnl_eur"], 3 * 180 - 4 * 90)
        r = self.client.delete(f"/api/realized-trades/{sold['trade_id']}")
        self.assertEqual((r.status_code, "traspaso" in r.json()["detail"]), (409, True))

    def test_la_papelera_conserva_los_traspasos(self):
        item = self.coin()
        self.moved(sent=3, received=3)
        self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1.5)
        before = self.portfolio()
        self.client.delete(f"/api/inversiones/crypto/{item}")
        self.assertEqual(self.places(), {})
        self.client.post(f"/api/papelera/{item}/restaurar")
        self.wait_idle()
        self.assertEqual(self.portfolio()["places"], before["places"])
        self.client.delete(f"/api/inversiones/crypto/{item}")
        self.assertEqual(self.client.delete(f"/api/papelera/{item}").status_code, 200)
        self.assertEqual(self.places(), {})

    def test_editar_la_compra_sin_cambiar_nada(self):
        item = self.coin(fee_eur=8)
        self.moved(sent=4, received=4)
        self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1.5)
        before = self.portfolio()["cryptos"]
        r = self.client.put(f"/api/inversiones/crypto/{item}", json={"amount": 3.5, "buy_price": 100, "fee_eur": 8})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.portfolio()["cryptos"], before)

    def test_la_compra_que_pago_una_comision_no_cambia_de_moneda(self):
        item = self.coin(location="KuCoin")
        transfer = self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1.5)
        other = {"symbol": "ETH", "coin_id": "ethereum", "buy_price": 100}
        r = self.client.put(f"/api/inversiones/crypto/{item}", json={"amount": 3.5, **other})
        self.assertEqual((r.status_code, "traspaso" in r.json()["detail"]), (409, True))
        self.assertEqual(self.undo(transfer).status_code, 200)
        self.assertEqual(self.client.put(f"/api/inversiones/crypto/{item}", json={"amount": 4, **other}).status_code, 200)
        self.wait_idle()

    def test_restaurar_una_compra_con_el_lugar_escrito_de_otra_forma(self):
        first = self.coin(amount=2, location="Kraken")
        self.client.delete(f"/api/inversiones/crypto/{first}")
        self.coin(amount=3, location="kraken")
        self.client.post(f"/api/papelera/{first}/restaurar")
        self.wait_idle()
        self.assertEqual(self.places(), {"Kraken": {"BTC": 5}})
        transfer = self.moved(origin="kraken", destination="Ledger", sent=5, received=4)
        self.assertEqual(self.places(), {"Ledger": {"BTC": 4}})
        self.assertEqual(self.undo(transfer).status_code, 200)
        self.assertEqual(self.places(), {"Kraken": {"BTC": 5}})


class UndoTests(TransfersTestCase):
    def test_deja_todo_como_estaba(self):
        item = self.coin(fee_eur=8)
        self.moved(sent=4, received=4)
        before = self.portfolio()
        transfer = self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1.5)
        r = self.undo(transfer)
        self.assertEqual(r.status_code, 200, r.text)
        after = self.portfolio()
        for field in ("places", "assets", "summary"):
            self.assertEqual(after[field], before[field], field)
        self.assertEqual((len(self.history()), self.lot(item).amount), (1, 4))
        self.assertEqual(self.undo(transfer).status_code, 404)

    def test_no_si_lo_que_llego_ya_se_ha_movido(self):
        self.coin()
        first = self.moved(sent=4, received=4)
        second = self.moved(origin="KuCoin", destination="Ledger", sent=2, received=2)
        r = self.undo(first)
        self.assertEqual((r.status_code, "KuCoin" in r.json()["detail"]), (409, True))
        self.assertEqual([self.undo(t).status_code for t in (second, first)], [200, 200])

    def test_no_si_cambiaria_el_beneficio_de_una_venta(self):
        item = self.coin(location="KuCoin")
        transfer = self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1)
        self.client.post(f"/api/inversiones/crypto/{item}/vender", json={"amount_sold": 1, "sell_price": 200, "location": "KuCoin"})
        r = self.undo(transfer)
        self.assertEqual((r.status_code, "venta" in r.json()["detail"]), (409, True))
        self.assertEqual(self.lot(item).amount, 2)

    def test_uno_que_no_existe(self):
        self.assertEqual(self.undo("x").status_code, 404)
        self.assertEqual(self.undo(self.coin()).status_code, 404)


class StablecoinTests(TransfersTestCase):
    def stable_move(self, **values):
        return self.move(**{"asset_type": "cash", "asset_key": "USDT", "origin": "KuCoin", "destination": "Kraken", **values})

    def balances(self):
        return {b["location"]: b["amount"] for b in self.portfolio()["stablecoins"]}

    def test_mover_una_parte_y_deshacerlo(self):
        self.stable()
        transfer = self.stable_move(sent=40, received=39).json()["id"]
        self.assertEqual(self.balances(), {"KuCoin": 60, "Kraken": 39})
        self.assertEqual(self.places(), {"KuCoin": {"USDT": 60}, "Kraken": {"USDT": 39}})
        [found] = self.history()
        self.assertEqual((found["symbol"], found["fee"], found["fee_eur"]), ("USDT", 1, 0.9))
        self.assertEqual(self.undo(transfer).status_code, 200)
        self.assertEqual((self.balances(), self.history()), ({"KuCoin": 100}, []))

    def test_moverlo_todo_junta_los_saldos(self):
        self.stable()
        self.stable(amount=D(5), location="Kraken")
        self.assertEqual(self.stable_move(origin="kucoin", destination="kraken", sent=100, received=100).status_code, 201)
        self.assertEqual(self.balances(), {"Kraken": 105})

    def test_no_se_puede_mover_lo_que_no_hay_ni_deshacer_lo_gastado(self):
        self.stable()
        self.assertEqual(self.stable_move(sent=101, received=101).status_code, 400)
        self.assertEqual(self.stable_move(asset_key="DAI").status_code, 404)
        transfer = self.stable_move(sent=100, received=100).json()["id"]
        [row] = self.portfolio()["stablecoins"]
        self.client.put(f"/api/estables/{row['id']}", json={"symbol": "USDT", "amount": 50, "location": "Kraken"})
        self.assertEqual(self.undo(transfer).status_code, 409)
        self.assertEqual(self.balances(), {"Kraken": 50})

    def test_no_es_una_aportacion(self):
        self.stable()
        self.stable_move(sent=40, received=39)
        self.assertEqual(self.client.get("/api/aportaciones").json()["flows"], [])


class CopyTests(TransfersTestCase):
    def restore(self, copy):
        return self.client.post("/api/import/json", content=json.dumps(copy), headers={"Content-Type": "application/json"})

    def copy(self):
        return self.client.get("/api/export/json").json()

    def test_ida_y_vuelta(self):
        self.coin()
        self.stable()
        self.moved(sent=4, received=4)
        self.undo(self.moved(origin="KuCoin", destination="Ledger", sent=1, received=1))
        self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1.5)
        self.moved(asset_type="cash", asset_key="USDT", origin="KuCoin", destination="Ledger", sent=9, received=8)
        copy, places, history = self.copy(), self.portfolio()["places"], self.history()
        self.assertEqual(copy["format"], 4)
        clear_tables(*MODELS[:1])
        r = self.restore(copy)
        self.assertEqual((r.status_code, r.json().get("warning")), (200, None), r.text)
        self.assertEqual((self.portfolio()["places"], self.history()), (places, history))

    def test_una_copia_anterior_avisa_de_que_no_los_trae(self):
        self.coin()
        old = {**self.copy(), "format": 3}
        self.assertIsNone(self.restore(old).json()["warning"])
        self.moved()
        self.assertIn("anterior a los traspasos", self.restore(old).json()["warning"])
        self.assertEqual(self.history(), [])

    def test_datos_que_no_cuadran(self):
        self.coin()
        self.moved()
        copy = self.copy()
        for change in ({"received": None}, {"received": 2}, {"destination": None}, {"symbol": None}, {"coin_id": None}, {"asset_type": "skin"},
                       {"location": "KuCoin"}, {"quantity": None}, {"lot_id": "otro"}, {"operation_on": None}):
            with self.subTest(change):
                movements = [*copy["movements"][:-1], {**copy["movements"][-1], **change}]
                self.assertIn(self.restore({**copy, "movements": movements}).status_code, (400, 422))
        with private_session() as s:
            self.assertEqual(len(ledger.load_transfers(s)), 1)

    def test_una_comision_sin_su_traspaso(self):
        self.coin(location="KuCoin")
        transfer = self.moved(origin="KuCoin", destination="Ledger", sent=2, received=1)
        copy = self.copy()
        self.assertEqual(self.restore(copy).status_code, 200)
        r = self.restore({**copy, "movements": [m for m in copy["movements"] if m["id"] != transfer]})
        self.assertEqual((r.status_code, "traspaso" in r.json()["detail"]), (400, True))


if __name__ == "__main__":
    unittest.main()
