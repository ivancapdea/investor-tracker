"""Las cifras que enseña la página, brutas y netas: las calcula el servidor y aquí están hechas a mano."""
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from tests.base import AppTestCase  # primero: elige la base de datos temporal

from database import DEFAULT_PORTFOLIO, PortfolioSnapshot, PriceHistory, StablecoinBalance, portfolio_session, write_session
from dominio.decimales import exact
from services import portfolio_service as ps
from services.portfolio_view import TOP_ASSETS, build_movers


def day(ago: int) -> str:
    return (datetime.utcnow() - timedelta(days=ago)).strftime("%Y-%m-%d")


def rounded(values):
    if isinstance(values, dict):
        return {k: rounded(v) for k, v in values.items()}
    return round(values, 2) if isinstance(values, float) else values


class ValuationTests(AppTestCase):
    """BTC a 180 € (144 hace 24 h), una skin a 15 € en CSFloat (12 ayer) y 23 en Steam, otra sin precio y 100 USDT a 0,90 €."""

    def setUp(self):
        super().setUp()
        now = datetime.utcnow()
        coin = dict(price_usd=200, price_eur=180, updated_at=now, price_changes_json=json.dumps({"1d": 25.0}))
        self.crypto(amount=2, buy_price=100, fee_eur=5, **coin)
        self.crypto(amount=1, buy_price=50)
        self.skin(market_hash_name="Caja", amount=2, buy_price=10, fee_eur=1, csfloat_price=15, steam_price=23, updated_at=now)
        self.skin(market_hash_name="Sin precio", amount=1, buy_price=7)
        self.add(StablecoinBalance, symbol="USDT", amount=100)
        with write_session(DEFAULT_PORTFOLIO) as s:
            s.add(PriceHistory(asset_type="skin", asset_key="Caja", day=day(1), price_eur=12, steam_price_eur=23, source="csfloat"))
        with ps._state_lock:
            for kind in ps._last_full_start:
                ps._last_full_start[kind] = float("inf")  # sin refrescos: aquí solo se calculan cifras
        self.data = self.portfolio()

    def test_cada_compra(self):
        first, second = self.data["cryptos"]
        self.assertEqual(rounded(first["gross"]), {
            "price_eur": 180, "price_usd": 200, "value_eur": 360, "pnl_eur": 175, "pnl_percentage": 94.59})
        self.assertEqual(rounded(second["net"]), {
            "price_eur": 179.64, "price_usd": 199.6, "value_eur": 179.64, "pnl_eur": 134.64, "pnl_percentage": 299.2})
        skin = self.data["skins"][0]
        self.assertEqual(rounded(skin["gross"]), {"price_eur": 15, "value_eur": 30, "pnl_eur": 9, "pnl_percentage": 42.86})
        self.assertEqual(rounded(skin["net"]), {"price_eur": 14.7, "value_eur": 29.4, "pnl_eur": 8.4, "pnl_percentage": 40})

    def test_sin_cotizacion_vale_su_coste(self):
        skin = self.data["skins"][1]
        for mode in ("gross", "net"):
            self.assertEqual(skin[mode], {"price_eur": 0, "value_eur": 7, "pnl_eur": 0, "pnl_percentage": 0})
        asset = self.data["assets"][2]
        self.assertEqual((asset["asset_key"], asset["net"]["value_eur"], asset["net"]["break_even_percentage"]), ("Sin precio", 7, None))

    def test_las_compras_de_un_activo_juntas(self):
        btc = rounded(self.data["assets"][0])
        self.assertEqual({k: v for k, v in btc.items() if k not in ("gross", "net")}, {
            "asset_type": "crypto", "asset_key": "bitcoin", "asset_name": "BTC", "amount": 3, "buy_price_eur": 75, "buy_price_usd": 83.33,
            "average_cost_eur": 76.67, "total_invested_eur": 230})
        self.assertEqual(btc["gross"], {
            "price_eur": 180, "price_usd": 200, "value_eur": 540, "pnl_eur": 310, "pnl_percentage": 134.78, "break_even_percentage": -57.41})
        self.assertEqual((btc["net"]["value_eur"], btc["net"]["pnl_eur"]), (538.92, 308.92))

    def test_totales(self):
        gross, net = rounded(self.data["summary"]["gross"]), rounded(self.data["summary"]["net"])
        self.assertEqual(gross["total"], {"total_value_eur": 667, "total_invested_eur": 348, "pnl_eur": 319, "pnl_percentage": 91.67})
        self.assertEqual(gross["crypto"], {
            "total_value_eur": 630, "total_invested_eur": 320, "pnl_eur": 310, "pnl_percentage": 96.88, "allocation_percentage": 94.45})
        self.assertEqual(gross["coins"], {"total_value_eur": 540, "total_invested_eur": 230, "pnl_eur": 310, "pnl_percentage": 134.78})
        self.assertEqual((net["total"]["total_value_eur"], net["crypto"]["total_value_eur"], net["skins"]["total_value_eur"]), (665.32, 628.92, 36.4))
        # Lo que no tiene precio en Steam cuenta con su valor: 23 × 2 + 7 y, sin el 15 % que añade Steam, 20 × 2 + 7
        self.assertEqual((gross["steam_value_eur"], net["steam_value_eur"]), (53, 47))
        self.assertEqual(self.data["summary"]["stablecoins_eur"], 90)

    def test_los_totales_brutos_son_los_del_historico(self):
        with portfolio_session(DEFAULT_PORTFOLIO) as s:
            row = s.query(PortfolioSnapshot).one()
            self.assertEqual(float(row.total_value_eur), self.data["summary"]["gross"]["total"]["total_value_eur"])
        resumen = self.client.get("/api/resumen").json()
        self.assertEqual(resumen["breakdown"]["crypto"], rounded(self.data["summary"]["gross"]["crypto"]))

    def test_variacion_de_hoy(self):
        self.assertEqual(rounded(self.data["summary"]["gross"]["day_change"]), {
            "eur": 114, "pct": 25, "missing": 1, "cryptos": 2, "skins": 1})
        self.assertEqual(rounded(self.data["summary"]["net"]["day_change"])["eur"], 113.66)

    def test_reparto(self):
        slices = rounded(self.data["summary"]["gross"])["allocation"]
        self.assertEqual([(s["name"], round(s["value_eur"], 2)) for s in slices], [("BTC", 540), ("USDT", 90), ("Caja", 30), ("Sin precio", 7)])
        self.assertAlmostEqual(sum(s["percentage"] for s in slices), 100)

    def test_el_reparto_junta_los_menores(self):
        for i in range(5):
            self.skin(market_hash_name=f"Pequeña {i}", amount=1, buy_price=1 + i)
        slices = self.portfolio()["summary"]["gross"]["allocation"]
        self.assertEqual(len(slices), TOP_ASSETS + 1)
        self.assertEqual((slices[-1]["name"], slices[-1]["value_eur"]), (None, 6))  # 3 + 2 + 1

    def test_movimientos(self):
        moves = self.data["price_movers"]["1d"]
        btc = rounded(moves["crypto"]["up"][0])
        self.assertEqual((btc["asset_key"], btc["pct"], btc["gross"], btc["net"]["change_eur"]), (
            "bitcoin", 25, {"price_eur": 180, "change_eur": 108, "pnl_eur": 310, "pnl_percentage": 134.78}, 107.78))
        skin = rounded(moves["skins"]["up"][0])
        self.assertEqual((skin["asset_key"], skin["pct"], skin["gross"]["change_eur"], skin["net"]["change_eur"]), ("Caja", 25, 6, 5.88))
        self.assertEqual((moves["crypto"]["has_data"], self.data["price_movers"]["30d"]["skins"]), (True, {"up": [], "down": [], "has_data": False}))

    def test_cartera_vacia(self):
        self.client.delete(f"/api/estables/{self.data['stablecoins'][0]['id']}")
        for kind, items in (("crypto", self.data["cryptos"]), ("skin", self.data["skins"])):
            for item in items:
                self.discard(item["id"])
        data = self.portfolio()
        self.assertEqual((data["assets"], data["summary"]["net"]["day_change"], data["summary"]["net"]["allocation"]), ([], None, []))
        self.assertEqual(data["summary"]["net"]["total"]["pnl_percentage"], 0)

    def test_venta_y_evolucion(self):
        item = self.data["cryptos"][0]["id"]
        self.assertEqual(self.client.post(f"/api/inversiones/crypto/{item}/vender", json={"amount_sold": 1, "sell_price": 200}).status_code, 200)
        self.wait_idle()
        self.assertEqual(self.portfolio()["realized_trades"][0]["received_eur"], 180)
        point = self.client.get("/api/snapshots").json()[0]
        self.assertEqual(point["pnl_eur"], round(point["total_value_eur"] - point["total_invested_eur"], 2))
        self.assertGreater(point["pnl_percentage"], 0)


class SaleEstimateTests(AppTestCase):
    def test_la_venta_guardada_es_la_estimada(self):
        """Los mismos casos que frontend/src/utils/saleEstimate.test.ts: lo que estima la página es lo que se guarda."""
        for case in json.loads(Path(__file__).with_name("ventas.json").read_text(encoding="utf-8")):
            with self.subTest(case["caso"]):
                buy = {"amount": case["amount"], "fee_eur": case["fee_eur"]}
                if case["tipo"] == "crypto":
                    item = self.crypto(**buy, paid_price_eur=case["buy_price_eur"], buy_fx_rate=0.9)
                else:
                    item = self.skin(**buy, buy_price=case["buy_price_eur"])
                sale = self.client.post(f"/api/inversiones/{case['tipo']}/{item}/vender", json={
                    "amount_sold": case["sold"], "sell_price": case["price"], "fee_eur": case["sell_fee_eur"]}).json()
                self.wait_idle()
                self.assertAlmostEqual(sale["pnl_eur"], case["pnl_eur"], 8)
                self.assertAlmostEqual(sale["pnl_percentage"], case["pnl_percentage"], 8)
                self.assertAlmostEqual(sale["remaining_amount"], case["remaining"], 8)
                self.assertAlmostEqual(self.portfolio()["realized_trades"][0]["received_eur"], case["received_eur"], 8)


class MoverTests(unittest.TestCase):
    """Qué activos salen en «Movimientos de precio»."""

    def movers(self, *lots, kind="skins"):
        full = []
        for key, price, pct, *steam in lots:
            figures = {"price_eur": exact(price), "value_eur": exact(price)}
            full.append({"asset_key": key, "asset_name": key, "amount": 1, "total_invested_eur": exact(1), "price_source": "csfloat",
                         "gross": figures, "net": figures, "price_changes": {"7d": {"pct": pct, "steam_pct": steam[0] if steam else None}}})
        return build_movers(*((full, []) if kind == "crypto" else ([], full)))["7d"][kind]

    def names(self, *lots, **kwargs):
        found = self.movers(*lots, **kwargs)
        return [m["asset_key"] for m in found["up"]], [m["asset_key"] for m in found["down"]]

    def test_los_tres_mayores_de_cada_lado(self):
        ups, downs = [(f"s{i}", 50, i) for i in range(1, 6)], [(f"b{i}", 50, -i) for i in range(1, 6)]
        self.assertEqual(self.names(*ups, *downs), (["s5", "s4", "s3"], ["b5", "b4", "b3"]))

    def test_unos_centimos_no_cuentan_en_una_skin(self):
        self.assertEqual(self.names(("mueve 9", 0.59, 18), ("mueve 10", 0.60, 20)), (["mueve 10"], []))
        self.assertEqual(self.names(("moneda", 0.02, 20), kind="crypto"), (["moneda"], []))

    def test_un_cambio_que_se_ve_como_cero_no_sale(self):
        found = self.movers(("quieta", 100_000, 0.004))
        self.assertEqual((found["up"], found["has_data"]), ([], True))

    def test_steam_en_sentido_contrario(self):
        up = self.movers(("a", 50, 10, -5), ("b", 50, 9, 5), ("c", 50, 8))["up"]
        self.assertEqual([m["opposing_steam_pct"] for m in up], [-5, None, None])


if __name__ == "__main__":
    unittest.main()
