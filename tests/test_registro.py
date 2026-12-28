"""Registro de la aplicación y refrescos que no dependen de poder escribirlo."""
import io
import itertools
import logging
import re
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from tests.base import AppTestCase  # primero: elige la base de datos temporal

from sqlalchemy.exc import IntegrityError

import api_manager
import main
from database import PortfolioSnapshot, SessionLocal, SkinInvestment
from registro import LOG_NAME, log, start_logging, stop_logging
from services import portfolio_service as ps

KNIFE = "★ Karambit | Doppler (Factory New)"
CASE = "Revolution Case"


class RefreshIsolationTests(AppTestCase):
    def test_empieza_por_las_que_llevan_mas_tiempo_sin_precio(self):
        for name, day in (("Reciente", 20), ("Antigua", 1), ("Media", 10)):
            self.skin(market_hash_name=name, prices_updated_at=datetime(2020, 1, day))
        ps.refresh_skin_prices(force=True)
        asked = [url.split("market_hash_name=")[1].split("&")[0] for source, url in self.net.urls if source == "CSFloat"]
        self.assertEqual(asked, ["Antigua", "Media", "Reciente"])

    def setUp(self):
        super().setUp()
        # Como la salida de iniciar_app.vbs: una consola que no sabe escribir «★»
        self.enterContext(mock.patch.object(
            sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict", write_through=True)
        ))
        self.net.csfloat = 1000

    def refresh(self, order):
        """Actualiza las dos skins; el refresco las consulta en el orden indicado."""
        with SessionLocal.begin() as s:
            s.query(SkinInvestment).delete()
        ids = {name: self.skin(market_hash_name=name) for name in order}
        ps.api_client = api_manager.APIManager()
        ps.refresh_skin_prices(force=True)
        return {name: self.get(SkinInvestment, i).last_csfloat_price for name, i in ids.items()}

    def test_un_nombre_con_estrella_no_impide_actualizar_las_skins(self):
        for status, order in itertools.product((500, 429), ((KNIFE, CASE), (CASE, KNIFE))):
            with self.subTest(status=status, primera=order[0]):
                self.net.steam = status
                self.assertEqual(self.refresh(order), {KNIFE: 9.0, CASE: 9.0})

    def test_el_fallo_de_una_skin_no_afecta_a_las_demas(self):
        real = api_manager.APIManager.get_csfloat_price

        def price(client, name):
            if name == KNIFE:
                raise ValueError("respuesta inesperada")
            return real(client, name)

        with mock.patch.object(api_manager.APIManager, "get_csfloat_price", price):
            for order in ((KNIFE, CASE), (CASE, KNIFE)):
                with self.subTest(primera=order[0]):
                    self.assertEqual(self.refresh(order), {KNIFE: None, CASE: 9.0})


class LogFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "servidor.log"
        start_logging(self.path)
        self.addCleanup(stop_logging)

    def text(self):
        return self.path.read_text(encoding="utf-8")

    def test_escribe_en_utf8_con_fecha(self):
        log.warning("Sin respuesta para '%s'", KNIFE)
        self.assertRegex(self.text(), rf"(?m)^\d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d .*WARNING.*{re.escape(KNIFE)}")

    def test_no_crece_sin_limite(self):
        handler = next(h for h in logging.getLogger(LOG_NAME).handlers if hasattr(h, "maxBytes"))
        self.assertGreater(handler.maxBytes, 0)
        handler.maxBytes = 300
        for i in range(60):
            log.info("Línea %s", i)
        files = sorted(self.path.parent.iterdir())
        self.assertEqual(len(files), handler.backupCount + 1)
        self.assertIn("Línea 59", self.text())
        self.assertTrue(all(f.stat().st_size <= 300 for f in files))

    def test_guarda_tambien_los_errores_del_servidor(self):
        logging.getLogger("uvicorn.error").error("Exception in ASGI application")
        self.assertIn("Exception in ASGI application", self.text())

    def test_iniciarlo_dos_veces_no_repite_las_lineas(self):
        start_logging(self.path)
        log.warning("una vez")
        self.assertEqual(self.text().count("una vez"), 1)

    def test_indica_que_python_se_usa(self):
        self.assertIn(sys.version.split()[0], self.text())
        self.assertRegex(self.text(), "entorno virtual|Python del sistema")


class LogPrivacyTests(AppTestCase):
    """El registro sirve para diagnosticar y puede acabar en un informe de error: no lleva datos de la cartera."""

    def test_sin_importes_ni_cantidades(self):
        self.net.csfloat, self.net.steam = 123456, 500
        self.skin(market_hash_name=KNIFE, amount=7, last_csfloat_price=98765.43)
        self.crypto(amount=31.4159, buy_price=27182.8)
        with self.assertLogs(LOG_NAME, "DEBUG") as logs:
            ps.refresh_skin_prices(force=True)
            ps.refresh_crypto_prices(force=True)
        text = "\n".join(logs.output)
        for secret in ("98765", "1111", "1234", "31.4159", "27182"):
            self.assertNotIn(secret, text)

    def test_un_error_de_la_base_no_incluye_los_datos(self):
        with SessionLocal() as s, self.assertRaises(IntegrityError) as failure:
            s.add(PortfolioSnapshot(date=None, total_value_eur=98765.43, total_invested_eur=1, crypto_value_eur=1,
                                    skins_value_eur=1))
            s.flush()
        self.assertNotIn("98765", str(failure.exception))


class LogSecretsTests(unittest.TestCase):
    def test_un_error_de_conexion_no_escribe_la_clave(self):
        client = api_manager.APIManager()
        client.steamwebapi_key = "clave-secreta"

        def fail(url, **kwargs):
            raise ConnectionError(f"no se pudo abrir {url}")

        with mock.patch.object(client.session, "get", fail), self.assertLogs(LOG_NAME, "DEBUG") as logs:
            client.get_steamwebapi_data("Caja")
        self.assertIn("ConnectionError", "\n".join(logs.output))
        self.assertNotIn("clave-secreta", "\n".join(logs.output))


class StartupTests(unittest.TestCase):
    def test_los_arranques_usan_utf8(self):
        root = Path(main.__file__).parent
        for name in ("iniciar_app.vbs", "iniciar_app.bat"):
            with self.subTest(name):
                self.assertIn("PYTHONUTF8", (root / name).read_text(encoding="utf-8"))
