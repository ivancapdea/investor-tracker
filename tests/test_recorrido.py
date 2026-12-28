"""
Recorrido completo de una cartera inventada a través de la API, con las cifras calculadas a mano.
Fija lo que la aplicación responde hoy: reorganizar el código no debe cambiar nada de esto.
"""
from datetime import date

from tests.base import AppTestCase  # primero: elige la base de datos temporal

from database import CryptoInvestment, SkinInvestment

AK = "AK-47 | Redline (Field-Tested)"


def pick(row, *fields):
    return {field: row[field] for field in fields}


class JourneyTests(AppTestCase):
    """Cambio: 0,80 el 2024-01-02 y 0,90 hoy. BTC cotiza a 150 $ (135 €), ETH no tiene precio y la skin vale 12 €."""

    def setUp(self):
        super().setUp()
        self.net.coins = {"bitcoin": {"usd": 150, "eur": 135}}
        self.net.csfloat, self.net.steam = 12 / 0.9 * 100, 16.0
        self.btc = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=2, buy_price=100,
                             buy_date="2024-01-02", fee_eur=4).json()
        self.eth = self.post(tipo="crypto", coin_id="zzz", symbol="ZZZ", amount=3, buy_price=50,
                             buy_currency="EUR").json()
        self.ak = self.post(tipo="skin", market_hash_name="AK-47 | Redline", wear="Field-Tested", amount=4, buy_price=10,
                            buy_date="2024-01-02", fee_eur=2).json()
        self.client.post("/api/estables", json={"symbol": "USDT", "amount": 100})

    def sell(self, tipo, item_id, **body):
        r = self.client.post(f"/api/inversiones/{tipo}/{item_id}/vender", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def summary(self):
        data = self.client.get("/api/resumen").json()
        self.wait_idle()
        return data

    def test_registrar(self):
        self.assertEqual(self.btc, {"message": "Inversión de criptomoneda registrada con éxito.", "warning": None,
                                    "id": self.btc["id"], "tipo": "crypto"})
        self.assertEqual(self.ak, {"message": "Inversión de CS Skin registrada con éxito.", "warning": None,
                                   "id": self.ak["id"], "tipo": "skin"})

    def test_valoracion_de_cada_posicion(self):
        data = self.portfolio()
        fields = ("buy_price_eur", "paid_price_eur", "buy_fx_rate", "buy_fx_estimated", "fee_eur", "current_price_eur",
                  "total_invested_eur", "total_value_eur", "pnl_eur")
        # El porcentaje llega sin redondear
        self.assertEqual([(*pick(c, *fields).values(), round(c["pnl_percentage"], 2)) for c in data["cryptos"]], [
            (80, None, 0.8, False, 4, 135, 164, 270, 106, 64.63),  # 2 × 100 $ × 0,80 + 4
            (50, 50, 0.9, True, 0, 0, 150, 150, 0, 0),  # sin cotización: vale lo que costó
        ])
        fields = ("asset_name", "buy_price_eur", "fee_eur", "precio_csfloat", "precio_steam", "price_real_eur",
                  "price_source", "total_invested_eur", "total_value_eur", "pnl_eur")
        self.assertEqual([(*pick(s, *fields).values(), round(s["pnl_percentage"], 2)) for s in data["skins"]],
                         [(AK, 10, 2, 12, 16, 12, "csfloat", 42, 48, 6, 14.29)])
        self.assertEqual([pick(b, "symbol", "price_eur", "value_eur") for b in data["stablecoins"]],
                         [{"symbol": "USDT", "price_eur": 0.9, "value_eur": 90}])

    def test_totales(self):
        self.assertEqual(self.summary(), {
            "total_value_eur": 558, "total_invested_eur": 446, "total_pnl_eur": 112, "total_pnl_percentage": 25.11,
            "total_realized_pnl_eur": 0, "usd_eur_rate": 0.9,
            "breakdown": {
                "crypto": {"total_value_eur": 510, "total_invested_eur": 404, "pnl_eur": 106, "pnl_percentage": 26.24,
                           "allocation_percentage": 91.4},
                "skins": {"total_value_eur": 48, "total_invested_eur": 42, "pnl_eur": 6, "pnl_percentage": 14.29,
                          "allocation_percentage": 8.6},
            },
        })
        [snapshot] = self.client.get("/api/snapshots").json()
        self.assertEqual(pick(snapshot, "total_value_eur", "total_invested_eur", "crypto_value_eur", "skins_value_eur"),
                         {"total_value_eur": 558, "total_invested_eur": 446, "crypto_value_eur": 510, "skins_value_eur": 48})

    def test_vender_deshacer_y_volver_a_las_mismas_cifras(self):
        before = self.portfolio(), self.summary()

        # Parcial: 0,5 × 160 $ × 0,90 = 72; menos 1 de comisión, 40 de coste y 1 de la comisión de compra
        part = self.sell("crypto", self.btc["id"], amount_sold=0.5, sell_price=160, fee_eur=1)
        part["pnl_percentage"] = round(part["pnl_percentage"], 2)
        self.assertEqual(pick(part, "message", "warning", "pnl_eur", "pnl_percentage", "remaining_amount"), {
            "message": "Venta de criptomoneda registrada con éxito.", "warning": None,
            "pnl_eur": 30, "pnl_percentage": 73.17, "remaining_amount": 1.5})
        # Total: 4 × 9 = 36; menos 0,5 de comisión y 42 de coste
        whole = self.sell("skin", self.ak["id"], amount_sold=4, sell_price=9, fee_eur=0.5, sold_on="2024-02-01")
        whole["pnl_percentage"] = round(whole["pnl_percentage"], 2)
        self.assertEqual(pick(whole, "message", "pnl_eur", "pnl_percentage", "remaining_amount"), {
            "message": "Venta de skin registrada con éxito.", "pnl_eur": -6.5, "pnl_percentage": -15.48,
            "remaining_amount": 0})

        data = self.portfolio()
        self.assertEqual(data["skins"], [])
        self.assertEqual(pick(data["cryptos"][0], "amount", "fee_eur", "total_invested_eur", "total_value_eur"),
                         {"amount": 1.5, "fee_eur": 3, "total_invested_eur": 123, "total_value_eur": 202.5})
        fields = ("asset_type", "asset_name", "detail", "amount_sold", "buy_price_eur", "sell_price_eur", "pnl_eur",
                  "buy_date", "fees_eur", "can_undo")
        self.assertEqual([tuple(pick(t, *fields).values()) for t in data["realized_trades"]], [
            ("crypto", "BTC", "btc", 0.5, 80, 144, 30, "2024-01-02", 2, True),
            ("skin", AK, "Field-Tested", 4, 10, 9, -6.5, "2024-01-02", 2.5, True),
        ])
        self.assertEqual(self.summary()["total_realized_pnl_eur"], 23.5)
        csv = self.client.get("/api/export/csv?scope=trades").text
        self.assertIn(",crypto,BTC,btc,0.5,80.0,144.0,72.0,2.0,2024-01-02,30.0,73.17", csv)
        self.assertIn(f",skin,{AK},Field-Tested,4.0,10.0,9.0,36.0,2.5,2024-01-02,-6.5,-15.48", csv)

        results = []
        for trade in data["realized_trades"]:
            r = self.client.post(f"/api/realized-trades/{trade['id']}/deshacer", json={"sale_ref": trade["sale_ref"]})
            results.append((r.json()["result"], r.json()["message"]))
            self.wait_idle()
        self.assertEqual(results, [
            ("merged", "Venta deshecha: 0,5 u. de BTC, de vuelta en su compra."),
            ("recreated", f"Venta deshecha: compra de {AK} creada de nuevo, con 4 u."),
        ])
        after = self.portfolio(), self.summary()
        self.assertEqual(after[1], before[1])
        ignored = {"id", "version", "prices_updated_at"}
        for kind in ("cryptos", "skins", "stablecoins", "realized_trades"):
            strip = [[{k: v for k, v in row.items() if k not in ignored} for row in p[0][kind]] for p in (before, after)]
            self.assertEqual(strip[0], strip[1])

    def test_editar(self):
        r = self.client.put(f"/api/inversiones/crypto/{self.btc['id']}", json={"amount": 3, "buy_price": 110, "fee_eur": 5})
        self.assertEqual(r.json(), {"message": "Inversión crypto actualizada correctamente.", "warning": None,
                                    "id": self.btc["id"], "tipo": "crypto"})
        self.assertEqual(pick(self.portfolio()["cryptos"][0], "total_invested_eur", "total_value_eur"),
                         {"total_invested_eur": 269, "total_value_eur": 405})  # 3 × 110 $ × 0,80 + 5

    def test_poner_fechas(self):
        r = self.client.put("/api/inversiones/fechas-compra",
                            json={"fechas": [{"id": self.btc["id"], "buy_date": "2023-05-05"}]})
        self.assertEqual(r.json(), {
            "message": "1 fecha guardada.", "cost_change_eur": 0,
            "warning": "No se pudo consultar el cambio USD/EUR de 1 de ellas: siguen en la lista para que lo intentes más tarde.",
        })

    def test_restaurar(self):
        self.sell("crypto", self.btc["id"], amount_sold=0.5, sell_price=160, fee_eur=1)
        before = self.portfolio(), self.summary()
        copy = self.client.get("/api/export/json").json()
        self.client.delete(f"/api/inversiones/skin/{self.ak['id']}")
        r = self.client.post("/api/import/json", json=copy).json()
        self.assertRegex(r.pop("previous_backup"), r"^inversiones_\d{8}_\d{6}_\d{6}_pre_restauracion\.db$")
        self.assertEqual(r, {"message": "Copia restaurada correctamente.", "warning": None, "cryptos": 2, "skins": 1,
                             "realized_trades": 1, "portfolio_snapshots": 1})
        after = self.portfolio(), self.summary()
        for kind in ("cryptos", "skins", "stablecoins", "realized_trades"):
            changes = [[{k: v for k, v in row.items() if k not in ("version", "price_changes")} for row in p[0][kind]] for p in (before, after)]
            self.assertEqual(changes[0], changes[1])
        self.assertEqual(after[1], before[1])

    def test_errores(self):
        crypto, skin = f"/api/inversiones/crypto/{self.btc['id']}", f"/api/inversiones/skin/{self.ak['id']}"
        buy, sale = {"amount": 1, "buy_price": 1}, {"amount_sold": 1, "sell_price": 1}
        future = date.today().replace(year=date.today().year + 1, day=1).isoformat()
        cases = [
            ("PUT", "/api/inversiones/otra/1", {**buy, "version": "x"}, 400, "Tipo de inversión inválido. Debe ser 'crypto' o 'skin'."),
            ("DELETE", "/api/inversiones/otra/1?version=x", None, 400, "Tipo de inversión inválido. Debe ser 'crypto' o 'skin'."),
            ("PUT", "/api/inversiones/crypto/999", buy, 404, "Inversión crypto con ID 999 no encontrada."),
            ("DELETE", "/api/inversiones/skin/999", None, 404, "Inversión skin con ID 999 no encontrada."),
            ("POST", "/api/inversiones/crypto/999/vender", sale, 404, "Inversión crypto con ID 999 no encontrada."),
            ("POST", "/api/inversiones", {"tipo": "crypto", **buy}, 422,
             "Para activos 'crypto' son obligatorios 'coin_id' y 'symbol'."),
            ("POST", "/api/inversiones", {"tipo": "skin", **buy}, 422,
             "Para activos 'skin' es obligatorio 'market_hash_name'."),
            ("POST", "/api/inversiones", {"tipo": "skin", "market_hash_name": "X", "amount": 1.5, "buy_price": 1}, 400,
             "La cantidad para skins debe ser un número entero mayor o igual a 1."),
            ("PUT", skin, {"amount": 1.5, "buy_price": 1}, 400,
             "La cantidad para skins debe ser un número entero mayor o igual a 1."),
            ("POST", f"{skin}/vender", {"amount_sold": 0.5, "sell_price": 1}, 400,
             "La cantidad para skins debe ser un número entero mayor o igual a 1."),
            ("POST", f"{skin}/vender", {"amount_sold": 5, "sell_price": 1}, 400,
             "La cantidad a vender (5) supera la posición disponible (4)."),
            ("POST", f"{crypto}/vender", {**sale, "sold_on": "2024-01-01"}, 400,
             "La fecha de venta no puede ser anterior a la de compra (2024-01-02)."),
            ("PUT", "/api/inversiones/fechas-compra", {"fechas": [{"id": 999, "buy_date": "2024-01-02"}]}, 404,
             "Alguna de las compras ya no existe. Recarga la página e inténtalo de nuevo."),
            ("DELETE", "/api/realized-trades/999", None, 404,
             "Operación con ID 999 no encontrada. Puede que ya se haya deshecho o borrado."),
        ]
        before = [self.get(CryptoInvestment, self.btc["id"]).amount, self.get(SkinInvestment, self.ak["id"]).amount]
        for method, url, body, status, detail in cases:
            with self.subTest(method=method, url=url, body=body):
                r = self.client.request(method, url, json=body)
                self.assertEqual((r.status_code, r.json()["detail"]), (status, detail))
        self.assertEqual(self.client.post(f"{crypto}/vender", json={**sale, "sold_on": future}).status_code, 422)
        after = [self.get(CryptoInvestment, self.btc["id"]).amount, self.get(SkinInvestment, self.ak["id"]).amount]
        self.assertEqual(before, after)
