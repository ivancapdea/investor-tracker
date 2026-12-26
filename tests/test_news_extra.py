"""Noticias: respuestas raras de los medios, relojes que se corrigen y carteras poco corrientes."""
from tests import test_news as base  # Primero: fija la base temporal

import threading
import unicodedata
import unittest
from unittest import mock

from services import news_feeds
from services.news_feeds import Reply, parse_feed
from services.news_rules import RULES

# Se guarda antes de que ningún test la sustituya
REAL_HTTP_GET = news_feeds.http_get
CRIPTO, ECONOMIA = base.CRIPTO, base.ECONOMIA


class OddHandler(base.Handler):
    def raw(self, head, body=b""):
        self.wfile.write(b"HTTP/1.1 " + head + b"\r\nConnection: close\r\n\r\n" + body)

    def lowercase(self):
        self.raw(b'429 Too Many Requests\r\nretry-after: 60\r\netag: "v1"\r\nlast-modified: ayer\r\n'
                 b"location: /otro\r\nContent-Length: 0")

    def latin_etag(self):
        # La norma admite bytes por encima de 127 en un ETag
        body = base.rss(base.entry("Del servidor", date=base.at())).encode()
        self.raw(b'200 OK\r\nETag: "versi\xf3n-1"\r\nContent-Length: %d' % len(body), body)

    def cut_length(self):
        body = base.rss(base.entry("A medias", "https://example.com/corte", base.at())).encode()
        self.raw(b"200 OK\r\nContent-Length: %d" % (len(body) + 50), body)

    def cut_chunked(self):
        body = base.rss(base.entry("A medias", "https://example.com/corte", base.at())).encode()
        self.raw(b"200 OK\r\nTransfer-Encoding: chunked", b"%x\r\n%s\r\n" % (len(body), body))


class ServerTestCase(base.NewsTestCase):
    """El primer canal responde desde un servidor en 127.0.0.1; los demás, como siempre."""

    def setUp(self):
        super().setUp()
        server = base.LocalServer(("127.0.0.1", 0), OddHandler)
        server.requests, server.closing = [], threading.Event()
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        for cleanup in (server.server_close, server.shutdown):
            self.addCleanup(cleanup)
        self.url = f"http://127.0.0.1:{server.server_port}/"
        self.path = None

        def get(url, headers, timeout):
            if url == base.SOURCE[CRIPTO].url and self.path:
                return REAL_HTTP_GET(self.url + self.path, headers, timeout)
            return self.feeds.get(url, headers, timeout)

        patch = mock.patch.object(news_feeds, "http_get", get)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.wait_idle)


class OddResponseTests(ServerTestCase):
    def test_las_cabeceras_valen_en_minusculas(self):
        reply = REAL_HTTP_GET(self.url + "lowercase", {}, 5)
        self.assertEqual([reply.headers.get(name) for name in ("Retry-After", "ETag", "Last-Modified", "Location")],
                         ["60", '"v1"', "ayer", "/otro"])

    def test_una_descarga_cortada_no_cuenta(self):
        self.publish(CRIPTO, base.entry("Guardada", date=base.at()))
        self.load()
        for path in ("cut_length", "cut_chunked"):
            with self.subTest(path):
                self.path = path
                self.advance(minutes=15)
                data = self.load()
                self.assertEqual((base.titles(data), base.state(data, CRIPTO)["status"]), (["Guardada"], "down"))

    def test_un_etag_con_acentos_no_deja_el_canal_caido(self):
        self.path = "latin_etag"
        self.assertEqual(base.state(self.load(), CRIPTO)["status"], "ok")
        self.advance(minutes=15)
        self.assertEqual(base.state(self.load(), CRIPTO)["status"], "ok")


class EncodingTests(unittest.TestCase):
    def test_codificaciones_declaradas(self):
        feed = base.rss(base.entry("Inflación en España: “récord”", "https://example.com/año"))
        for declared, codec in (("windows-1252", "cp1252"), ("iso-8859-15", "cp1252"), ("utf-8", "utf-8-sig")):
            text = feed if declared != "iso-8859-15" else feed.replace("“", "«").replace("”", "»")
            with self.subTest(declared):
                item = parse_feed(f'<?xml version="1.0" encoding="{declared}"?>{text}'.encode(codec), False)[0]
                self.assertEqual(item.url, "https://example.com/año")
                self.assertTrue(item.title.startswith("Inflación en España: "), item.title)


class KeptNewsTests(base.NewsTestCase):
    def test_las_conservadas_no_cuentan_para_el_maximo_de_cien(self):
        for batch in ("a", "b"):
            self.publish(CRIPTO, *(base.entry(f"{batch}{n}", f"https://example.com/{batch}/{n}", base.at(minutes=n))
                                   for n in range(100)))
            data = self.load()
            self.advance(minutes=15)
        self.assertEqual((len(data["items"]), base.state(data, CRIPTO)["count"]), (200, 200))

    def test_una_fecha_anterior_sustituye_a_la_vista(self):
        for hours in (1, 5):
            self.publish(CRIPTO, base.entry(date=base.at(hours=hours)))
            data = self.load()
            self.advance(minutes=15)
        self.assertEqual(data["items"][0]["published_at"], "2026-12-26T07:00:00Z")

    def test_la_hora_de_actualizacion_es_la_del_ultimo_canal_que_responde(self):
        self.load()
        self.advance(minutes=15)
        self.reply(CRIPTO, ConnectionError("x"))
        data = self.load()
        self.assertEqual((data["updated_at"], base.state(data, CRIPTO)["last_success_at"]),
                         ("2026-12-26T12:15:00Z", "2026-12-26T12:00:00Z"))


class ScheduleTests(base.NewsTestCase):
    def test_retry_after_se_respeta_aunque_el_reloj_se_atrase(self):
        self.reply(CRIPTO, Reply(429, {"Retry-After": "3600"}, b""))
        self.load()
        self.advance(seconds=-2)  # Una corrección de la hora del equipo
        self.load(force=True)
        self.assertEqual(len(self.requests(CRIPTO)), 1)


class ReasonTests(base.NewsTestCase):
    def test_como_escrito_con_la_tilde_aparte_sigue_siendo_una_guia(self):
        title = "Cómo afecta la inflación a las hipotecas"
        for name, form in (("junta", "NFC"), ("aparte", "NFD")):
            with self.subTest(name):
                self.publish(ECONOMIA, base.entry(unicodedata.normalize(form, title), date=base.at()))
                featured = self.load(force=True)["featured"]
                self.assertEqual([(f["level"], f["score"]) for f in featured], [("secundaria", 20)])
                self.advance(minutes=2)

    def test_un_simbolo_no_se_repite(self):
        # Dos compras de la misma moneda: una ya con su identificador de CoinGecko y otra aún sin él
        self.crypto(coin_id="zbx", symbol="ZBX", coingecko_id="zumbix-finance")
        self.crypto(coin_id="zbx", symbol="ZBX")
        self.publish(CRIPTO, base.entry("Un exploit vacía los fondos de ZBX", date=base.at()))
        self.assertEqual(self.load()["featured"][0]["reasons"][1], "En tu cartera: ZBX")


class OddCoinTests(unittest.TestCase):
    def test_una_palabra_corriente_seguida_de_protocol_network_y_demas(self):
        finder = RULES.portfolio([], [], False).finder  # «near» es una moneda y una palabra inglesa
        for suffix in ("Protocol", "Network", "Token", "Coin", "Finance", "Chain", "DAO"):
            with self.subTest(suffix):
                self.assertEqual(finder.find(f"Exploit at near {suffix}"), {"near"})
        self.assertEqual(finder.find("Exploit at near tokyo"), set())

    def test_simbolos_y_claves_con_caracteres_especiales(self):
        portfolio = RULES.portfolio([("zum.bix", "Z++"), ("(qux)*", "[QX]"), ("", "")], ["Q|X"], False)
        for title, expected in (
            ("Robo de Z++ en un exchange", {"zum.bix"}),
            ("Robo de zum.bix en un exchange", {"zum.bix"}),
            ("Robo de zumXbix y de ZZ en un exchange", set()),
            ("Robo en un exchange: Q y X", set()),
            ("Robo de Q|X en un exchange", {"q|x"}),
        ):
            with self.subTest(title):
                self.assertEqual(portfolio.finder.find(title), expected)


if __name__ == "__main__":
    unittest.main()
