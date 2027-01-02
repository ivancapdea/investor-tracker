"""Dos carteras en la misma base no se mezclan en ninguna ruta, exportación ni restauración."""
import json
import re
import threading
import unittest
from datetime import datetime, timedelta
from unittest import mock

from tests.base import AppTestCase, clear_tables, ledger, main  # primero: elige la base de datos temporal

from sqlalchemy import exists, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

import proveedores
from casos_de_uso import papelera
from database import (
    DEFAULT_PORTFOLIO, AlertEvent, MovementRow, Portfolio, PortfolioSnapshot, PriceAlert, SessionLocal, StablecoinBalance, portfolio_session,
    write_session,
)
from dominio.libro import void
from routers.cartera import current_portfolio
from services import alerts, portfolio_service as ps

MINE, OTHER = DEFAULT_PORTFOLIO, 2
PRIVATE = (MovementRow, PortfolioSnapshot, StablecoinBalance, PriceAlert, AlertEvent)


class TwoPortfoliosTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        with SessionLocal.begin() as s:
            s.add(Portfolio(id=OTHER, name="Otra"))
        self.addCleanup(self.remove_other)
        self.enterContext(mock.patch("routers.alerts.notify_windows", lambda *text: False))

    @staticmethod
    def remove_other():
        clear_tables(*PRIVATE, portfolio_id=OTHER)
        with SessionLocal.begin() as s:
            s.query(Portfolio).filter_by(id=OTHER).delete()

    def use(self, portfolio_id):
        """La cartera que ve la API en las siguientes peticiones."""
        main.app.dependency_overrides[current_portfolio] = lambda: portfolio_id
        self.addCleanup(main.app.dependency_overrides.clear)

    def rows(self, portfolio_id):
        """Todo lo guardado de una cartera, leído sin pasar por la aplicación."""
        with SessionLocal() as s:
            found = {}
            for model in PRIVATE:
                table = model.__tablename__
                found[table] = s.execute(text(f"SELECT * FROM {table} WHERE portfolio_id = {portfolio_id} ORDER BY 1, 2")).all()
            found["portfolios"] = s.execute(text(f"SELECT * FROM portfolios WHERE id = {portfolio_id}")).all()
            return found


class RouteTests(TwoPortfoliosTestCase):
    """Recorre todas las rutas de la API: una nueva sin su caso aquí hace fallar el test."""

    SECRET = "Secreta"

    def fill(self, portfolio_id):
        """Una compra, una venta, una en la papelera, un saldo, una alerta, un aviso y un snapshot de cada tipo."""
        now = datetime.utcnow()
        name = self.SECRET if portfolio_id == OTHER else "Propia"
        prices = dict(steam_price=20, updated_at=now)
        ids = {
            "coin": self._buy("crypto", dict(coin_id=name.lower(), symbol=name.upper(), amount=5, buy_price=100, buy_fx_rate=0.9,
                                             coingecko_id=name.lower(), price_usd=200, price_eur=180, updated_at=now,
                                             price_changes_json='{"1d": 50}'), portfolio_id),
            "skin": self._buy("skin", dict(market_hash_name=name, amount=5, buy_price=10, **prices), portfolio_id),
            "trash": self._buy("skin", dict(market_hash_name=f"{name} en papelera", amount=1, buy_price=10), portfolio_id),
        }
        self.use(portfolio_id)
        sold = self.client.post(f"/api/inversiones/skin/{ids['skin']}/vender", json={
            "amount_sold": 1, "sell_price": 30, "version": self.version(portfolio_id, ids["skin"])})
        ids["trade"] = sold.json()["trade_id"]
        self.client.delete(f"/api/inversiones/skin/{ids['trash']}?version={self.version(portfolio_id, ids['trash'])}")
        ids["stable"] = self.client.post("/api/estables", json={"symbol": "USDT", "amount": 7, "location": name}).json()["id"]
        ids["flow"] = self.client.post("/api/aportaciones", json={
            "kind": "deposit", "amount": 100, "counterparty": "bank", "note": name}).json()["id"]
        ids["transfer"] = self.client.post("/api/traspasos", json=self.transfer(name.lower(), name)).json()["id"]
        ids["alert"] = self.client.post("/api/alertas", json={
            "asset_type": "skin", "asset_key": name, "target_eur": 999}).json()["id"]
        alerts.check_alerts()
        self.client.get("/api/resumen")
        self.wait_idle()
        return ids

    @staticmethod
    def transfer(key, place):
        return {"asset_type": "crypto", "asset_key": key, "sent": 2, "received": 2, "destination": place}

    def version(self, portfolio_id, item):
        with portfolio_session(portfolio_id) as s:
            return ledger.load_lot(s, item).version

    def setUp(self):
        super().setUp()
        self.client.fill_version = False
        self.theirs = self.fill(OTHER)
        with portfolio_session(OTHER) as s:
            self.flow_version = ledger.load_flow(s, self.theirs["flow"]).version
            self.stable_version = s.get(StablecoinBalance, self.theirs["stable"]).version
        self.client.put("/api/alertas/ajustes", json={"moves_enabled": True, "crypto_pct": 77, "skin_pct": 77, "windows_enabled": True})
        self.copy = self.client.get("/api/export/json").json()
        self.mine = self.fill(MINE)
        self.before = self.rows(OTHER)

    # Lo que se pide a cada ruta desde MINE, con los datos de OTHER, y qué debe responder
    def cases(self):
        t, version = self.theirs, {k: self.version(OTHER, self.theirs[k]) for k in ("coin", "skin", "trash")}
        edit, sale = {"amount": 1, "buy_price": 1}, {"amount_sold": 1, "sell_price": 1}
        flow = {"kind": "deposit", "amount": 1, "counterparty": "bank"}
        balance = {"symbol": "USDC", "amount": 1, "version": self.stable_version}
        return {
            "GET /api/health": [("/api/health", None, 200)],
            "GET /api/inversiones": [("/api/inversiones", None, 200), ("/api/inversiones?force=true", None, 200)],
            "GET /api/resumen": [("/api/resumen", None, 200)],
            "GET /api/snapshots": [("/api/snapshots", None, 200)],
            "GET /api/alertas": [("/api/alertas", None, 200)],
            "GET /api/noticias": [("/api/noticias", None, 200)],
            "GET /api/export/json": [("/api/export/json", None, 200)],
            "GET /api/export/csv": [("/api/export/csv", None, 200), ("/api/export/csv?scope=trades", None, 200)],
            "GET /api/historico": [(f"/api/historico?asset_type=skin&asset_key={self.SECRET}", None, 404),
                                   (f"/api/historico?asset_type=crypto&asset_key={self.SECRET.lower()}", None, 404)],
            "PUT /api/inversiones/{tipo}/{item_id}": [
                (f"/api/inversiones/{k}/{t[i]}", {**edit, "version": version[i]}, 404) for k, i in (("crypto", "coin"), ("skin", "skin"))],
            "DELETE /api/inversiones/{tipo}/{item_id}": [(f"/api/inversiones/crypto/{t['coin']}?version={version['coin']}", None, 404)],
            "POST /api/inversiones/{tipo}/{item_id}/vender": [
                (f"/api/inversiones/skin/{t['skin']}/vender", {**sale, "version": version["skin"]}, 404)],
            "PUT /api/inversiones/fechas-compra": [
                ("/api/inversiones/fechas-compra", {"fechas": [{"id": t["coin"], "version": version["coin"], "buy_date": "2024-01-02"}]}, 404)],
            "POST /api/realized-trades/{trade_id}/deshacer": [(f"/api/realized-trades/{t['trade']}/deshacer", None, 404)],
            "DELETE /api/realized-trades/{trade_id}": [(f"/api/realized-trades/{t['trade']}", None, 404)],
            "POST /api/papelera/{item_id}/restaurar": [(f"/api/papelera/{t['trash']}/restaurar", None, 404)],
            "DELETE /api/papelera/{item_id}": [(f"/api/papelera/{t['trash']}", None, 404)],
            "PUT /api/estables/{balance_id}": [(f"/api/estables/{t['stable']}", balance, 404)],
            "DELETE /api/estables/{balance_id}": [(f"/api/estables/{t['stable']}?version={self.stable_version}", None, 404)],
            "GET /api/aportaciones": [("/api/aportaciones", None, 200)],
            "POST /api/aportaciones": [("/api/aportaciones", flow, 201)],
            "PUT /api/aportaciones/{flow_id}": [(f"/api/aportaciones/{t['flow']}", {**flow, "version": self.flow_version}, 404)],
            "DELETE /api/aportaciones/{flow_id}": [(f"/api/aportaciones/{t['flow']}?version={self.flow_version}", None, 404)],
            "GET /api/traspasos": [("/api/traspasos", None, 200)],
            "POST /api/traspasos": [("/api/traspasos", self.transfer(self.SECRET.lower(), "Otro"), 404)],
            "POST /api/traspasos/{transfer_id}/deshacer": [(f"/api/traspasos/{t['transfer']}/deshacer", None, 404)],
            "DELETE /api/alertas/{alert_id}": [(f"/api/alertas/{t['alert']}", None, 404)],
            "POST /api/alertas": [("/api/alertas", {"asset_type": "skin", "asset_key": self.SECRET, "target_eur": 5}, 404)],
            "POST /api/inversiones": [("/api/inversiones", {"tipo": "skin", "market_hash_name": "Nueva", **edit}, 201)],
            "POST /api/estables": [("/api/estables", {"symbol": "USDC", "amount": 1}, 201)],
            "PUT /api/alertas/ajustes": [
                ("/api/alertas/ajustes", {"moves_enabled": False, "crypto_pct": 5, "skin_pct": 5, "windows_enabled": False}, 200)],
            "POST /api/alertas/leidos": [("/api/alertas/leidos", None, 200)],
            "POST /api/alertas/prueba": [("/api/alertas/prueba", None, 503)],
            # Restaurar en MINE una copia de OTHER: los movimientos llevan los mismos identificadores
            "POST /api/import/json": [("/api/import/json", self.copy, 200)],
        }

    def test_ninguna_ruta_ve_ni_cambia_la_otra_cartera(self):
        cases = self.cases()
        routes = {f"{method.upper()} {path}" for path, methods in main.app.openapi()["paths"].items() for method in methods}
        self.assertEqual(routes, set(cases), "Falta el caso de alguna ruta o sobra uno")
        for route, requests in cases.items():
            for url, body, status in requests:
                with self.subTest(route=route):
                    r = self.client.request(route.split()[0], url, json=body)
                    self.wait_idle()
                    self.assertEqual(r.status_code, status, r.text)
                    self.assertNotRegex(r.text, re.compile(self.SECRET, re.IGNORECASE) if status < 400 else r"(?!)")
                    self.assertEqual(self.rows(OTHER), self.before)

    def test_las_dos_carteras_tienen_lo_suyo(self):
        """Sin esto, el test anterior podría pasar con una cartera vacía."""
        for table, rows in self.before.items():
            self.assertTrue(rows, table)
        self.assertIn(self.SECRET, json.dumps(self.copy))
        self.use(OTHER)
        self.assertEqual(self.client.get("/api/alertas").json()["settings"]["crypto_pct"], 77)
        self.use(MINE)
        self.assertEqual(self.client.get("/api/alertas").json()["settings"]["crypto_pct"], 10)

    def test_lo_que_se_hace_en_segundo_plano_tampoco_las_mezcla(self):
        def names(portfolio_id, model):
            with portfolio_session(portfolio_id) as s:
                return {e.asset_name for e in s.query(model)}

        self.assertEqual(names(MINE, AlertEvent), {"PROPIA"})
        with write_session(OTHER) as s:
            s.query(PriceAlert).update({"target_eur": 15, "direction": "up"})  # la skin de OTHER está a 20
        alerts.check_alerts()
        self.assertEqual(names(OTHER, AlertEvent), {"SECRETA", "Secreta"})
        self.assertEqual((names(MINE, AlertEvent), names(MINE, PriceAlert)), ({"PROPIA"}, {"Propia"}))
        ps.record_daily_snapshot()
        with SessionLocal() as s:
            self.assertEqual(s.execute(text("SELECT portfolio_id, count(*) FROM portfolio_snapshots GROUP BY 1")).all(), [(MINE, 1), (OTHER, 1)])

    def test_un_aviso_no_borra_la_alerta_que_reutiliza_su_id(self):
        self.use(OTHER)
        with write_session(MINE) as s:
            s.query(PriceAlert).update({"target_eur": 15, "direction": "up"})  # ya alcanzada
            s.query(PriceAlert).update({"id": 999})
        original = alerts._reached_targets

        def meanwhile(session, assets):
            events = original(session, assets)
            # Elegida la alerta y antes de borrarla, otra petición intenta quitarla y crear una en la otra cartera
            if events and thread.ident is None:
                thread.start()
                thread.join(0.3)
            return events

        def replace_alert():
            with write_session(MINE) as s:
                s.query(PriceAlert).delete()
            with write_session(OTHER) as s:
                s.add(PriceAlert(id=999, asset_type="skin", asset_key="Nueva", asset_name="Nueva", direction="up", target_eur=1000))

        thread = threading.Thread(target=replace_alert)
        with mock.patch.object(alerts, "_reached_targets", meanwhile):
            alerts.check_alerts()
        thread.join()
        with portfolio_session(OTHER) as s:
            self.assertIn("Nueva", {a.asset_name for a in s.query(PriceAlert)})

    def test_la_papelera_de_cada_una_se_vacia_por_su_lado(self):
        for ids, portfolio_id, days in ((self.mine, MINE, 31), (self.theirs, OTHER, 1)):
            with write_session(portfolio_id) as s:
                lot = ledger.load_lot(s, ids["trash"])
                moment = datetime.utcnow() - timedelta(days=days)
                ledger.record(s, void(lot.trashed, **ledger.stamp()), void(lot.data, id=ledger.new_id(), recorded_at=moment))
        papelera.empty_old_trash()
        with portfolio_session(MINE) as mine, portfolio_session(OTHER) as other:
            self.assertEqual([len(papelera.trashed(ledger.load_lots(s))) for s in (mine, other)], [0, 1])

    def test_un_refresco_actualiza_lo_de_todas_sin_repetir(self):
        asked = []
        with mock.patch.object(proveedores.current.coingecko, "prices", lambda ids: asked.extend(ids) or {}):
            ps.refresh_crypto_prices(force=True)
        self.assertEqual(sorted(asked), ["propia", "secreta"])


class SessionTests(TwoPortfoliosTestCase):
    """El filtro lo pone la sesión: ninguna consulta puede olvidarlo."""

    def setUp(self):
        super().setUp()
        for portfolio_id, amount in ((MINE, 1), (OTHER, 2)):
            with write_session(portfolio_id) as s:
                s.add(StablecoinBalance(symbol="USDT", amount=amount))
        with portfolio_session(OTHER) as s:
            self.other_id = s.query(StablecoinBalance.id).scalar()

    def amounts(self):
        with SessionLocal() as s:
            return s.execute(text("SELECT portfolio_id, amount FROM stablecoin_balances ORDER BY 1")).all()

    def test_cualquier_forma_de_leer(self):
        S = StablecoinBalance
        with portfolio_session(MINE) as s:
            self.assertEqual([b.amount for b in s.query(S)], [1])
            self.assertEqual(s.query(S.amount).all(), [(1,)])
            self.assertEqual(s.query(S).count(), 1)
            self.assertEqual(s.scalar(select(func.count()).select_from(S)), 1)
            self.assertEqual(s.scalar(select(select(func.sum(S.id)).scalar_subquery())), s.query(S.id).scalar())
            self.assertFalse(s.scalar(select(exists().where(S.id == self.other_id))))
            other = aliased(S)
            self.assertEqual(s.query(S.id, other.id).join(other, other.id != S.id).all(), [])
            self.assertEqual(s.scalars(select(S.amount)).all(), [1])
            self.assertIsNone(s.get(S, self.other_id))
            self.assertIsNone(s.query(S).filter_by(id=self.other_id).first())

    def test_cambiar_o_borrar_en_bloque(self):
        with write_session(MINE) as s:
            s.query(StablecoinBalance).update({"amount": 5})
            s.execute(update(StablecoinBalance).values(location="X"))
        self.assertEqual(self.amounts(), [(MINE, "5"), (OTHER, "2")])
        with write_session(MINE) as s:
            s.query(StablecoinBalance).delete()
        self.assertEqual(self.amounts(), [(OTHER, "2")])

    def test_sin_cartera_no_se_puede_usar(self):
        for query in (lambda s: s.query(StablecoinBalance).all(), lambda s: s.query(StablecoinBalance.id).all(),
                      lambda s: s.query(StablecoinBalance).count(),
                      lambda s: s.query(StablecoinBalance).delete(), lambda s: s.get(StablecoinBalance, 1),
                      lambda s: (s.add(StablecoinBalance(symbol="USDT", amount=1)), s.flush())):
            with SessionLocal() as s, self.assertRaisesRegex(RuntimeError, "sesión de una cartera"):
                query(s)

    def test_no_se_guarda_en_otra(self):
        with portfolio_session(MINE) as s, self.assertRaisesRegex(RuntimeError, "no se puede guardar en otra"):
            s.add(StablecoinBalance(symbol="USDT", amount=1, portfolio_id=OTHER))
            s.flush()

    def test_el_libro_rechaza_cambios_y_repeticiones(self):
        item = self.skin()
        for change in (lambda s: s.query(MovementRow).update({"quantity": 9}), lambda s: s.query(MovementRow).delete(),
                       lambda s: ledger._add(s, [ledger.load_lot(s, item).data])):
            with self.assertRaises(IntegrityError), write_session(MINE) as s:
                change(s)
        self.assertEqual(self.lot(item).amount, 1)


if __name__ == "__main__":
    unittest.main()
