"""
Canales de las noticias: descarga y lectura. Son RSS, salvo GameTracking-CS2, que son comentarios de GitHub.

Todo lo que llega es de terceros: se limita el tamaño y el tiempo, se rechaza el XML con DOCTYPE y solo
salen de aquí titulares en texto plano y enlaces https.
"""
import hashlib
import html
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from time import monotonic
from typing import Mapping, NamedTuple
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

from curl_cffi import requests
from pydantic import AwareDatetime, BaseModel

USER_AGENT = "InvestmentTracker/1.0 (lector RSS local)"
DOWNLOAD_SECONDS = 10
MAX_BYTES = 1024 * 1024
MAX_REDIRECTS = 3
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_ITEMS = 100
MAX_TITLE_LENGTH = 300
MAX_URL_LENGTH = 2048
# html.unescape lanza un error con una entidad de más de 4300 cifras, y limpiar un texto enorme es muy lento
MAX_RAW_LENGTH = 4000

# En GitHub puede comentar cualquiera; ninguna cuenta de usuario puede llevar «[bot]»
SUMMARY_AUTHOR = "github-actions[bot]"
MAX_SUMMARIES = 20
LAST_PAGE = re.compile(r'<([^<>]*)>; rel="last"')
COMMENT_ANCHOR = re.compile(r"#commitcomment-\d{1,20}$")
# Marcas de título y de lista al empezar la línea, negritas y código
MARKDOWN = re.compile(r"^\s*(?:#+|[-*])(?:\s+|$)|\*\*|`")

DC_DATE = "{http://purl.org/dc/elements/1.1/}date"
# Se detiene en el siguiente «<»: con «[^>]*», un texto lleno de «<a» sin cerrar tardaría minutos
TAG = re.compile(r"<[a-zA-Z/!][^<>]*>")


class Source(NamedTuple):
    id: str
    name: str
    category: str
    lang: str
    official: bool
    url: str
    is_github: bool = False

    @property
    def window(self) -> timedelta:
        """Antigüedad máxima de sus noticias: los organismos oficiales y GameTracking-CS2 publican mucho menos."""
        return timedelta(days=14) if self.official or self.is_github else timedelta(hours=72)


# Si dos canales traen la misma noticia, manda el primero
SOURCES = (
    Source("criptonoticias", "CriptoNoticias", "cripto", "es", False, "https://www.criptonoticias.com/feed/"),
    Source("bit2me", "Bit2Me News", "cripto", "es", False, "https://news.bit2me.com/feed/"),
    Source("investing_cripto", "Investing · Cripto", "cripto", "es", False,
           "https://es.investing.com/rss/news_301.rss"),
    Source("europapress", "Europa Press", "economia", "es", False, "https://www.europapress.es/rss/rss.aspx?ch=00136"),
    Source("dw_economia", "DW Economía", "economia", "es", False, "https://rss.dw.com/rdf/rss-sp-eco"),
    Source("investing_economia", "Investing · Economía", "economia", "es", False,
           "https://es.investing.com/rss/news_14.rss"),
    Source("bce", "BCE", "economia", "en", True, "https://www.ecb.europa.eu/rss/press.html"),
    Source("fed", "Reserva Federal", "economia", "en", True,
           "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    Source("cincodias", "Cinco Días", "bolsa", "es", False,
           "https://feeds.elpais.com/mrss-s/pages/ep/site/cincodias.elpais.com/section/mercados-financieros/portada"),
    Source("steam_cs2", "Steam · Counter-Strike 2", "cs2", "es", True,
           "https://store.steampowered.com/feeds/news/app/730/?l=spanish"),
    # Compara los archivos de cada versión del juego. Una IA resume los cambios en un comentario
    Source("gametracking_cs2", "GameTracking-CS2 · sin confirmar", "cs2", "en", False,
           "https://api.github.com/repos/SteamTracking/GameTracking-CS2/comments?per_page=100", is_github=True),
)


class NewsItem(BaseModel):
    id: str
    title: str
    url: str
    published_at: AwareDatetime
    tags: list[str] = []
    body: str = ""  # HTML sin limpiar o, si viene de GitHub, texto plano de _read_markdown


class Reply(NamedTuple):
    status: int
    headers: Mapping[str, str]
    body: bytes


def http_get(url: str, headers: dict[str, str], timeout: float) -> Reply:
    """Una petición, sin seguir redirecciones. Es la única función de este módulo que usa la red."""
    body = bytearray()

    def write(chunk: bytes) -> int:
        body.extend(chunk)
        if len(body) > MAX_BYTES:
            # Devolver menos de lo recibido no detiene la descarga en curl_cffi; una excepción, sí
            raise ValueError("El canal ocupa demasiado")
        return len(chunk)

    # Sin `impersonate`, para no hacerse pasar por un navegador. `timeout` cuenta la petición entera
    response = requests.get(url, headers=headers, timeout=timeout, allow_redirects=False, content_callback=write)
    return Reply(response.status_code, response.headers, bytes(body))


def download(source: Source, etag: str | None, last_modified: str | None) -> Reply:
    """Respuesta final del canal, con cualquier código. Lanza una excepción si no se llega a ella."""
    headers = {"User-Agent": USER_AGENT}
    # En GitHub no sirven: la primera página ya no cambia cuando aparece otra, y lo nuevo está en la última.
    # Al empezar una página, lo de las anteriores solo queda en la caché: es un hueco de días, una vez al año
    # Con caracteres no ASCII no se podrían reenviar tal como llegaron
    if etag and etag.isascii() and not source.is_github:
        headers["If-None-Match"] = etag
    if last_modified and last_modified.isascii() and not source.is_github:
        headers["If-Modified-Since"] = last_modified

    deadline = monotonic() + DOWNLOAD_SECONDS
    url = source.url
    for _ in range(MAX_REDIRECTS + 1):
        remaining = deadline - monotonic()
        # curl redondea a milisegundos y 0 significa «sin límite»
        if remaining < 0.1:
            raise TimeoutError("El canal tarda demasiado")
        reply = http_get(url, headers, remaining)
        last_page = source.is_github and reply.status == 200 and LAST_PAGE.search(reply.headers.get("Link", ""))
        if not last_page and reply.status not in REDIRECT_STATUSES:
            return reply
        target = clean_url(last_page[1] if last_page else urljoin(url, reply.headers.get("Location", "")))
        if target is None:
            raise ValueError("El canal redirige a una dirección no admitida")
        url = target
    raise ValueError("El canal redirige demasiadas veces")


class _NoDoctype(ET.TreeBuilder):
    """Sin DOCTYPE no hay entidades propias, que pueden multiplicar el tamaño del documento."""

    def doctype(self, name, pubid, system):
        raise ValueError("El canal contiene un DOCTYPE")


def parse_feed(data: bytes, with_body: bool) -> list[NewsItem]:
    """
    Noticias válidas de un canal RSS 2.0 o RSS 1.0 (RDF), de más reciente a más antigua.
    Lanza ValueError o ET.ParseError si el XML no se admite.
    """
    root = ET.fromstring(data, parser=ET.XMLParser(target=_NoDoctype()))
    items = [item for element in root.iterfind(".//{*}item") if (item := _read_item(element, with_body))]
    return sorted(items, key=lambda item: item.published_at, reverse=True)[:MAX_ITEMS]


def _read_item(element: ET.Element, with_body: bool) -> NewsItem | None:
    # Con el espacio de nombres del propio item no se confunden title y media:title, ni link y atom:link
    namespace = element.tag.removesuffix("item")

    def text(tag: str) -> str:
        return element.findtext(namespace + tag, "")

    return _build_item(
        text("link"), text("pubDate") or element.findtext(DC_DATE, ""), shorten(clean_text(text("title"))),
        tags=[clean_text(tag.text or "") for tag in element.iterfind(namespace + "category")],
        body=text("description") if with_body else "",
    )


def _build_item(link: str, date: str, title: str, body: str, tags: list[str] | None = None) -> NewsItem | None:
    """La noticia, o None si no tiene titular o si el enlace o la fecha no valen."""
    url = clean_url(link)
    published_at = parse_date(date)
    if not title or url is None or published_at is None:
        return None
    return NewsItem(
        id=hashlib.sha256(url.encode()).hexdigest()[:12],
        title=title,
        url=url,
        published_at=published_at,
        tags=tags or [],
        body=body,
    )


def parse_summaries(data: bytes) -> list[NewsItem]:
    """
    Resúmenes de los cambios del juego, de más reciente a más antiguo. Lanza ValueError si el JSON no es una
    lista de comentarios de GitHub.
    """
    try:
        comments = json.loads(data)
    except RecursionError:
        raise ValueError("El JSON tiene demasiados niveles") from None
    if not isinstance(comments, list):
        raise ValueError("La respuesta no es una lista de comentarios")
    items = [item for comment in comments if (item := _read_summary(comment))]
    return sorted(items, key=lambda item: item.published_at, reverse=True)[:MAX_SUMMARIES]


def _read_summary(comment) -> NewsItem | None:
    try:
        if comment["user"]["login"] != SUMMARY_AUTHOR:
            return None
        title, *lines = _read_markdown(comment["body"])
        url = comment["html_url"]
        item = _build_item(url, comment["created_at"], shorten(title), body="\n".join(lines))
        # El resumen está al final de la página, detrás de todos los archivos: hay que enlazarlo a él
        if item and (anchor := COMMENT_ANCHOR.search(url)):
            item.url += anchor[0]
        return item
    except (TypeError, KeyError, ValueError, AttributeError):
        return None


def _read_markdown(text: str) -> list[str]:
    """Líneas en texto plano: primero el titular y después cada frase, seguida de sus detalles con «·»."""
    lines: list[str] = []
    for raw in text.splitlines():
        if not (line := clean_text(MARKDOWN.sub("", raw))):
            continue
        # Los detalles son las líneas con sangría
        if raw[0].isspace() and len(lines) > 1:
            lines[-1] = f"{lines[-1].rstrip('.:')} · {line}"
        else:
            lines.append(line)
    return lines


def shorten(title: str, length: int = MAX_TITLE_LENGTH) -> str:
    return title if len(title) <= length else title[:length - 1] + "…"


def _is_invisible(char: str) -> bool:
    """
    Caracteres de control y de formato, como los que invierten la dirección del texto, y los sustitutos sueltos
    que admite JSON, que no se pueden guardar en UTF-8.
    """
    return unicodedata.category(char) in ("Cc", "Cf", "Cs")


def clean_text(raw: str) -> str:
    """Texto plano en una línea. Puede contener «<» y «&»: hay que mostrarlo como texto, no como HTML."""
    text = html.unescape(TAG.sub(" ", raw[:MAX_RAW_LENGTH]))
    text = "".join(c for c in text if c.isspace() or not _is_invisible(c))
    # NFC: una vocal con la tilde aparte pasa a ser un solo carácter
    return " ".join(unicodedata.normalize("NFC", text).split())


def clean_url(raw: str) -> str | None:
    """El enlace sin «#…», o None si no es https, lleva usuario o contiene caracteres sospechosos."""
    url = raw.strip().partition("#")[0]
    if len(url) > MAX_URL_LENGTH or any(c.isspace() or _is_invisible(c) for c in url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme == "https" and parts.hostname and "@" not in parts.netloc else None


def parse_date(raw: str) -> datetime | None:
    """Fecha ISO 8601 o RFC 822, en UTC y sin microsegundos. Sin zona horaria se toma como UTC."""
    for read in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            value = read(raw.strip())
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc).replace(microsecond=0)
        except (ValueError, TypeError, OverflowError):
            continue
    return None
