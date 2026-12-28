"""Noticias: canales RSS, actualización, caché y respuesta de la API, sin salir del equipo."""
from tests.base import AppTestCase  # Primero: fija la base temporal

import gzip
import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from curl_cffi import requests
from fastapi.testclient import TestClient

import main
from database import StablecoinBalance
from registro import LOG_NAME
from services import news, news_feeds
from services.news_feeds import (
    SOURCES, Reply, clean_text, clean_url, download, parse_date, parse_feed, parse_summaries)
from services.news_terms import COINS

CHRISTMAS = datetime(2026, 12, 25, 7, tzinfo=timezone.utc)
MAX_BYTES = 1024 * 1024
FEED_URL = "https://example.com/feed"
FEED = SOURCES[0]._replace(url=FEED_URL)


def entry(title="Titular", link="https://example.com/1", date="Fri, 25 Dec 2026 07:00:00 GMT", extra=""):
    """Una noticia; con None, sin ese dato."""
    fields = {"title": title, "link": link, "pubDate": date}
    body = "".join(f"<{tag}>{escape(value)}</{tag}>" for tag, value in fields.items() if value is not None)
    return f"<item>{body}{extra}</item>"


def rss(*entries):
    return ('<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">'
            f"<channel><title>Canal</title><link>https://example.com</link>{''.join(entries)}</channel></rss>")


def rdf(*entries):
    """RSS 1.0: las noticias van fuera de channel, con espacio de nombres y la fecha en dc:date."""
    items = "".join(entries).replace("pubDate>", "dc:date>")
    return ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"'
            ' xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<channel><title>Canal</title><link>https://example.com</link></channel>{items}</rdf:RDF>")


def read(feed, with_body=False):
    return parse_feed(feed.encode(), with_body)


def comment(body="Titular\n\n- New sticker capsule", commit="1", date="2026-12-25T07:00:00Z",
            author="github-actions[bot]"):
    """Un comentario de GitHub como los del robot de GameTracking-CS2."""
    return {"html_url": f"https://github.com/juego/commit/{commit}#commitcomment-9", "created_at": date, "body": body,
            "user": {"login": author}}


def comments(*entries):
    return json.dumps(entries).encode()


class FakeFeeds:
    """Sustituye a http_get: una respuesta, excepción o función por dirección."""

    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def get(self, url, headers, timeout):
        self.calls.append((url, headers, timeout))
        reply = self.replies[url]
        if isinstance(reply, Exception):
            raise reply
        return reply() if callable(reply) else reply


class SourceTests(unittest.TestCase):
    def test_canales_y_ventana(self):
        self.assertEqual(
            [(s.id, s.category, s.lang, s.official) for s in SOURCES],
            [("criptonoticias", "cripto", "es", False), ("bit2me", "cripto", "es", False),
             ("investing_cripto", "cripto", "es", False), ("europapress", "economia", "es", False),
             ("dw_economia", "economia", "es", False), ("investing_economia", "economia", "es", False),
             ("bce", "economia", "en", True), ("fed", "economia", "en", True),
             ("cincodias", "bolsa", "es", False), ("steam_cs2", "cs2", "es", True),
             ("gametracking_cs2", "cs2", "en", False)])
        slow = {"bce", "fed", "steam_cs2", "gametracking_cs2"}
        for source in SOURCES:
            self.assertEqual(clean_url(source.url), source.url)
            self.assertEqual(source.window, timedelta(days=14) if source.id in slow else timedelta(hours=72))
        self.assertEqual([s.id for s in SOURCES if s.is_github], ["gametracking_cs2"])


class ParseTests(unittest.TestCase):
    def test_rss_y_rdf(self):
        entries = (entry("Primera", "https://example.com/1"), entry("Segunda", "https://example.com/2"))
        for build in (rss, rdf):
            with self.subTest(build.__name__):
                items = read(build(*entries))
                self.assertEqual([(i.title, i.url, i.published_at) for i in items], [
                    ("Primera", "https://example.com/1", CHRISTMAS), ("Segunda", "https://example.com/2", CHRISTMAS)])

    def test_identificador(self):
        # SHA-256 de https://example.com/1
        item = read(rss(entry(link="https://example.com/1#comentarios")))[0]
        self.assertEqual((item.id, item.url), ("f2f9784142e4", "https://example.com/1"))

    def test_no_confunde_campos_de_otros_espacios_de_nombres(self):
        feed = rss("<item><media:title>Foto</media:title><atom:link href='x'>https://example.com/foto</atom:link>"
                   "<title>Titular</title><link>https://example.com/1</link><pubDate>2026-12-25</pubDate></item>")
        item = read(feed)[0]
        self.assertEqual((item.title, item.url), ("Titular", "https://example.com/1"))

    def test_fechas(self):
        for raw in ("Fri, 25 Dec 2026 08:00:00 +0100", "2026-12-25T07:00:00Z", "2026-12-25 07:00:00",
                    "Fri, 25 Dec 2026 07:00:00 -0000", " 2026-12-25T08:00:00.75+01:00\n"):
            with self.subTest(raw):
                self.assertEqual(parse_date(raw), CHRISTMAS)
        for raw in ("", "ayer", "2026-13-45", "Fri, 99 Dec 2026 08:00:00 GMT", "0001-01-01T00:00:00+10:00"):
            with self.subTest(raw):
                self.assertIsNone(parse_date(raw))

    def test_omite_solo_las_defectuosas(self):
        good = entry("Correcta")
        for build in (rss, rdf):
            for name, bad in {
                "sin titular": entry(title=None), "titular vacío": entry(title="<b> </b>"),
                "sin enlace": entry(link=None), "enlace no válido": entry(link="http://example.com/1"),
                "sin fecha": entry(date=None), "fecha ilegible": entry(date="ayer"),
            }.items():
                with self.subTest(name, formato=build.__name__):
                    self.assertEqual([i.title for i in read(build(bad, good))], ["Correcta"])

    def test_las_cien_mas_recientes_en_orden(self):
        days = [CHRISTMAS - timedelta(days=n) for n in range(101)]
        oldest_first = [entry(link=f"https://example.com/{n}", date=d.isoformat()) for n, d in enumerate(days)][::-1]
        self.assertEqual([i.published_at for i in read(rss(*oldest_first))], days[:100])

    def test_titular_largo(self):
        titles = [i.title for i in read(rss(entry("a" * 300), entry("a" * 301)))]
        self.assertEqual(titles, ["a" * 300, "a" * 299 + "…"])

    def test_etiquetas_y_cuerpo(self):
        extra = ("<category>Opinión</category><category>Bolsa &amp;amp; más</category>"
                 "<description>&lt;p&gt;Uno&lt;/p&gt;</description>")
        feed = rss(entry(extra=extra), entry())
        self.assertEqual([(i.tags, i.body) for i in read(feed)], [(["Opinión", "Bolsa & más"], ""), ([], "")])
        self.assertEqual([i.body for i in read(feed, with_body=True)], ["<p>Uno</p>", ""])

    def test_texto_plano(self):
        for raw, expected in {
            "<img src=x onerror=alert(1)>Titular": "Titular",
            "El <b>oro</b><br/>sube<!-- nota -->": "El oro sube",
            "Uno &amp; dos &#8220;tres&#8221;": "Uno & dos “tres”",
            "&amp;lt;b&amp;gt;": "&lt;b&gt;",  # las entidades se decodifican una sola vez
            "Precio < 5 y > 3": "Precio < 5 y > 3",
            "a\u202eb\u200bc\x07d&#x202E;e": "abcde",
            " uno\n\tdos\u00a0 tres ": "uno dos tres",
        }.items():
            with self.subTest(raw):
                self.assertEqual(clean_text(raw), expected)
        self.assertEqual(read(rss(entry("<img src=x onerror=alert(1)>Titular")))[0].title, "Titular")

    def test_texto_malicioso_no_bloquea(self):
        start = time.perf_counter()
        clean_text("<a" * 100_000)
        self.assertLess(time.perf_counter() - start, 1)
        self.assertLessEqual(len(clean_text("ﷺ" * 300_000)), 4000)

    def test_enlaces(self):
        long_url = "https://example.com/".ljust(2048, "a")
        for raw, expected in {
            "https://example.com/contaminación": "https://example.com/contaminación",
            " https://example.com/1?a=b#c \n": "https://example.com/1?a=b",
            "https://example.com/@autor/1": "https://example.com/@autor/1",
            long_url: long_url,
        }.items():
            with self.subTest(raw[:40]):
                self.assertEqual(clean_url(raw), expected)
        for raw in ("", "http://example.com", "javascript:alert(1)", "data:text/html,x", "//example.com", "/1",
                    "https://", "https:///1", "https://a@example.com", "https://a:b@example.com", "https://[mal",
                    "https://example.com/a b", "https://example.com/a\tb", "https://example.com/\u202ea",
                    "https://example.com/\x00", long_url + "a"):
            with self.subTest(raw[:40]):
                self.assertIsNone(clean_url(raw))

    def test_rechaza_doctype_en_cualquier_codificacion(self):
        entities = "".join(f'<!ENTITY a{n} "{f"&a{n - 1};" * 10 if n else "x" * 50}">' for n in range(12))
        feed = rss(entry()).replace("Titular", "&a11;")
        for encoding in ("utf-8", "utf-16"):
            header = f'<?xml version="1.0" encoding="{encoding}"?>'
            for doctype in (f"<!DOCTYPE rss [{entities}]>", "<!DOCTYPE rss>"):
                with self.subTest(encoding, doctype=doctype[:20]):
                    start = time.perf_counter()
                    with self.assertRaisesRegex(ValueError, "DOCTYPE"):
                        parse_feed((header + doctype + feed).encode(encoding), False)
                    self.assertLess(time.perf_counter() - start, 1)
            self.assertEqual(len(parse_feed((header + rss(entry())).encode(encoding), False)), 1)

    def test_doctype_dentro_de_un_texto_no_es_una_declaracion(self):
        extra = "<description><![CDATA[<!DOCTYPE html>]]></description>"
        self.assertEqual(read(rss(entry(extra=extra)), with_body=True)[0].body, "<!DOCTYPE html>")

    def test_xml_no_valido(self):
        for feed in ("", "<rss><channel>", '<rss><!ENTITY a "b"></rss>', "<rss>&nbsp;</rss>"):
            with self.subTest(feed), self.assertRaises(ET.ParseError):
                read(feed)


class SummaryTests(unittest.TestCase):
    """Resúmenes de GameTracking-CS2: comentarios de GitHub en JSON."""

    def test_titular_enlace_y_cuerpo(self):
        item = parse_summaries(comments(comment("New `weapon_x` rifle, **two** cases\r\n\r\n### Items\r\n- Uno\r\n"
                                                "  - `Dos` &lt;3<br>")))[0]
        self.assertEqual((item.title, item.url, item.published_at), (
            "New weapon_x rifle, two cases", "https://github.com/juego/commit/1#commitcomment-9", CHRISTMAS))
        self.assertEqual(item.body, "Items\nUno · Dos <3")
        self.assertEqual(parse_summaries(comments(comment("\n\n## Titular\nTexto")))[0].title, "Titular")
        self.assertEqual(len(parse_summaries(comments(comment("a" * 301)))[0].title), 300)

    def test_los_detalles_van_con_su_frase(self):
        body = "Titular\n  - Uno\n\n- Precios:\n  - Dos: 1 → 2\n\t* Tres.\n    - Cuatro\n- Cinco."
        item = parse_summaries(comments(comment(body)))[0]
        self.assertEqual(item.title, "Titular")
        self.assertEqual(item.body, "Uno\nPrecios · Dos: 1 → 2 · Tres · Cuatro\nCinco.")

    def test_un_caracter_no_valido_no_impide_guardar(self):
        item = parse_summaries(comments(comment("Uno \ud800dos\n\n- Tres\udfff")))[0]
        self.assertEqual((item.title, item.body), ("Uno dos", "Tres"))
        item.model_dump_json()

    def test_el_enlace_solo_conserva_la_parte_del_comentario(self):
        links = [{**comment(), "html_url": "https://github.com/1" + end} for end in (
            "", "#otra", "#commitcomment-9x", "#commitcomment-" + "9" * 21)]
        self.assertEqual({i.url for i in parse_summaries(comments(*links))}, {"https://github.com/1"})
        # Otro resumen de la misma versión sustituye al anterior
        first, second = parse_summaries(comments(comment(), {**comment(), "html_url": comment()["html_url"] + "1"}))
        self.assertEqual(first.id, second.id)

    def test_solo_los_del_robot(self):
        """En GitHub puede comentar cualquiera."""
        fakes = [comment("Falso", author=name) for name in ("alguien", "github-actions", "GitHub-Actions[bot]", None)]
        fakes += [{**comment("Falso"), "user": user} for user in (None, "github-actions[bot]", {})]
        self.assertEqual([i.title for i in parse_summaries(comments(*fakes, comment("Bueno")))], ["Bueno"])

    def test_omite_solo_los_defectuosos(self):
        bad = [comment(body) for body in (None, "", " \n ", "###", 5)]
        bad += [comment(date=date) for date in (None, "ayer", 5)]
        bad += [{**comment(), "html_url": url} for url in (None, 5, "http://github.com/1", "javascript:alert(1)")]
        bad += [{}, None, "x", []]
        self.assertEqual([i.title for i in parse_summaries(comments(*bad, comment("Bueno")))], ["Bueno"])

    def test_los_veinte_mas_recientes_en_orden(self):
        days = [CHRISTMAS - timedelta(days=n) for n in range(21)]
        oldest_first = [comment(commit=n, date=day.isoformat()) for n, day in enumerate(days)][::-1]
        self.assertEqual([i.published_at for i in parse_summaries(comments(*oldest_first))], days[:20])

    def test_json_no_valido(self):
        for data in (b"", b"<html>", b"{", b'{"message": "Not Found"}', b"null", b"\xff\xfe\x00", b"[" * 100_000):
            with self.subTest(data[:20]), self.assertRaises(ValueError):
                parse_summaries(data)


class DownloadTests(AppTestCase):
    def use(self, replies):
        feeds = FakeFeeds(replies)
        patch = mock.patch.object(news_feeds, "http_get", feeds.get)
        patch.start()
        self.addCleanup(patch.stop)
        return feeds

    def redirects(self, count, status=302):
        """FEED_URL redirige `count` veces antes de responder."""
        urls = [FEED_URL, *(f"https://example.com/{n}" for n in range(count))]
        hops = {url: Reply(status, {"Location": following}, b"") for url, following in zip(urls, urls[1:])}
        return self.use({**hops, urls[-1]: Reply(200, {}, b"fin")})

    def test_los_tests_no_salen_a_la_red(self):
        with self.assertRaises(ConnectionError):
            download(SOURCES[0], None, None)

    def test_hasta_tres_redirecciones(self):
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status):
                feeds = self.redirects(3, status)
                self.assertEqual(download(FEED, '"v1"', None).body, b"fin")
                self.assertEqual([headers["If-None-Match"] for _, headers, _ in feeds.calls], ['"v1"'] * 4)
        feeds = self.redirects(4)
        with self.assertRaises(ValueError):
            download(FEED, None, None)
        self.assertEqual(len(feeds.calls), 4)

    def test_redirecciones_solo_a_https(self):
        self.use({FEED_URL: Reply(301, {"Location": "/otro"}, b""),
                  "https://example.com/otro": Reply(200, {}, b"fin")})
        self.assertEqual(download(FEED, None, None).body, b"fin")
        for target in ("http://example.com/otro", "//a@example.com/otro", "file:///otro"):
            with self.subTest(target):
                feeds = self.use({FEED_URL: Reply(301, {"Location": target}, b"")})
                with self.assertRaises(ValueError):
                    download(FEED, None, None)
                self.assertEqual(len(feeds.calls), 1)

    def test_las_demas_respuestas_se_entregan_tal_cual(self):
        for status in (200, 304, 403, 429, 503):
            with self.subTest(status):
                reply = Reply(status, {"Retry-After": "3600"}, b"")
                feeds = self.use({FEED_URL: reply})
                self.assertEqual(download(FEED, None, None), reply)
                self.assertEqual(len(feeds.calls), 1)

    def test_github_se_lee_por_la_ultima_pagina(self):
        """Los comentarios van del más antiguo al más reciente."""
        source, last = FEED._replace(is_github=True), "https://api.example.com/comments?per_page=100&page=2"
        first = Reply(200, {"Link": f'<https://example.com/n>; rel="next", <{last}>; rel="last"'}, b"vieja")
        end = Reply(200, {"Link": '<https://example.com/p>; rel="prev", <https://example.com/1>; rel="first"'}, b"nueva")
        feeds = self.use({FEED_URL: first, last: end})
        # Sin ETag: la primera página no cambia al aparecer la segunda y respondería siempre 304
        self.assertEqual(download(source, '"v1"', "ayer"), end)
        for _, headers, _ in feeds.calls:
            self.assertEqual(headers.keys(), {"User-Agent"})
        self.assertEqual(download(FEED, None, None), first)  # Los demás canales no tienen páginas
        self.use({FEED_URL: end})
        self.assertEqual(download(source, None, None), end)

    def test_una_ultima_pagina_no_admitida(self):
        self.use({FEED_URL: Reply(200, {"Link": '<http://example.com/2>; rel="last"'}, b"")})
        with self.assertRaises(ValueError):
            download(FEED._replace(is_github=True), None, None)

    def test_un_solo_plazo_para_todos_los_saltos(self):
        for clock, timeouts in (([100, 100, 104, 109], [10, 6, 1]), ([100, 100, 109.95], [10])):
            with self.subTest(clock), mock.patch.object(news_feeds, "monotonic", side_effect=clock):
                feeds = self.redirects(2)
                if len(timeouts) == 3:
                    download(FEED, None, None)
                else:
                    with self.assertRaises(TimeoutError):
                        download(FEED, None, None)
                self.assertEqual([timeout for *_, timeout in feeds.calls], timeouts)


class LocalServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """El cliente corta a propósito: no es un error del test."""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(dict(self.headers))
        getattr(self, self.path[1:].partition("?")[0])()

    def log_message(self, *args):
        pass

    def reply(self, body, **headers):
        self.send_response(200)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def moved(self):
        self.send_response(302)
        self.send_header("Location", "/feed")
        self.end_headers()

    def feed(self):
        self.reply(b"canal", Set_Cookie="a=b; Path=/", ETag='"v1"', Last_Modified="Fri, 25 Dec 2026 07:00:00 GMT")

    def limit(self):
        self.reply(b"a" * MAX_BYTES)

    def too_big(self):
        self.reply(b"a" * (MAX_BYTES + 1))

    def zipped(self):
        self.reply(gzip.compress(b"canal"), Content_Encoding="gzip")

    def bomb(self):
        self.reply(gzip.compress(b"a" * (MAX_BYTES + 1)), Content_Encoding="gzip")

    def slow_body(self):
        self.send_response(200)
        self.end_headers()
        self.drip(b"a")

    def slow_headers(self):
        self.wfile.write(b"HTTP/1.0 200 OK\r\n")
        self.drip(b"X-A: 1\r\n")

    def drip(self, chunk):
        # Cada envío llega antes de 1 s: solo un plazo total puede cortarlo
        for _ in range(50):
            self.wfile.write(chunk)
            self.server.closing.wait(0.1)


class HttpTests(unittest.TestCase):
    """http_get de verdad, contra un servidor en 127.0.0.1."""

    def setUp(self):
        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.server.requests, self.server.closing = [], threading.Event()
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        for cleanup in (self.server.server_close, self.server.shutdown, self.server.closing.set):
            self.addCleanup(cleanup)

    def download(self, path, etag=None, last_modified=None):
        source = FEED._replace(url=f"http://127.0.0.1:{self.server.server_port}/{path}")
        return download(source, etag, last_modified)

    def test_cliente_propio_sin_cookies(self):
        first = self.download("feed")
        self.assertEqual((first.status, first.body), (200, b"canal"))
        self.download("feed", first.headers.get("ETag"), first.headers.get("Last-Modified"))
        before, after = self.server.requests
        for headers in (before, after):
            self.assertEqual(headers["User-Agent"], "InvestmentTracker/1.0 (lector RSS local)")
            self.assertNotIn("Cookie", headers)
            # Las que añade curl_cffi cuando imita a Chrome
            self.assertFalse([name for name in headers if name.lower().startswith("sec-")])
        self.assertNotIn("If-None-Match", before)
        self.assertNotIn("If-Modified-Since", before)
        self.assertEqual(after["If-None-Match"], '"v1"')
        self.assertEqual(after["If-Modified-Since"], "Fri, 25 Dec 2026 07:00:00 GMT")

    def test_no_sigue_las_redirecciones_por_su_cuenta(self):
        reply = news_feeds.http_get(f"http://127.0.0.1:{self.server.server_port}/moved", {}, 5)
        self.assertEqual((reply.status, reply.headers.get("Location")), (302, "/feed"))
        self.assertEqual(len(self.server.requests), 1)

    def test_un_mega_como_maximo_ya_descomprimido(self):
        self.assertEqual(len(self.download("limit").body), MAX_BYTES)
        self.assertEqual(self.download("zipped").body, b"canal")
        for path in ("too_big", "bomb"):
            with self.subTest(path), self.assertRaises(ValueError):
                self.download(path)

    def test_el_goteo_no_alarga_el_plazo(self):
        for path in ("slow_body", "slow_headers"):
            with self.subTest(path), mock.patch.object(news_feeds, "DOWNLOAD_SECONDS", 1):
                start = time.perf_counter()
                with self.assertRaises(OSError):
                    self.download(path)
                self.assertLess(time.perf_counter() - start, 3)


NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
SOURCE = {source.id: source for source in SOURCES}
CRIPTO, ECONOMIA, BCE, STEAM = "criptonoticias", "europapress", "bce", "steam_cs2"
GAME_FILES = "gametracking_cs2"


class NewsTestCase(AppTestCase):
    """Los canales responden vacíos hasta que el test publica algo, y el reloj solo avanza a mano."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.cache = Path(folder.name) / "cache" / "noticias.json"
        self.now = NOW
        self.feeds = FakeFeeds({s.url: Reply(200, {}, comments() if s.is_github else rss().encode()) for s in SOURCES})
        news._feeds.clear()
        self.addCleanup(news._feeds.clear)
        for p in (
            mock.patch.object(news, "CACHE_PATH", self.cache),
            mock.patch.object(news, "_now", lambda: self.now),
            mock.patch.object(news_feeds, "http_get", self.feeds.get),
        ):
            p.start()
            self.addCleanup(p.stop)
        # Lo último que se registra es lo primero que se ejecuta: ningún hilo sobrevive a estos cambios
        self.addCleanup(self.wait_idle)

    def reply(self, source, reply):
        self.feeds.replies[SOURCE[source].url] = reply

    def publish(self, source, *entries, **headers):
        self.reply(source, Reply(200, headers, rss(*entries).encode()))

    def summarize(self, *entries):
        self.reply(GAME_FILES, Reply(200, {}, comments(*entries)))

    def advance(self, **time_passed):
        self.now += timedelta(**time_passed)

    def ask(self, **params):
        """Lo que se responde ahora mismo, sin esperar a las descargas."""
        response = self.client.get("/api/noticias", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def load(self, **params):
        """Lo que se ve cuando terminan las descargas que toquen."""
        self.ask(**params)
        self.wait_idle()
        data = self.ask()
        self.assertFalse(data["refreshing"])
        return data

    def restart(self):
        self.wait_idle()
        news._feeds.clear()

    def requests(self, source):
        return [headers for url, headers, _ in self.feeds.calls if url == SOURCE[source].url]

    def wait_until(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            if time.monotonic() > deadline:
                self.fail("No se cumplió la condición")
            threading.Event().wait(0.005)

    def event(self):
        """Un Event que se activa al acabar el test, para no dejar hilos esperando."""
        event = threading.Event()
        self.addCleanup(event.set)
        return event


def at(**ago):
    return (NOW - timedelta(**ago)).isoformat()


def item_id(url):
    return hashlib.sha256(url.encode()).hexdigest()[:12]


def titles(data):
    return [item["title"] for item in data["items"]]


def state(data, source):
    return next(s for s in data["sources"] if s["id"] == source)


class NewsContractTests(NewsTestCase):
    def test_primera_consulta_sin_nada_guardado(self):
        release = self.event()
        for source in SOURCES:
            self.reply(source.id, lambda: (release.wait(10), Reply(304, {}, b""))[1])
        data = self.ask()
        self.assertEqual((data["refreshing"], data["updated_at"]), (True, None))
        self.assertEqual((data["featured"], data["items"]), ([], []))
        self.assertEqual([s["id"] for s in data["sources"]], [s.id for s in SOURCES])
        self.assertEqual({s["status"] for s in data["sources"]}, {"pending"})

    def test_respuesta_completa(self):
        self.crypto(coin_id="solana", symbol="sol")
        extra = "<category>Mercados</category><description>Texto del medio</description>"
        self.publish(CRIPTO, entry("Un exploit en Solana", "https://example.com/a#x", at(hours=9.25), extra))
        self.publish(BCE, entry("New banknotes", "https://example.com/b", at(hours=1)))
        data = self.load()
        first = {"id": item_id("https://example.com/b"), "source": BCE, "category": "economia",
                 "title": "New banknotes", "url": "https://example.com/b", "lang": "en",
                 "published_at": "2026-12-26T11:00:00Z"}
        second = {"id": item_id("https://example.com/a"), "source": CRIPTO, "category": "cripto",
                  "title": "Un exploit en Solana", "url": "https://example.com/a", "lang": "es",
                  "published_at": "2026-12-26T02:45:00Z"}
        self.assertEqual(data.keys(), {"refreshing", "updated_at", "featured", "items", "sources"})
        self.assertEqual(data["updated_at"], "2026-12-26T12:00:00Z")
        self.assertEqual(data["items"], [first, second])
        self.assertEqual(data["featured"], [{
            "item_id": second["id"], "level": "destacada", "score": 57, "event": "seguridad",
            "reasons": ["Seguridad y solvencia", "En tu cartera: SOL"]}])
        self.assertEqual(data["sources"][0], {
            "id": CRIPTO, "name": "CriptoNoticias", "category": "cripto", "official": False, "status": "ok",
            "count": 1, "last_success_at": "2026-12-26T12:00:00Z", "retry_at": "2026-12-26T12:01:00Z"})

    def test_destacadas_y_secundarias_estan_en_la_lista(self):
        self.publish(CRIPTO, entry("Un exploit vacía un protocolo", "https://example.com/1", at()),
                     entry("Bitcoin se desploma", "https://example.com/2", at(hours=1)))
        self.publish(ECONOMIA, entry("Wall Street cierra al alza", "https://example.com/3", at()),
                     entry("Un concurso de perros", "https://example.com/4", at()))
        data = self.load()
        shown = {item["id"]: item["title"] for item in data["items"]}
        self.assertEqual([(f["level"], shown[f["item_id"]], f["event"]) for f in data["featured"]], [
            ("destacada", "Un exploit vacía un protocolo", "seguridad"),
            ("destacada", "Bitcoin se desploma", "mercado"),  # brusco
            ("secundaria", "Wall Street cierra al alza", "mercado")])
        self.assertEqual(len(shown), 4)

    def test_force_no_valido(self):
        self.assertEqual(self.client.get("/api/noticias?force=quizas").status_code, 422)
        self.assertEqual(self.feeds.calls, [])

    def test_acceso(self):
        remote = TestClient(main.app, base_url="http://192.168.1.10:8000", client=("192.168.1.50", 5000))
        for token, expected in (("clave", (401, "token_required")), ("", (403, "remote_disabled"))):
            with self.subTest(expected), mock.patch.dict(os.environ, {"APP_ACCESS_TOKEN": token}):
                response = remote.get("/api/noticias")
                self.assertEqual((response.status_code, response.json()["code"]), expected)
        response = self.client.get("/api/noticias", headers={"Origin": "https://evil.example"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.feeds.calls, [])


class GameFilesTests(NewsTestCase):
    """GameTracking-CS2: solo lo que puede afectar a los precios, y sin repetir lo que anuncia Valve."""

    def shown(self, data):
        items = {item["id"]: item["title"] for item in data["items"]}
        return list(items.values()), [items[featured["item_id"]] for featured in data["featured"]]

    def test_un_cambio_sin_anunciar_se_destaca(self):
        self.skin()
        self.publish(STEAM, entry("Notas", date=at(hours=2), extra="<description>Un mapa nuevo</description>"))
        self.summarize(comment("Store changes\n\n### Store\n- Sticker prices go up: Foil 100 → 140",
                               date=at(hours=1, minutes=59)))
        data = self.load()
        line = "Sticker prices go up: Foil 100 → 140"
        self.assertEqual(self.shown(data), ([line, "Notas"], [line]))
        self.assertEqual(data["featured"][0], {
            "item_id": item_id("https://github.com/juego/commit/1"), "level": "destacada", "score": 58, "event": "cs2",
            "reasons": ["Cambios en CS2: pegatinas", "Tienes skins de CS2", "Visto en los archivos del juego"]})
        self.assertEqual((state(data, GAME_FILES)["status"], state(data, GAME_FILES)["count"]), ("ok", 1))

    def test_lo_tecnico_no_aparece(self):
        self.summarize(comment("Network limits\n\n- New convar `net_limit` 100", date=at(hours=2)))
        data = self.load()
        self.assertEqual(self.shown(data), ([], []))
        self.assertEqual((state(data, GAME_FILES)["status"], state(data, GAME_FILES)["count"]), ("quiet", 0))

    def test_si_valve_lo_anuncia_se_destaca_su_nota(self):
        body = "<description>Las pegatinas tienen un descuento</description>"
        self.publish(STEAM, entry("Notas", date=at(hours=2), extra=body))
        self.summarize(comment("Shop update\n\n- Stickers are now on sale", date=at(hours=1, minutes=55)))
        self.assertEqual(self.shown(self.load()), (["Shop update", "Notas"], ["Notas"]))
        # Lo que la nota no menciona sí se destaca, aunque sea la misma versión
        self.summarize(comment("Shop update\n\n- Stickers are now on sale\n- New knife finishes",
                               date=at(hours=1, minutes=55)))
        self.advance(minutes=1)
        data = self.load(force=True)
        self.assertEqual(self.shown(data), (["New knife finishes", "Notas"], ["Notas", "New knife finishes"]))
        self.assertEqual(data["featured"][1]["reasons"], [
            "Cambios en CS2: cuchillos", "Visto en los archivos del juego"])


class NewsWindowTests(NewsTestCase):
    def test_limite_incluido(self):
        for source, limit in ((CRIPTO, timedelta(hours=72)), (BCE, timedelta(days=14))):
            with self.subTest(source):
                self.restart()
                self.publish(source, entry("Justo", "https://example.com/1", (NOW - limit).isoformat()),
                             entry("Pasada", "https://example.com/2", (NOW - limit - timedelta(minutes=1)).isoformat()))
                self.assertEqual(titles(self.load(force=True)), ["Justo"])
                self.advance(minutes=1)
                self.assertEqual(titles(self.ask()), [])
                self.now = NOW
                self.publish(source)

    def test_conserva_las_que_el_canal_deja_de_listar(self):
        self.publish(CRIPTO, entry("Vieja", "https://example.com/1", at(hours=70)))
        self.load()
        self.publish(CRIPTO, entry("Nueva", "https://example.com/2", at()))
        self.advance(hours=1)
        self.assertEqual(titles(self.load()), ["Nueva", "Vieja"])
        self.advance(hours=2)
        self.assertEqual(titles(self.load()), ["Nueva"])
        self.assertNotIn("Vieja", self.cache.read_text(encoding="utf-8"))

    def test_la_fecha_no_se_rejuvenece(self):
        self.publish(CRIPTO, entry("Antes", date=at(hours=71)))
        self.load()
        self.advance(minutes=15)
        self.publish(CRIPTO, entry("Después", date=self.now.isoformat()))
        data = self.load()
        items = [(item["title"], item["published_at"]) for item in data["items"]]
        self.assertEqual(items, [("Después", "2026-12-23T13:00:00Z")])
        # Sigue sin parecer nueva cuando ya ha salido de la ventana y el canal la mantiene con otra fecha
        for _ in range(3):
            self.advance(hours=1)
            self.publish(CRIPTO, entry("Después", date=self.now.isoformat()))
            data = self.load()
        self.assertEqual((data["items"], state(data, CRIPTO)["status"]), ([], "quiet"))

    def test_fecha_futura(self):
        self.publish(CRIPTO, entry(date=at(minutes=-12)))
        for _ in range(2):
            self.assertEqual(self.load()["items"][0]["published_at"], "2026-12-26T12:00:00Z")
            self.advance(minutes=20)

    def test_repetida_en_el_mismo_canal(self):
        self.publish(CRIPTO, entry("Antiguo", date=at(hours=5)), entry("Reciente", date=at(hours=1)))
        items = self.load()["items"]
        self.assertEqual([(i["title"], i["published_at"]) for i in items], [("Reciente", "2026-12-26T07:00:00Z")])

    def test_mismo_enlace_en_dos_canales(self):
        for first, second in ((1, 5), (5, 1)):
            with self.subTest(horas=(first, second)):
                self.restart()
                self.cache.unlink(missing_ok=True)
                self.publish(ECONOMIA, entry("Segundo canal", date=at(hours=second)))
                self.publish(CRIPTO, entry("Primer canal", date=at(hours=first)))
                data = self.load()
                self.assertEqual([(i["source"], i["title"], i["published_at"]) for i in data["items"]],
                                 [(CRIPTO, "Primer canal", "2026-12-26T07:00:00Z")])
                self.assertEqual([state(data, s)["count"] for s in (CRIPTO, ECONOMIA)], [1, 1])


class NewsStatusTests(NewsTestCase):
    def test_caido_conserva_lo_guardado_y_no_afecta_a_los_demas(self):
        self.publish(CRIPTO, entry("Guardada", date=at()))
        self.load()
        failures = {
            "red": ConnectionError("x"), "tamaño": ValueError("x"), "tiempo": requests.exceptions.Timeout("x"),
            "403": Reply(403, {}, b""), "500": Reply(500, {}, b""), "xml": Reply(200, {}, b"<rss>"),
            "doctype": Reply(200, {}, b"<!DOCTYPE rss><rss/>"), "inesperado": KeyError("x"),
        }
        for n, (name, failure) in enumerate(failures.items(), 2):
            with self.subTest(name):
                self.advance(minutes=15)
                self.reply(CRIPTO, failure)
                self.publish(ECONOMIA, entry("Otro canal", "https://example.com/2", at()))
                data = self.load()
                self.assertEqual(len(self.requests(CRIPTO)), n)
                self.assertEqual((state(data, CRIPTO)["status"], state(data, ECONOMIA)["status"]), ("down", "ok"))
                self.assertEqual(state(data, CRIPTO)["last_success_at"], "2026-12-26T12:00:00Z")
                self.assertIn("Guardada", titles(data))

    def test_una_entidad_enorme_no_estropea_el_canal(self):
        huge = f"&#{'9' * 5000};"
        cases = {
            "titular": (CRIPTO, entry(f"Titular {huge}", date=at())),
            "etiqueta": (CRIPTO, entry(date=at(), extra=f"<category>{escape(huge)}</category>")),
            "cuerpo": (STEAM, entry(date=at(), extra=f"<description>{escape(huge)}</description>")),
        }
        for name, (source, bad) in cases.items():
            with self.subTest(name):
                self.restart()
                self.cache.unlink(missing_ok=True)
                self.publish(source, bad, entry("Correcta", "https://example.com/2", at()))
                data = self.load()
                self.assertEqual(state(data, source)["status"], "ok")
                self.assertIn("Correcta", titles(data))
                self.restart()
                self.assertEqual(titles(self.ask()), titles(data))
                self.publish(source)

    def test_todos_caidos_sin_nada_guardado(self):
        for source in SOURCES:
            self.reply(source.id, ConnectionError("x"))
        data = self.load()
        self.assertEqual({s["status"] for s in data["sources"]}, {"down"})
        self.assertEqual((data["updated_at"], data["items"]), (None, []))

    def test_vacio_y_sin_novedades(self):
        self.publish(CRIPTO, entry("Guardada", date=at()))
        self.publish(ECONOMIA, entry("Vieja", "https://example.com/2", at(days=4)))
        data = self.load()
        self.assertEqual((state(data, ECONOMIA)["status"], state(data, ECONOMIA)["count"]), ("quiet", 0))
        self.advance(minutes=15)
        self.publish(CRIPTO, entry("Sin fecha", date=None))
        data = self.load()
        self.assertEqual((state(data, CRIPTO)["status"], state(data, CRIPTO)["count"]), ("empty", 1))
        self.assertEqual(state(data, CRIPTO)["last_success_at"], data["updated_at"])
        self.assertEqual(titles(data), ["Guardada"])

    def test_304_conserva_las_noticias_y_cuenta_como_correcta(self):
        self.publish(CRIPTO, entry("Guardada", date=at()), ETag='"v1"', **{"Last-Modified": "ayer"})
        self.load()
        self.advance(minutes=15)
        self.reply(CRIPTO, Reply(304, {}, b""))
        data = self.load()
        self.assertEqual((titles(data), state(data, CRIPTO)["status"]), (["Guardada"], "ok"))
        self.assertEqual(state(data, CRIPTO)["last_success_at"], "2026-12-26T12:15:00Z")
        first, second = self.requests(CRIPTO)
        self.assertNotIn("If-None-Match", first)
        self.assertEqual((second["If-None-Match"], second["If-Modified-Since"]), ('"v1"', "ayer"))

    def test_una_respuesta_vacia_no_cambia_el_etag(self):
        self.publish(CRIPTO, entry(date=at()), ETag='"v1"')
        self.load()
        self.publish(CRIPTO, ETag='"vacio"')
        for _ in range(2):
            self.advance(minutes=15)
            self.load()
        self.assertEqual([h.get("If-None-Match") for h in self.requests(CRIPTO)], [None, '"v1"', '"v1"'])

    def test_un_etag_guardado_con_acentos_no_se_envia(self):
        self.publish(CRIPTO, entry(date=at()), ETag='"versión"', **{"Last-Modified": "ayer"})
        self.load()
        self.restart()
        self.assertIn("versión", self.cache.read_text(encoding="utf-8"))
        self.advance(minutes=15)
        self.load()
        headers = self.requests(CRIPTO)[1]
        self.assertNotIn("If-None-Match", headers)
        self.assertEqual(headers["If-Modified-Since"], "ayer")


class NewsScheduleTests(NewsTestCase):
    def count(self, **params):
        self.load(**params)
        return len(self.requests(CRIPTO))

    def test_cada_15_minutos_si_responde(self):
        self.publish(CRIPTO, entry(date=at()))
        self.assertEqual(self.count(), 1)
        self.assertEqual(len(self.feeds.calls), len(SOURCES))
        self.advance(minutes=14, seconds=59)
        self.assertEqual(self.count(), 1)
        self.advance(seconds=1)
        self.assertEqual(self.count(), 2)

    def test_a_los_5_minutos_si_falla(self):
        self.reply(CRIPTO, ConnectionError("x"))
        self.assertEqual(self.count(), 1)
        self.advance(minutes=4, seconds=59)
        self.assertEqual(self.count(), 1)
        self.advance(seconds=1)
        self.assertEqual(self.count(), 2)
        self.assertEqual(len(self.requests(ECONOMIA)), 1)

    def test_force_como_mucho_una_vez_por_minuto(self):
        for reply in (ConnectionError("x"), Reply(200, {}, rss(entry(date=at())).encode())):
            with self.subTest(type(reply).__name__):
                self.restart()
                self.cache.unlink(missing_ok=True)
                self.feeds.calls.clear()
                self.reply(CRIPTO, reply)
                self.assertEqual(self.count(), 1)
                self.advance(seconds=30)
                self.assertEqual(self.count(force=True), 1)
                self.assertIsNotNone(state(self.ask(), CRIPTO)["retry_at"])
                self.advance(seconds=31)
                self.assertIsNone(state(self.ask(), CRIPTO)["retry_at"])
                self.assertEqual(self.count(force=True), 2)

    def test_retry_after(self):
        http_date = "Sat, 26 Dec 2026 13:00:00 GMT"
        for status, header, wait in ((429, "3600", 3600), (503, "3600", 3600), (429, http_date, 3600),
                                     (503, "9" * 50, 86400), (429, "Fri, 01 Jan 2027 00:00:00 GMT", 86400)):
            with self.subTest(status, header=header[:30]):
                self.restart()
                self.cache.unlink(missing_ok=True)
                self.feeds.calls.clear()
                self.now = NOW
                self.reply(CRIPTO, Reply(status, {"Retry-After": header}, b""))
                self.assertEqual(self.count(), 1)
                self.restart()  # La espera también vale tras reiniciar
                self.advance(seconds=wait - 1)
                data = self.load(force=True)
                self.assertEqual(len(self.requests(CRIPTO)), 1)
                self.assertEqual(state(data, CRIPTO)["retry_at"],
                                 (NOW + timedelta(seconds=wait)).strftime("%Y-%m-%dT%H:%M:%SZ"))
                self.advance(seconds=1)
                self.assertEqual(self.count(), 2)

    def test_retry_after_que_no_cuenta(self):
        for status, header in ((403, "3600"), (429, "pronto"), (429, "-5"), (503, "Fri, 25 Dec 2026 07:00:00 GMT")):
            with self.subTest(status, header=header):
                self.restart()
                self.cache.unlink(missing_ok=True)
                self.feeds.calls.clear()
                self.reply(CRIPTO, Reply(status, {"Retry-After": header}, b""))
                self.assertEqual(self.count(), 1)
                self.advance(minutes=1)
                self.assertEqual(self.count(force=True), 2)

    def test_si_el_reloj_se_atrasa_se_descarga(self):
        self.load()
        self.advance(days=-1)
        self.assertEqual(self.count(), 2)

    def test_una_correccion_pequena_del_reloj_no_salta_la_espera(self):
        self.load()
        self.advance(seconds=-2)
        self.assertEqual(self.count(force=True), 1)
        self.assertEqual(state(self.ask(), CRIPTO)["retry_at"], "2026-12-26T12:01:00Z")

    def test_un_salto_grande_del_reloj_anula_retry_after(self):
        self.reply(CRIPTO, Reply(429, {"Retry-After": "3600"}, b""))
        self.load()
        self.advance(days=-3)
        self.assertEqual(self.count(), 2)


class NewsConcurrencyTests(NewsTestCase):
    def test_un_canal_lento_no_retrasa_la_consulta_ni_a_los_demas(self):
        release = self.event()
        self.publish(ECONOMIA, entry("Rápida", "https://example.com/2", at()))
        self.reply(CRIPTO, lambda: (release.wait(10), Reply(200, {}, rss(entry("Lenta", date=at())).encode()))[1])
        start = time.perf_counter()
        self.assertTrue(self.ask()["refreshing"])
        self.assertLess(time.perf_counter() - start, 1)

        self.wait_until(lambda: sum(s["status"] != "pending" for s in self.ask()["sources"]) == len(SOURCES) - 1)
        data = self.ask()
        self.assertEqual((data["refreshing"], titles(data)), (True, ["Rápida"]))
        self.assertEqual(state(data, CRIPTO)["status"], "pending")
        # Ni pasado el plazo se pide otra vez un canal que aún no ha terminado
        self.advance(hours=1)
        self.ask(force=True)
        self.assertEqual(len(self.requests(CRIPTO)), 1)
        release.set()
        self.wait_idle()
        self.assertEqual(set(titles(self.ask())), {"Rápida", "Lenta"})

    def test_consultas_simultaneas_no_duplican_descargas(self):
        release = self.event()
        for source in SOURCES:
            self.reply(source.id, lambda: (release.wait(10), Reply(304, {}, b""))[1])
        barrier = threading.Barrier(8)

        def consult():
            barrier.wait(10)
            news.start_refresh(force=True)

        threads = [threading.Thread(target=consult) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        release.set()
        self.wait_idle()
        self.assertEqual(sorted(url for url, *_ in self.feeds.calls), sorted(s.url for s in SOURCES))

    def block_first_write(self):
        """La primera escritura de la caché se detiene hasta que se active `release`."""
        writing, release = threading.Event(), self.event()
        write = news._write_cache

        def slow_write(feeds):
            if not writing.is_set():
                writing.set()
                release.wait(10)
            write(feeds)

        patch = mock.patch.object(news, "_write_cache", slow_write)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.wait_idle)
        self.addCleanup(release.set)
        return writing, release

    def test_no_termina_hasta_haber_guardado(self):
        writing, release = self.block_first_write()
        self.publish(CRIPTO, entry("Titular", date=at()))
        self.ask()
        self.assertTrue(writing.wait(10))
        self.assertTrue(news.is_refreshing())
        self.assertFalse(self.cache.exists())
        # Una escritura lenta tampoco detiene la consulta, que ya tiene todas las noticias
        start = time.perf_counter()
        data = self.ask()
        self.assertLess(time.perf_counter() - start, 1)
        self.assertEqual((data["refreshing"], titles(data)), (True, ["Titular"]))
        release.set()
        self.wait_until(lambda: not news.is_refreshing())
        self.assertIn("Titular", self.cache.read_text(encoding="utf-8"))

    def test_guarda_lo_que_termina_durante_otra_escritura(self):
        writing, release = self.block_first_write()
        self.ask()
        self.assertTrue(writing.wait(10))
        for source in SOURCES:
            self.publish(source.id, entry(source.id, f"https://example.com/{source.id}", at()))
        self.summarize(comment(date=at()))
        self.advance(minutes=2)
        self.ask(force=True)
        self.wait_until(lambda: len(self.feeds.calls) == 2 * len(SOURCES) - 1)  # todos menos el que está guardando
        release.set()
        self.wait_idle()
        self.assertEqual(len(titles(self.ask())), len(SOURCES) - 1)
        shown = titles(self.ask())
        self.restart()
        self.assertEqual(titles(self.ask()), shown)

    def test_un_fallo_al_guardar_no_deja_el_canal_ocupado(self):
        with mock.patch.object(news, "_write_cache", side_effect=RuntimeError("x")), \
                mock.patch.object(threading, "excepthook"):
            self.ask()
            self.wait_idle()
        self.advance(minutes=15)
        self.load()
        self.assertEqual(len(self.feeds.calls), 2 * len(SOURCES))
        self.assertTrue(self.cache.exists())

    def test_si_no_se_puede_crear_el_hilo_se_reintenta(self):
        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("x")), \
                self.assertRaises(RuntimeError):
            news.start_refresh()
        self.assertFalse(news.is_refreshing())
        self.load()
        self.assertEqual(len(self.feeds.calls), len(SOURCES))


class NewsCacheTests(NewsTestCase):
    def test_sobrevive_a_un_reinicio_sin_red(self):
        self.publish(CRIPTO, entry("Titular", date=at(hours=1)))
        self.publish(STEAM, entry("Notas", "https://example.com/2", at(hours=2),
                                  "<description>&lt;p&gt;Las cajas tienen un descuento&lt;/p&gt;</description>"))
        before = self.load()
        self.assertEqual(before["featured"][0]["reasons"][0], "Cambios en CS2: cajas")
        self.restart()
        for source in SOURCES:
            self.reply(source.id, ConnectionError("x"))
        self.assertEqual(self.ask(), before)
        self.advance(hours=1)
        after = self.load()
        self.assertEqual(after["items"], before["items"])
        self.assertEqual({s["status"] for s in after["sources"]}, {"down"})

    def test_un_archivo_ilegible_se_rehace(self):
        self.publish(CRIPTO, entry("Titular", date=at()))
        self.load()
        saved = self.cache.read_text(encoding="utf-8")
        for name, content in {"cortado": b"{", "otra versión": saved.replace('"version":1', '"version":2').encode(),
                              "otra codificación": b"\xff\xfe\x00"}.items():
            with self.subTest(name):
                self.assertNotEqual(content, saved.encode())
                self.restart()
                self.cache.write_bytes(content)
                self.feeds.calls.clear()
                self.assertEqual(titles(self.load()), ["Titular"])
                self.assertEqual(len(self.feeds.calls), len(SOURCES))
                self.assertEqual(self.cache.read_text(encoding="utf-8"), saved)

    def test_un_corte_al_escribir_no_estropea_el_archivo_anterior(self):
        self.publish(CRIPTO, entry("Titular", date=at()))
        self.load()
        saved = self.cache.read_bytes()
        write_text = Path.write_text

        def cut(path, text, **kwargs):
            write_text(path, text[:len(text) // 2], **kwargs)
            raise OSError("disco lleno")

        self.advance(minutes=15)
        with mock.patch.object(Path, "write_text", cut):
            self.assertEqual(titles(self.load()), ["Titular"])
        self.assertEqual(self.cache.read_bytes(), saved)
        self.advance(minutes=15)
        self.load()
        self.assertNotEqual(self.cache.read_bytes(), saved)


class NewsPortfolioTests(NewsTestCase):
    def reasons(self):
        return [reason for featured in self.ask()["featured"] for reason in featured["reasons"][1:]]

    def test_la_cartera_se_lee_en_cada_consulta(self):
        self.publish(CRIPTO, entry("Dogecoin cae tras dos días de ventas", date=at()))
        self.load()
        calls = len(self.feeds.calls)
        self.assertEqual(self.reasons(), [])
        coin = self.crypto(coin_id="doge", symbol="doge", amount=2)
        self.assertEqual(self.reasons(), ["En tu cartera: DOGE"])
        sale = self.client.post(f"/api/inversiones/crypto/{coin}/vender", json={"amount_sold": 2, "sell_price": 1})
        self.assertEqual(sale.status_code, 200)
        self.assertEqual(self.reasons(), [])
        self.assertEqual(len(self.feeds.calls), calls)

    def test_estables_y_skins(self):
        self.publish(CRIPTO, entry("USDT pierde la paridad", date=at()))
        self.publish(STEAM, entry("Las pegatinas tienen un descuento", "https://example.com/2", at()))
        self.load()
        self.assertEqual(self.reasons(), ["Fuente oficial"])
        self.add(StablecoinBalance, symbol="usdt", amount=5)
        self.skin()
        self.assertEqual(self.reasons(), ["Tienes skins de CS2", "Fuente oficial", "En tu cartera: USDT"])

    def test_la_cartera_no_cambia_lo_que_se_pide_ni_lo_que_se_guarda(self):
        self.publish(CRIPTO, entry("Dogecoin sufre un exploit", date=at()), ETag='"v1"')
        self.publish(STEAM, entry("Las pegatinas tienen un descuento", "https://example.com/2", at()))
        results = []
        for has_portfolio in (False, True):
            self.restart()
            self.cache.unlink(missing_ok=True)
            self.feeds.calls.clear()
            self.now = NOW
            if has_portfolio:
                self.crypto(coin_id="dogecoin", symbol="DOGE", amount=98765.4321)
                self.skin(buy_price=76543.21)
                self.add(StablecoinBalance, symbol="USDT", amount=54321.98)
            with self.assertLogs(LOG_NAME) as logs:
                self.load()
                self.advance(minutes=15)
                self.reply(ECONOMIA, ConnectionError("x"))
                data = self.load()
            requested = sorted((url, sorted(headers.items())) for url, headers, _ in self.feeds.calls)
            results.append((requested, self.cache.read_bytes(), sorted(logs.output)))
            self.publish(ECONOMIA)
        self.assertEqual(results[0], results[1])
        self.assertEqual(len(results[0][0]), 2 * len(SOURCES))
        self.assertEqual(len(results[0][2]), 1)
        self.assertNotIn("Dogecoin", results[0][2][0])
        self.assertIn("En tu cartera: DOGE", str(data["featured"]))
        for amount in ("98765", "76543", "54321"):
            self.assertNotIn(amount, str(data))

    def test_responde_rapido_con_200_noticias_y_50_activos(self):
        coins = [line.split(" | ")[0] for line in COINS.strip().splitlines()][:50]
        for coin in coins:
            self.crypto(coin_id=coin, symbol=coin[:4].upper(), coingecko_id=coin)
        for source in (CRIPTO, ECONOMIA):
            self.publish(source, *(
                entry(f"{coins[n % 50]} cae un {n} % tras el robo", f"https://example.com/{source}/{n}", at(minutes=n))
                for n in range(100)))
        self.assertEqual(len(self.load()["items"]), 200)

        def seconds():
            start = time.perf_counter()
            self.ask()
            return time.perf_counter() - start

        # La más rápida de tres: otro proceso puede ocupar el equipo un instante
        self.assertLess(min(seconds() for _ in range(3)), 0.3)
