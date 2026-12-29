"""Fuentes externas y configuración: qué devuelve cada una, qué pasa si falla o se desactiva, y el cambio USD/EUR."""
import os
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from unittest import mock

from tests.base import AppTestCase, new_providers, private_session  # primero: elige la base de datos temporal

import configuracion
import proveedores
from configuracion import NEWS_SOURCES, PRICE_SOURCES, ConfigError, read_settings
from database import DEFAULT_PORTFOLIO, AppSetting, SessionLocal, StablecoinBalance, write_session
from proveedores.cliente import USER_AGENT, Http, Provider
from registro import LOG_NAME
from services import exchange, news_feeds, portfolio_service as ps, skin_prices

RATES = {"rates": {"EUR": 0.85}}


class ConfigurationTests(unittest.TestCase):
    def read(self, **values):
        with mock.patch.dict(os.environ, values):
            return read_settings()

    def test_las_fuentes_que_se_pueden_desactivar_son_las_que_hay(self):
        found = {p.id for p in vars(proveedores.current).values() if isinstance(p, Provider)}
        self.assertEqual(found, set(PRICE_SOURCES))
        self.assertEqual(tuple(s.id for s in news_feeds.SOURCES), NEWS_SOURCES)

    def test_una_fuente_que_no_existe_impide_arrancar(self):
        with self.assertRaisesRegex(ConfigError, "no existe waxper.*waxpeer"):
            self.read(DISABLED_SOURCES="steam, waxper")

    def test_varias_fuentes(self):
        self.assertEqual(self.read(DISABLED_SOURCES=" Steam ,waxpeer,").disabled_sources, {"steam", "waxpeer"})
        self.assertEqual(self.read(DISABLED_SOURCES="").disabled_sources, frozenset())

    def test_una_clave_mal_copiada_impide_arrancar_sin_mostrarla(self):
        for name in ("CSFLOAT_API_KEY", "STEAMWEBAPI_KEY"):
            for key in ("secreta con-espacios", "secreta-ñ"):
                with self.subTest(name, key=key), self.assertRaisesRegex(ConfigError, name) as failure:
                    self.read(**{name: key})
                self.assertNotIn("secreta", str(failure.exception))

    def test_las_claves_no_salen_al_escribir_la_configuracion(self):
        settings = self.read(CSFLOAT_API_KEY="uno", STEAMWEBAPI_KEY="dos", APP_ACCESS_TOKEN="tres")
        self.assertEqual((settings.csfloat_api_key, settings.steamwebapi_key, settings.access_token), ("uno", "dos", "tres"))
        for key in ("uno", "dos", "tres"):
            self.assertNotIn(repr(key), repr(settings))

    def test_una_base_en_una_carpeta_que_no_existe(self):
        with self.assertRaisesRegex(ConfigError, "INVESTOR_DB_PATH"):
            self.read(INVESTOR_DB_PATH=str(configuracion.DEFAULT_DB_PATH.parent / "no-existe" / "x.db"))

    def test_una_carpeta_no_es_una_base(self):
        with self.assertRaisesRegex(ConfigError, "INVESTOR_DB_PATH"):
            self.read(INVESTOR_DB_PATH=str(configuracion.DEFAULT_DB_PATH.parent))

    def test_carpeta_de_la_copia_externa(self):
        self.assertIsNone(self.read(BACKUP_COPY_DIR=" ").backup_copy_dir)
        folder = configuracion.DEFAULT_DB_PATH.parent / "usb-sin-conectar"
        self.assertEqual(self.read(BACKUP_COPY_DIR=str(folder)).backup_copy_dir, folder)

    def test_la_copia_externa_no_puede_ir_a_la_carpeta_de_siempre_ni_a_una_relativa(self):
        backups = read_settings().db_path.parent / "backups"
        for value in ("copias", str(backups), str(backups / "otra")):
            with self.subTest(value), self.assertRaisesRegex(ConfigError, "BACKUP_COPY_DIR"):
                self.read(BACKUP_COPY_DIR=value)


class HttpTests(unittest.TestCase):
    def test_no_se_hace_pasar_por_un_navegador(self):
        session = Http().session
        self.assertEqual(session.headers["User-Agent"], USER_AGENT)
        self.assertNotIn("Mozilla", USER_AGENT)
        self.assertIsNone(session.impersonate)

    def test_un_fallo_se_devuelve(self):
        http = Http()
        bad_json = mock.Mock(status_code=200, headers={}, json=mock.Mock(side_effect=ValueError))
        for answer, expected in (
            (mock.Mock(status_code=200, headers={}, json=lambda: {"a": 1}), (200, {"a": 1})),
            (bad_json, (200, None)),
            (mock.Mock(status_code=503, headers={}), (503, None)),
            (ConnectionError("https://x/?key=secreta"), (0, None)),
        ):
            with self.subTest(expected), mock.patch.object(http.session, "get", side_effect=[answer]):
                self.assertEqual(http.get("https://x", "Prueba")[:2], expected)


class PricesTests(AppTestCase):
    """Cada precio dice cuánto, en qué moneda, de qué fuente, cuándo y si es una referencia."""

    def assertPrice(self, price, *expected):
        self.assertEqual((price.amount, price.currency, price.source, price.estimated), expected)
        self.assertLess(datetime.utcnow() - price.at, timedelta(minutes=1))

    def test_cada_fuente_da_su_precio(self):
        current = new_providers(steamwebapi_key="de-prueba")
        self.net.csfloat, self.net.steam = 1250, 11.5
        self.net.coins = {"bitcoin": {"usd": 100, "eur": 85}}
        self.net.series |= {
            "Skinport": lambda *a: [{"market_hash_name": "Caja", "min_price": 9.5, "suggested_price": 12}],
            "Waxpeer": lambda *a: {"items": [{"name": "Caja", "min": 8250}]},
            "Steamwebapi": lambda *a: {"currency": "USD", "pricelatest": 13, "pricereal_buff_163": "7,5", "pricereal_steam": 1},
            "Frankfurter": lambda *a: RATES, "Open ER-API": lambda *a: RATES,
        }
        current.skinport.refresh()
        current.waxpeer.refresh()
        self.assertPrice(current.csfloat.price("Caja"), 12.5, "USD", "csfloat", False)
        self.assertPrice(current.steam.price("Caja"), 11.5, "EUR", "steam", False)
        self.assertPrice(current.skinport.price("Caja"), 9.5, "EUR", "skinport", False)
        self.assertPrice(current.skinport.steam_reference("Caja"), 12, "EUR", "skinport", True)
        self.assertPrice(current.waxpeer.price("Caja"), 8.25, "USD", "waxpeer", False)
        others = current.steamwebapi.prices("Caja")
        self.assertEqual(set(others), {"steam", "Buff163"})
        self.assertPrice(others["steam"], 13, "USD", "steamwebapi", False)
        self.assertPrice(others["Buff163"], 7.5, "USD", "steamwebapi", False)
        coin = current.coingecko.prices(["bitcoin"])["bitcoin"]
        self.assertPrice(coin.usd, 100, "USD", "coingecko", False)
        self.assertPrice(coin.eur, 85, "EUR", "coingecko", False)
        self.assertPrice(current.frankfurter.latest(), 0.85, "EUR", "frankfurter", False)
        self.assertPrice(current.open_er.latest(), 0.85, "EUR", "open_er", False)

    def test_si_coingecko_solo_da_una_moneda_la_otra_se_calcula(self):
        for given, expected in (({"usd": 100}, (100, 90)), ({"eur": 90}, (100, 90))):
            with self.subTest(given):
                self.net.coins = {"bitcoin": given}
                item = self.crypto()
                ps.refresh_crypto_prices(force=True)
                self.assertEqual((self.quote(item).price_usd, self.quote(item).price_eur), expected)

    def test_un_catalogo_que_falla_conserva_el_anterior(self):
        for provider, good in (("skinport", [{"market_hash_name": "Caja", "min_price": 9}]), ("waxpeer", {"items": [{"name": "Caja", "min": 9000}]})):
            with self.subTest(provider):
                source = getattr(proveedores.current, provider)
                self.net.series[source.name] = lambda *a: good
                source.refresh()
                source.at -= timedelta(minutes=11)
                self.net.series[source.name] = lambda *a: None
                source.refresh()
                self.assertEqual(source.price("Caja").amount, 9)
                self.assertFalse(source.price("Caja").is_fresh)

    def test_al_llegar_al_limite_se_deja_de_preguntar_hasta_el_siguiente_refresco(self):
        self.net.steam = 429
        names = ["A", "B", "C"]

        def asked():
            return [source for source, _ in self.net.urls].count("Steam Market")

        skin_prices.unified_prices(names, {}, 0.9)
        self.assertEqual(asked(), 1)
        self.net.steam = 5.0
        self.assertEqual([p["precio_steam"] for p in skin_prices.unified_prices(names, {}, 0.9).values()], [5, 5, 5])
        self.assertEqual(asked(), 4)

    def test_otro_refresco_a_la_vez_no_vuelve_a_preguntar_a_quien_puso_limite(self):
        """Mientras se actualizan todas, se registra una compra y se consulta solo la suya."""
        def steam(url, params):
            return None if "=A&" in url + "&" else {"success": True, "lowest_price": "5€"}

        self.net.series["Steam Market"] = steam
        asked = []

        def csfloat(url, params):
            if "=B&" in url and not asked:
                asked.append(True)
                skin_prices.unified_prices(["Nueva"], {}, 0.9)
            return {"data": []}

        self.net.series["CSFloat"] = csfloat
        real = self.net._answer
        with mock.patch.object(self.net, "_answer", lambda url, source, params: (429,) if source == "Steam Market" and url.endswith("=A") else real(url, source, params)):
            skin_prices.unified_prices(["A", "B", "C"], {}, 0.9)
        names = [url.rpartition("=")[2] for source, url in self.net.urls if source == "Steam Market"]
        self.assertEqual(names, ["Nueva"])

    def test_steamwebapi_repite_un_mercado_en_varios_campos(self):
        self.net.series["Steamwebapi"] = lambda *a: {
            "currency": "EUR", "pricereal": {"dmarket": 25, "buff163": 7}, "markets": {"dmarket": {"price": None}, "buff163": 8}}
        found = new_providers(steamwebapi_key="k").steamwebapi.prices("Caja")
        self.assertEqual({market: price.amount for market, price in found.items()}, {"DMarket": 25, "Buff163": 8})

    def test_steamwebapi_en_otra_moneda_no_se_toma_por_euros(self):
        self.net.series["Steamwebapi"] = lambda *a: {"currency": "GBP", "price": 100}
        self.assertEqual(new_providers(steamwebapi_key="k").steamwebapi.prices("Caja"), {})

    def test_la_clave_llega_entera(self):
        new_providers(steamwebapi_key="a#b&c").steamwebapi.prices("Caja")
        self.assertIn("key=a%23b%26c", self.net.urls[-1][1])

    def test_un_catalogo_mal_formado_no_impide_usar_los_demas_mercados(self):
        self.net.steam = 5.0
        self.net.series |= {"Waxpeer": lambda *a: {"items": [{"name": "Caja", "min": "N/A"}]}, "Skinport": lambda *a: ["x"]}
        self.assertEqual(skin_prices.unified_prices(["Caja"], {}, 0.9)["Caja"]["precio_steam"], 5)

    def test_csfloat_avisa_de_que_queda_una_consulta(self):
        csfloat = proveedores.current.csfloat
        reply = proveedores.cliente.Reply(200, {"data": [{"price": 100}]}, {"X-RateLimit-Remaining": "1"})
        with mock.patch.object(Http, "get", return_value=reply) as get:
            self.assertEqual(csfloat.price("A").amount, 1)
            self.assertIsNone(csfloat.price("B", since=datetime.utcnow() - timedelta(minutes=1)))
        self.assertEqual(get.call_count, 1)

    def test_una_fuente_desactivada_no_recibe_nada(self):
        new_providers(disabled_sources=frozenset(PRICE_SOURCES), steamwebapi_key="de-prueba")
        with SessionLocal.begin() as s:
            s.query(AppSetting).delete()
        self.crypto()
        self.skin()
        ps.refresh_crypto_prices(force=True)
        ps.refresh_skin_prices(force=True)
        exchange.refresh_rate()
        current = proveedores.current
        self.assertEqual(current.binance.daily("BTC", date(2024, 1, 1)).prices, {})
        self.assertEqual(current.kucoin.daily("BTC", date(2024, 1, 1)).prices, {})
        self.assertEqual(current.coingecko.daily("bitcoin").prices, {})
        self.assertEqual(current.csfloat.daily("Caja").prices, {})
        self.assertIsNone(current.coingecko.find_id("BTC"))
        self.assertEqual(self.net.urls, [])

    def test_desactivar_una_no_afecta_a_las_demas(self):
        new_providers(disabled_sources=frozenset({"csfloat"}))
        self.net.csfloat, self.net.steam = 1000, 7.0
        item = self.skin()
        ps.refresh_skin_prices(force=True)
        self.assertEqual((self.quote(item).csfloat_price, self.quote(item).steam_price), (None, 7))
        self.assertNotIn("CSFloat", {source for source, _ in self.net.urls})


class ExchangeRateTests(AppTestCase):
    def forget(self):
        with SessionLocal.begin() as s:
            s.query(AppSetting).delete()

    def age(self, **age):
        with SessionLocal.begin() as s:
            s.get(AppSetting, "usd_eur_rate").updated_at = datetime.utcnow() - timedelta(**age)

    def rate(self):
        with SessionLocal() as s:
            return exchange.load_rate(s)

    def test_leerlo_no_consulta_ni_confirma_lo_que_otro_tenga_a_medias(self):
        self.age(days=3)
        with private_session() as s:
            s.add(StablecoinBalance(symbol="USDT", amount=D(5)))
            s.flush()
            self.assertEqual(exchange.usd_to_eur(s), D("0.9"))
            s.rollback()
        with private_session() as s:
            self.assertEqual(s.query(StablecoinBalance).count(), 0)
        self.assertEqual(self.net.urls, [])

    def test_ninguna_consulta_de_la_pagina_espera_a_la_red(self):
        """Lo renueva el refresco en segundo plano, también en una cartera que solo tiene monedas estables."""
        self.age(hours=13)
        self.net.series["Frankfurter"] = lambda *a: RATES
        with write_session(DEFAULT_PORTFOLIO) as s:
            s.add(StablecoinBalance(symbol="USDT", amount=D(5)))
        with mock.patch.object(ps, "start_refresh") as start:
            for url in ("/api/inversiones?passive=true", "/api/inversiones", "/api/resumen", "/api/alertas", "/api/export/csv"):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.net.urls, [])
        start.assert_called_with("crypto", force=False)
        self.portfolio()
        self.assertEqual(self.portfolio()["usd_eur_rate"], 0.85)

    def test_reciente_no_se_vuelve_a_consultar(self):
        self.age(hours=11)
        exchange.refresh_rate(force=True)
        self.assertEqual(self.net.urls, [])

    def test_si_falla_la_primera_fuente_se_usa_la_otra(self):
        self.age(days=1)
        self.net.series["Open ER-API"] = lambda *a: RATES
        exchange.refresh_rate()
        self.assertEqual((self.rate().value, self.rate().is_recent), (D("0.85"), True))

    def test_una_respuesta_mal_formada_cuenta_como_un_fallo(self):
        self.age(days=1)
        for bad in ({"rates": {"EUR": "N/A"}}, {"rates": {"EUR": {}}}, {"rates": []}, []):
            with self.subTest(bad):
                self.net.series |= {"Frankfurter": lambda *a: bad, "Open ER-API": lambda *a: RATES}
                self.assertIsNone(proveedores.current.frankfurter.latest())
        exchange.refresh_rate()
        self.assertEqual(self.rate().value, D("0.85"))
        self.net.series["Frankfurter"] = lambda *a: {"rates": {"2026-01-02": {"EUR": "N/A"}, "2026-01-05": {"EUR": 0.8}}}
        self.assertEqual(proveedores.current.frankfurter.daily("2026-01-02..2026-01-05"), {"2026-01-05": 0.8})

    def test_tras_un_fallo_espera_salvo_que_lo_pida_el_usuario(self):
        self.age(days=2)
        exchange.refresh_rate()
        asked = len(self.net.urls)
        self.assertGreater(asked, 0)
        exchange.refresh_rate()
        self.assertEqual(len(self.net.urls), asked)
        exchange.refresh_rate(force=True)
        self.assertGreater(len(self.net.urls), asked)
        self.assertEqual((self.rate().value, self.rate().is_emergency), (D("0.9"), False))

    def test_el_valor_de_emergencia_se_avisa(self):
        self.assertIs(self.portfolio()["usd_eur_rate_estimated"], False)
        self.forget()
        with self.assertLogs(LOG_NAME, "WARNING") as logs:
            exchange.refresh_rate()
        self.assertIn("0.92", "\n".join(logs.output))
        data = self.portfolio()
        self.assertEqual((data["usd_eur_rate"], data["usd_eur_rate_estimated"]), (0.92, True))
        bought = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100).json()
        self.assertIn("0,92", bought["warning"])
        sold = self.client.post(f"/api/inversiones/crypto/{bought['id']}/vender", json={"amount_sold": 1, "sell_price": 100})
        self.assertIn("0,92", sold.json()["warning"])

    def test_un_valor_guardado_que_no_sirve_cuenta_como_ninguno(self):
        for value in ("", "x", "0", "-1", "NaN"):
            with self.subTest(value), SessionLocal() as s:
                s.query(AppSetting).update({"value": value})
                self.assertTrue(exchange.load_rate(s).is_emergency)

    def test_dentro_de_otra_sesion_abierta_se_puede_guardar(self):
        """Registrar una compra lo consulta con su sesión de lectura abierta."""
        self.age(days=2)
        self.net.series["Frankfurter"] = lambda *a: RATES
        bought = self.post(tipo="crypto", coin_id="btc", symbol="BTC", amount=1, buy_price=100, buy_date=date.today().isoformat()).json()
        self.assertIsNone(bought["warning"])
        self.assertEqual((self.lot(bought["id"]).buy_fx_rate, self.lot(bought["id"]).buy_fx_estimated), (D("0.85"), False))


if __name__ == "__main__":
    unittest.main()
