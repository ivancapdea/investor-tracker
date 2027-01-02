"""Aportaciones y retiradas: se apuntan, se corrigen, van a la papelera, se copian y dan el resultado real."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, suppress
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from tests.base import MODELS, AppTestCase, clear_tables, database, ledger, private_session  # primero

import importar_aportaciones
from dominio.decimales import LARGEST, exact
from routers import investments as portfolio_route
from tests.test_migraciones import MigrationTestCase


class ContributionsTestCase(AppTestCase):
    fx_history = {"2024-01-02": 0.80, "2024-03-01": 0.5}

    def add_flow(self, **values):
        body = {"kind": "deposit", "day": "2024-01-02", "amount": 100, "counterparty": "bank", **values}
        return self.client.post("/api/aportaciones", json=body)

    def flows(self):
        return self.client.get("/api/aportaciones").json()["flows"]

    def real(self, scope="crypto", mode="gross"):
        real = self.portfolio()["real_return"]
        return real[mode][scope]

    def quoted(self, **values):
        return self.crypto(**{"price_usd": 200, "price_eur": 180, "updated_at": datetime.utcnow(), **values})


class FlowTests(ContributionsTestCase):
    def test_apuntar_en_euros(self):
        r = self.add_flow(location=" Binance ", note="")
        self.assertEqual((r.status_code, r.json()["message"], r.json()["warning"]), (201, "Aportación guardada.", None))
        [flow] = self.flows()
        self.assertEqual({k: v for k, v in flow.items() if k not in ("id", "version")}, {
            "kind": "deposit", "day": "2024-01-02", "symbol": "EUR", "amount": 100, "price": 1, "price_currency": "EUR",
            "value_eur": 100, "counterparty": "bank", "location": "Binance", "note": None, "imported": False})

    def test_una_moneda_vale_lo_que_valia_ese_dia(self):
        self.add_flow(kind="withdrawal", symbol="usdt", price_currency="USD", counterparty="unknown")
        [flow] = self.flows()
        self.assertEqual([flow[k] for k in ("symbol", "value_eur", "counterparty")], ["USDT", 80, "unknown"])

    def test_sin_el_cambio_de_ese_dia_avisa(self):
        r = self.add_flow(day="2023-05-05", symbol="USDT", price_currency="USD")
        self.assertIn("aproximado", r.json()["warning"])

    def test_datos_no_validos(self):
        for wrong in ({"amount": 0}, {"kind": "purchase"}, {"counterparty": None}, {"counterparty": "otro"}, {"price": 2},
                      {"price_currency": "USD"}, {"day": "2999-01-01"}, {"symbol": ""}, {"note": "x" * 201}):
            with self.subTest(wrong):
                self.assertEqual(self.add_flow(**wrong).status_code, 422)
        self.assertEqual(self.flows(), [])

    def test_corregir(self):
        self.add_flow()
        [flow] = self.flows()
        body = {"kind": "deposit", "day": "2024-03-01", "amount": 50, "symbol": "USDT", "price": 1, "price_currency": "USD",
                "counterparty": "own_wallet", "version": flow["version"]}
        self.assertEqual(self.client.put(f"/api/aportaciones/{flow['id']}", json=body).status_code, 200)
        [fixed] = self.flows()
        self.assertEqual([fixed[k] for k in ("id", "value_eur", "counterparty")], [flow["id"], 25, "own_wallet"])
        self.assertEqual(self.client.put(f"/api/aportaciones/{flow['id']}", json=body).status_code, 409)  # versión antigua
        body |= {"version": fixed["version"], "kind": "withdrawal"}
        self.assertEqual(self.client.put(f"/api/aportaciones/{flow['id']}", json=body).status_code, 400)

    def test_corregir_la_nota_no_cambia_lo_que_valia(self):
        self.add_flow(symbol="USDT", price_currency="USD")
        self.fx_history = {}  # ya no se puede consultar el cambio de ese día
        [flow] = self.flows()
        body = {k: flow[k] for k in ("kind", "day", "amount", "symbol", "price", "price_currency", "counterparty", "version")}
        r = self.client.put(f"/api/aportaciones/{flow['id']}", json={**body, "note": "algo"})
        self.assertEqual((r.status_code, r.json()["warning"]), (200, None))
        self.assertEqual([self.flows()[0][k] for k in ("note", "value_eur")], ["algo", 80])

    def test_corregir_la_nota_no_redondea_las_cifras(self):
        figures = {"amount": "0.123456789012345678", "price": "60000.123456789012345678"}
        self.add_flow(symbol="BTC", **figures)
        [flow] = self.flows()
        seen = {k: flow[k] for k in ("version", "kind", "day", "symbol", "amount", "price", "price_currency", "counterparty")}
        self.assertEqual(self.client.put(f"/api/aportaciones/{flow['id']}", json={**seen, "note": "otra"}).status_code, 200)
        with private_session() as session:
            last = session.query(database.MovementRow).filter_by(kind="correction").one()
            self.assertEqual((str(last.quantity), str(last.unit_price)), tuple(figures.values()))

    def test_papelera(self):
        self.add_flow()
        [flow] = self.flows()
        url = f"/api/aportaciones/{flow['id']}"
        self.assertEqual(self.client.delete(f"{url}?version=otra").status_code, 409)
        self.assertEqual(self.client.delete(f"{url}?version={flow['version']}").status_code, 200)
        [trash] = self.portfolio()["trash"]
        self.assertEqual([trash[k] for k in ("asset_type", "asset_name", "amount", "buy_price_eur", "buy_date")],
                         ["cash", "Aportación en EUR", 100, 1, "2024-01-02"])
        self.assertEqual(self.flows(), [])
        self.assertEqual(self.client.delete(f"{url}?version={flow['version']}").status_code, 404)
        r = self.client.post(f"/api/papelera/{flow['id']}/restaurar")
        self.assertEqual(r.json(), {"message": "Aportación en EUR restaurada.", "id": flow["id"], "tipo": "cash"})
        [back] = self.flows()
        self.client.delete(f"{url}?version={back['version']}")
        self.assertEqual(self.client.delete(f"/api/papelera/{flow['id']}").status_code, 200)
        self.assertEqual(self.portfolio()["trash"], [])

    def test_una_aportacion_no_es_una_compra(self):
        self.add_flow()
        [flow] = self.flows()
        data = self.portfolio()
        self.assertEqual((data["cryptos"], data["skins"], data["assets"], data["realized_trades"]), ([], [], [], []))
        self.assertEqual(self.client.get("/api/resumen").json()["total_invested_eur"], 0)
        body = {"amount": 1, "buy_price": 1, "version": flow["version"]}
        self.assertEqual(self.client.put(f"/api/inversiones/crypto/{flow['id']}", json=body).status_code, 404)

    def test_una_compra_no_es_una_aportacion(self):
        item = self.crypto()
        with private_session() as s:
            version = ledger.load_lot(s, item).version
        self.assertEqual(self.client.delete(f"/api/aportaciones/{item}?version={version}").status_code, 404)


class RealReturnTests(ContributionsTestCase):
    def test_cuenta_el_dinero_y_no_las_compras(self):
        self.quoted()  # costó 90 € y vale 180 €
        self.add_flow(amount=300)
        self.add_flow(kind="withdrawal", amount=50, counterparty="unknown")
        crypto = self.real()
        self.assertEqual([crypto[k] for k in ("contributed_eur", "withdrawn_eur", "value_eur", "result_eur", "worst_case_eur")],
                         [300, 50, 180, -70, -120])
        self.assertEqual((crypto["unknown_out_eur"], crypto["unreconciled_eur"]), (50, -160))  # la compra gana 90

    def test_con_la_comision_de_venta_vale_menos(self):
        self.quoted()
        self.add_flow()
        self.assertLess(self.real(mode="net")["result_eur"], self.real()["result_eur"])

    def test_sin_aportaciones_apuntadas_no_se_inventa(self):
        self.quoted()
        self.skin(steam_price=15, updated_at=datetime.utcnow())
        self.assertIsNone(self.real())
        self.assertIsNone(self.real("total"))
        self.assertEqual(self.real("skins")["result_eur"], 5)

    def test_una_retirada_no_dice_de_donde_salio_el_dinero(self):
        self.quoted()
        self.add_flow(kind="withdrawal")
        self.assertIsNone(self.real())
        self.assertIsNone(self.real("total"))

    def test_las_cifras_son_de_un_mismo_momento(self):
        """Un saldo que cambia mientras se lee la cartera no puede aparecer sin su aportación."""
        self.client.post("/api/estables", json={"symbol": "EURC", "amount": 100, "external": True})
        before = self.real()["result_eur"]
        original = portfolio_route.build_stablecoins

        def meanwhile(*args):
            other = sqlite3.connect(database.engine.url.database, timeout=0)
            with closing(other), suppress(sqlite3.OperationalError):  # si no la dejan escribir, también vale
                other.execute("update stablecoin_balances set amount = '500'")
                other.commit()
            return original(*args)

        with patch.object(portfolio_route, "build_stablecoins", meanwhile):
            self.assertEqual(self.real()["result_eur"], before)

    def test_unas_monedas_estables_sin_origen_tampoco(self):
        self.client.post("/api/estables", json={"symbol": "USDT", "amount": 100})
        self.assertIsNone(self.real())
        self.add_flow()
        self.assertEqual(self.real()["result_eur"], -10)

    def test_comprar_con_dinero_nuevo_no_cambia_el_resultado(self):
        self.net.coins = {"bitcoin": {"usd": 100, "eur": 90}}
        self.add_flow()
        self.client.post("/api/estables", json={"symbol": "EURC", "amount": 80})
        before = self.real()["result_eur"]
        today = date.today().isoformat()
        body = dict(tipo="crypto", coin_id="bitcoin", symbol="BTC", amount=1, buy_price=100, buy_date=today, fee_eur=2)
        self.post(**body, new_money=True)
        self.assertAlmostEqual(self.real()["result_eur"], before - 2)
        [coin] = self.portfolio()["cryptos"]
        self.assertTrue(coin["new_money"])

    def test_corregir_borrar_y_restaurar_la_compra_mueve_lo_aportado(self):
        r = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100, buy_date="2024-01-02", new_money=True)
        item = r.json()["id"]
        self.assertEqual(self.real()["contributed_eur"], 80)
        url = f"/api/inversiones/crypto/{item}"
        self.client.put(url, json={"amount": 2, "buy_price": 100})
        self.assertEqual(self.real()["contributed_eur"], 160)
        self.client.delete(url)
        self.assertEqual(self.real()["contributed_eur"], 0)
        self.client.post(f"/api/papelera/{item}/restaurar")
        self.assertEqual(self.real()["contributed_eur"], 160)
        self.client.put(url, json={"amount": 2, "buy_price": 100, "new_money": False})
        self.assertIsNone(self.real())

    def test_lo_que_se_cobra_en_el_banco_es_una_retirada(self):
        item = self.crypto(amount=2)
        self.add_flow()
        for to_bank in (False, True):
            r = self.client.post(f"/api/inversiones/crypto/{item}/vender",
                                 json={"amount_sold": 1, "sell_price": 100, "sold_on": "2024-01-02", "fee_eur": 1, "to_bank": to_bank})
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.real()["withdrawn_eur"], 79)

    def test_una_skin_se_paga_siempre_de_fuera(self):
        item = self.skin(amount=2, fee_eur=1, steam_price=15, updated_at=datetime.utcnow())
        self.client.post(f"/api/inversiones/skin/{item}/vender", json={"amount_sold": 1, "sell_price": 12})
        skins = self.real("skins")
        self.assertEqual([skins[k] for k in ("contributed_eur", "withdrawn_eur", "result_eur", "unreconciled_eur")], [21, 12, 6, 0])
        self.assertEqual((skins["annual_pct"], skins["annual_missing"]), (None, "undated"))

    def test_rentabilidad_anual(self):
        self.add_flow(day=(date.today() - timedelta(days=365)).isoformat())
        self.client.post("/api/estables", json={"symbol": "EURC", "amount": 110})
        self.assertAlmostEqual(self.real()["annual_pct"], 10)


class StablecoinTests(ContributionsTestCase):
    """Cambiar un saldo a mano sin decir por qué parecería una ganancia."""

    def balance(self):
        [coin] = self.portfolio()["stablecoins"]
        return coin

    def test_el_dinero_nuevo_queda_apuntado(self):
        self.client.post("/api/estables", json={"symbol": "USDT", "amount": 100, "location": "KuCoin", "external": True})
        coin = self.balance()
        self.assertAlmostEqual(self.real()["result_eur"], 0)
        url = f"/api/estables/{coin['id']}"
        self.client.put(url, json={"symbol": "USDT", "amount": 130, "external": True})
        self.client.put(url, json={"symbol": "USDT", "amount": 120, "external": True})
        self.client.put(url, json={"symbol": "USDT", "amount": 110})  # una corrección: no entra ni sale nada
        self.assertEqual([(f["kind"], f["amount"], f["location"]) for f in self.flows()],
                         [("withdrawal", 10, None), ("deposit", 30, None), ("deposit", 100, "KuCoin")])
        self.client.delete(f"{url}?version={self.balance()['version']}&external=true")
        self.assertEqual((self.flows()[0]["kind"], self.flows()[0]["amount"]), ("withdrawal", 110))

    def test_cambiar_de_moneda_no_es_una_aportacion(self):
        self.client.post("/api/estables", json={"symbol": "USDT", "amount": 100})
        r = self.client.put(f"/api/estables/{self.balance()['id']}", json={"symbol": "USDC", "amount": 130, "external": True})
        self.assertEqual((r.status_code, self.balance()["symbol"], self.flows()), (400, "USDT", []))


class BalanceTests(ContributionsTestCase):
    """Pagar con un saldo o cobrar en él lo ajusta a la vez que se guarda la compra o la venta."""

    def setUp(self):
        super().setUp()
        self.client.post("/api/estables", json={"symbol": "USDT", "amount": 100, "location": "KuCoin"})

    def balances(self):
        return {c["symbol"]: c["amount"] for c in self.portfolio()["stablecoins"]}

    def adjustment(self, amount, **values):
        [coin] = self.portfolio()["stablecoins"]
        return {"id": coin["id"], "version": coin["version"], "amount": amount, **values}

    def buy(self, balance, **values):
        return self.post(**{**dict(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=60, buy_date="2024-01-02"), **values},
                         balance=balance)

    def sell(self, item, balance, kind="crypto", **values):
        return self.client.post(f"/api/inversiones/{kind}/{item}/vender", json={"amount_sold": 1, "sell_price": 50, "balance": balance, **values})

    def test_pagar_con_un_saldo_lo_descuenta(self):
        self.assertEqual(self.buy(self.adjustment(60.5)).status_code, 201)
        self.assertEqual((self.balances(), self.flows()), ({"USDT": 39.5}, []))

    def test_si_se_gasta_entero_desaparece(self):
        self.buy(self.adjustment(100))
        self.assertEqual(self.balances(), {})

    def test_se_gasta_entero_aunque_la_pagina_lo_reciba_con_menos_cifras(self):
        self.add(database.StablecoinBalance, symbol="DAI", amount=exact("62.791411042944832515"))
        [_, coin] = self.portfolio()["stablecoins"]
        self.buy({k: coin[k] for k in ("id", "version", "amount")})
        self.assertEqual(self.balances(), {"USDT": 100})

    def test_si_no_se_puede_descontar_no_se_guarda_la_compra(self):
        old = self.adjustment(10)
        self.buy(old)
        for balance, code in ((self.adjustment(90.01), 400), (old, 409), ({**old, "id": 999}, 404), (self.adjustment(0), 422)):
            with self.subTest(code):
                self.assertEqual(self.buy(balance).status_code, code)
        self.assertEqual((self.balances(), len(self.portfolio()["cryptos"])), ({"USDT": 90}, 1))

    def test_cobrar_en_un_saldo_lo_aumenta(self):
        self.assertEqual(self.sell(self.crypto(), self.adjustment(49)).status_code, 200)
        self.assertEqual((self.balances(), self.flows()), ({"USDT": 149}, []))

    def test_un_saldo_no_pasa_de_lo_que_admite_una_copia(self):
        self.add(database.StablecoinBalance, symbol="DAI", amount=LARGEST)
        [coin] = [c for c in self.portfolio()["stablecoins"] if c["symbol"] == "DAI"]
        self.assertEqual(self.sell(self.crypto(), {**{k: coin[k] for k in ("id", "version")}, "amount": 1}).status_code, 400)

    def test_cobrar_en_un_saldo_nuevo_lo_crea(self):
        r = self.sell(self.crypto(), {"symbol": "USDC", "amount": 49, "location": " Binance "})
        self.assertEqual((r.status_code, self.balances()), (200, {"USDT": 100, "USDC": 49}))
        self.assertEqual(self.portfolio()["stablecoins"][-1]["location"], "Binance")

    def test_si_la_venta_no_vale_el_saldo_no_cambia(self):
        item = self.crypto()
        self.assertEqual(self.sell(item, self.adjustment(49), amount_sold=2).status_code, 400)
        self.assertEqual(self.sell(item, {**self.adjustment(49), "version": "otra"}).status_code, 409)
        self.assertEqual((self.balances(), self.lot(item).amount), ({"USDT": 100}, 1))

    def test_no_se_puede_pagar_o_cobrar_de_dos_formas(self):
        balance = self.adjustment(10)
        self.assertEqual(self.buy(balance, new_money=True).status_code, 422)
        self.assertEqual(self.post(tipo="skin", market_hash_name="Caja", amount=1, buy_price=10, balance=balance).status_code, 422)
        self.assertEqual(self.sell(self.crypto(), balance, to_bank=True).status_code, 422)
        self.assertEqual(self.sell(self.skin(), balance, kind="skin").status_code, 400)
        self.assertEqual(self.balances(), {"USDT": 100})


class CopyTests(ContributionsTestCase):
    def restore(self, copy):
        return self.client.post("/api/import/json", content=json.dumps(copy), headers={"Content-Type": "application/json"})

    def test_ida_y_vuelta(self):
        self.add_flow(note="algo", location="Binance")
        self.add_flow(kind="withdrawal", symbol="USDT", price_currency="USD", counterparty="spending")
        copy, flows = self.client.get("/api/export/json").json(), self.flows()
        self.assertEqual(copy["format"], 4)
        clear_tables(*MODELS[:1])
        r = self.restore(copy)
        self.assertEqual((r.status_code, r.json()["warning"]), (200, None))
        self.assertEqual(self.flows(), flows)

    def test_una_copia_anterior_avisa_de_que_no_las_trae(self):
        old = {**self.client.get("/api/export/json").json(), "format": 2}
        self.assertIsNone(self.restore(old).json()["warning"])
        self.add_flow()
        r = self.restore(old)
        self.assertIn("anterior a las aportaciones", r.json()["warning"])
        self.assertEqual(self.flows(), [])

    def test_datos_que_no_cuadran(self):
        self.add_flow()
        copy = self.client.get("/api/export/json").json()
        for change in ({"counterparty": None}, {"counterparty": "x"}, {"symbol": None}, {"asset_type": "crypto"}, {"kind": "purchase"},
                       {"quantity": 0}, {"unit_price": 10}, {"currency": "USD"}):
            with self.subTest(change):
                wrong = json.loads(json.dumps(copy))
                wrong["movements"][0].update(change)
                self.assertEqual(self.restore(wrong).status_code, 422)
        self.assertEqual(len(self.flows()), 1)


    def test_una_compra_solo_puede_venir_del_banco(self):
        self.crypto()
        self.skin()
        copy = self.client.get("/api/export/json").json()
        for row in (0, 1):
            for source in ("own_wallet", "bank"):
                wrong = json.loads(json.dumps(copy))
                wrong["movements"][row]["counterparty"] = source
                valid = source == "bank" and wrong["movements"][row]["asset_type"] == "crypto"
                self.assertEqual(self.restore(wrong).status_code, 200 if valid else 422)


class ImportTests(ContributionsTestCase):
    HEADER = "identificador,fecha,tipo,cantidad,moneda,precio,divisa,contraparte,cuenta,nota\n"

    def run_import(self, text, *options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "movimientos.csv"
            path.write_text(self.HEADER + text, encoding="utf-8")
            lines = []
            return importar_aportaciones.main([str(path), *options], show=lines.append), "\n".join(lines)

    ROWS = "a1,2024-01-02,entrada,100,EUR,1,EUR,banco,Binance,\na2,2024-01-02,salida,50,USDT,1,USD,desconocida,KuCoin,Sin destino\n"

    def test_por_defecto_solo_enseña_lo_que_haria(self):
        code, text = self.run_import(self.ROWS)
        self.assertEqual((code, self.flows()), (0, []))
        self.assertIn("2 movimientos", text)
        self.assertIn("--guardar", text)

    def test_guardar_dos_veces_no_duplica(self):
        for added in (2, 0):
            code, text = self.run_import(self.ROWS, "--guardar")
            self.assertEqual(code, 0)
            self.assertIn(f"Guardados: {added}", text)
        self.assertEqual([(f["kind"], f["value_eur"], f["counterparty"], f["imported"]) for f in self.flows()],
                         [("withdrawal", 40, "unknown", True), ("deposit", 100, "bank", True)])

    def test_ampliarlo_no_necesita_el_cambio_de_los_que_ya_estan(self):
        self.run_import(self.ROWS, "--guardar")
        self.fx_history = {}
        code, text = self.run_import(self.ROWS + "a3,2024-01-02,entrada,50,EUR,1,EUR,banco,,\n", "--guardar")
        self.assertEqual((code, len(self.flows())), (0, 3), text)

    def test_unas_comillas_sin_cerrar_no_se_tragan_filas(self):
        first, second = self.ROWS.splitlines()
        for text in (f'{first}"x\n{second}\n', f'{first}"x\n{second}"\n', f"{first},de más\n", "a1,2024-01-02,entrada\n"):
            with self.subTest(text):
                self.assertEqual((self.run_import(text, "--guardar")[0], self.flows()), (1, []))

    def test_uno_eliminado_no_vuelve(self):
        self.run_import(self.ROWS, "--guardar")
        flow = self.flows()[0]
        self.client.delete(f"/api/aportaciones/{flow['id']}?version={flow['version']}")
        self.run_import(self.ROWS, "--guardar")
        self.assertEqual(len(self.flows()), 1)

    def test_un_error_no_guarda_nada(self):
        for wrong, reason in (("a1,ayer,entrada,1,EUR,1,EUR,banco,,\n", "fecha"), ("a1,2024-01-02,otra,1,EUR,1,EUR,banco,,\n", "tipo"),
                              (",2024-01-02,entrada,1,EUR,1,EUR,banco,,\n", "identificador"), ("b1,2024-01-02,entrada,1,EUR,1,EUR,banco,,\n", "repetido"),
                              ("a1,2023-05-05,entrada,1,USDT,1,USD,banco,,\n", "cambio")):
            with self.subTest(reason):
                code, text = self.run_import(self.ROWS.replace("a1", "b1").replace("a2", "b2") + wrong, "--guardar")
                self.assertEqual((code, self.flows()), (1, []))
                self.assertIn(reason, text)


class MigrationTests(MigrationTestCase):
    def test_el_libro_anterior_queda_igual(self):
        self.migrate_to("0004")
        columns = [row[1] for row in self.query("pragma table_info(movements)")]
        self.sql("insert into movements (portfolio_id, id, kind, lot_id, recorded_at, asset_type, market_hash_name, quantity, unit_price, "
                 "currency, fee_eur, origin) values (1, 'c', 'purchase', 'c', '2026-01-01 00:00:00', 'skin', 'Caja', '1', '10', 'EUR', '0', 'user')")
        before = self.query(f"select {', '.join(columns)} from movements")
        database.init_db()
        self.assert_schema_is_current()
        self.assertEqual(self.query(f"select {', '.join(columns)} from movements"), before)
        self.assertEqual(self.query("select counterparty, location, note from movements"), [(None, None, None)])
        with self.assertRaises(sqlite3.IntegrityError):  # sigue protegido
            self.sql("delete from movements")


if __name__ == "__main__":
    unittest.main()
