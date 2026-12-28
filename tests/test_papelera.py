"""La papelera y el aviso antes de cambiar el beneficio de ventas ya registradas."""
import unittest
from datetime import datetime, timedelta
from decimal import Decimal as D
from unittest import mock

from tests.base import DEFAULT_PORTFOLIO, AppTestCase, ledger, private_session, write_session  # primero: elige la base de datos temporal

from casos_de_uso import papelera
from database import MovementRow
from dominio.libro import void


class TrashTests(AppTestCase):
    def delete(self, item, kind="skin"):
        return self.client.delete(f"/api/inversiones/{kind}/{item}")

    def movements(self):
        with private_session() as s:
            return s.query(MovementRow).count()

    def test_eliminar_quita_la_compra_de_todos_los_calculos(self):
        item = self.skin(market_hash_name="Caja", amount=2, fee_eur=1, steam_price=15, updated_at=datetime.utcnow())
        self.assertEqual(self.delete(item).json()["message"], "Compra enviada a la papelera.")
        data = self.portfolio()
        self.assertEqual((data["skins"], data["realized_trades"]), ([], []))
        self.assertEqual(self.client.get("/api/resumen").json()["total_invested_eur"], 0)
        self.assertNotIn("Caja", self.client.get("/api/export/csv").text)
        self.assertEqual(self.client.get("/api/alertas").json()["assets"], [])
        [trash] = data["trash"]
        self.assertEqual([trash[k] for k in ("id", "asset_type", "asset_name", "amount", "buy_price_eur")], [item, "skin", "Caja", 2, 10])
        days = datetime.fromisoformat(trash["purge_at"]) - datetime.fromisoformat(trash["deleted_at"])
        self.assertEqual(days, timedelta(days=30))

    def test_restaurar_la_deja_como_estaba(self):
        item = self.crypto(amount=2, fee_eur=1, buy_date="2024-01-02")
        before = self.lot(item)
        self.delete(item, "crypto")
        r = self.client.post(f"/api/papelera/{item}/restaurar")
        self.wait_idle()
        self.assertEqual((r.status_code, r.json()), (200, {"message": "Compra de BTC restaurada.", "id": item, "tipo": "crypto"}))
        self.assertEqual((self.lot(item).data, self.portfolio()["trash"]), (before.data, []))
        self.assertEqual(self.client.post(f"/api/papelera/{item}/restaurar").status_code, 404)

    def test_eliminar_definitivamente_no_deja_rastro_en_el_libro(self):
        gone, kept = self.skin(market_hash_name="Secreta"), self.skin(market_hash_name="Otra")
        self.correct(gone, unit_price=D(7))
        self.assertEqual(self.client.delete(f"/api/papelera/{gone}").status_code, 404)  # solo desde la papelera
        self.delete(gone)
        r = self.client.delete(f"/api/papelera/{gone}")
        self.assertEqual(r.json()["message"], "Compra de Secreta eliminada definitivamente.")
        self.assertEqual((self.movements(), self.lot(kept).amount), (1, 1))
        self.assertNotIn("Secreta", self.client.get("/api/export/json").text)
        with write_session(DEFAULT_PORTFOLIO) as s, self.assertRaises(Exception):  # y el libro sigue protegido
            s.query(MovementRow).delete()

    def test_una_compra_con_ventas_no_se_elimina(self):
        item = self.skin(amount=2)
        self.client.post(f"/api/inversiones/skin/{item}/vender", json={"amount_sold": 1, "sell_price": 1})
        r = self.delete(item)
        self.assertEqual(r.status_code, 409)
        self.assertIn("deshaz antes las ventas", r.json()["detail"])
        self.assertEqual(self.lot(item).amount, 1)

    def test_en_la_papelera_no_se_edita_ni_se_vende(self):
        item = self.skin()
        self.delete(item)
        url = f"/api/inversiones/skin/{item}"
        self.assertEqual(self.client.put(url, json={"amount": 1, "buy_price": 1}).status_code, 404)
        self.assertEqual(self.client.post(f"{url}/vender", json={"amount_sold": 1, "sell_price": 1}).status_code, 404)
        self.assertEqual(self.delete(item).status_code, 404)

    def test_se_vacia_sola_a_los_30_dias(self):
        old, recent, kept = (self.skin(market_hash_name=name) for name in "ABC")
        for item, age in ((old, timedelta(days=30, minutes=1)), (recent, timedelta(days=29, hours=23))):
            with write_session(DEFAULT_PORTFOLIO) as s:
                ledger.record(s, void(ledger.load_lot(s, item).data, id=ledger.new_id(), recorded_at=datetime.utcnow() - age))
        papelera.empty_old_trash()
        data = self.portfolio()
        self.assertEqual(([t["id"] for t in data["trash"]], [s["id"] for s in data["skins"]]), ([recent], [kept]))

    def test_restaurada_y_vuelta_a_eliminar_el_plazo_empieza_de_nuevo(self):
        item, days = self.skin(), (60, 45, 5)
        for age in days:
            with write_session(DEFAULT_PORTFOLIO) as s:
                lot = ledger.load_lot(s, item)
                ledger.record(s, void(lot.trashed or lot.data, id=ledger.new_id(), recorded_at=datetime.utcnow() - timedelta(days=age)))
        papelera.empty_old_trash()
        self.assertEqual([t["id"] for t in self.portfolio()["trash"]], [item])

    def test_un_fallo_al_vaciarla_no_detiene_la_app(self):
        with mock.patch.object(papelera, "portfolio_ids", side_effect=RuntimeError("corte")):
            papelera.empty_old_trash()


class SalesNoticeTests(AppTestCase):
    """Corregir una compra recalcula sus ventas: antes de guardarlo se enseña cuánto cambia."""

    def setUp(self):
        super().setUp()
        self.item = self.crypto(amount=4, fee_eur=8, buy_fx_rate=0.9, buy_fx_estimated=True)
        self.client.post(f"/api/inversiones/crypto/{self.item}/vender", json={"amount_sold": 1, "sell_price": 200})  # 180 - 90 - 2

    def edit(self, **changes):
        r = self.client.put(f"/api/inversiones/crypto/{self.item}", json={"amount": 3, "buy_price": 100, **changes})
        self.wait_idle()
        return r

    def pnl(self):
        return self.portfolio()["realized_trades"][0]["pnl_eur"]

    def test_pregunta_antes_de_cambiar_el_beneficio_de_una_venta(self):
        r = self.edit(buy_price=50)
        body = r.json()
        self.assertEqual((r.status_code, body["code"], body["sales"], body["pnl_before_eur"], body["pnl_after_eur"]),
                         (409, "confirm_sales_change", 1, 88, 133))
        self.assertEqual((self.lot(self.item).buy_price, self.pnl()), (100, 88))
        self.assertEqual(self.edit(buy_price=50, confirm_sales_change=True).status_code, 200)
        self.assertEqual((self.lot(self.item).buy_price, self.pnl()), (50, 133))

    def test_no_pregunta_si_las_ventas_no_cambian(self):
        self.assertEqual(self.edit(symbol="XBT").status_code, 200)
        self.assertEqual(self.edit(fee_eur=6).status_code, 200)
        self.assertEqual(self.pnl(), 88)

    def test_la_comision_corregida_es_la_de_lo_que_queda(self):
        self.assertEqual(self.edit(fee_eur=3).json()["pnl_after_eur"], 89)
        self.edit(fee_eur=3, confirm_sales_change=True)
        self.assertEqual((self.lot(self.item).fee_eur, self.lot(self.item).data.fee_eur), (3, 4))

    def test_corregir_las_unidades_no_toca_lo_vendido(self):
        self.assertEqual(self.edit(amount=7, fee_eur=14).status_code, 200)  # la misma comisión por unidad
        self.assertEqual((self.lot(self.item).amount, self.lot(self.item).data.quantity, self.pnl()), (7, 8, 88))

    def test_tambien_al_poner_fechas(self):
        body = {"fechas": [{"id": self.item, "buy_date": "2024-01-02"}]}
        r = self.client.put("/api/inversiones/fechas-compra", json=body)
        self.assertEqual((r.status_code, r.json()["code"], r.json()["pnl_after_eur"]), (409, "confirm_sales_change", 98))
        self.assertIsNone(self.lot(self.item).buy_date)
        r = self.client.put("/api/inversiones/fechas-compra", json={**body, "confirm_sales_change": True})
        self.assertEqual((r.status_code, self.lot(self.item).buy_date, self.pnl()), (200, "2024-01-02", 98))

    def test_la_compra_no_puede_quedar_despues_de_su_venta(self):
        item = self.skin(amount=2)
        self.client.post(f"/api/inversiones/skin/{item}/vender", json={"amount_sold": 1, "sell_price": 1, "sold_on": "2024-01-02"})
        r = self.client.put(f"/api/inversiones/skin/{item}", json={"amount": 1, "buy_price": 10, "buy_date": "2024-01-03"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("2024-01-02", r.json()["detail"])


if __name__ == "__main__":
    unittest.main()
