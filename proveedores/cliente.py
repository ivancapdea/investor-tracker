"""Lo que comparten los proveedores: la petición, el precio que devuelven y la memoria de lo ya consultado."""
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Generic, Literal, Mapping, NamedTuple, Optional, TypeVar

from curl_cffi import requests

from registro import log

# La aplicación se identifica como lo que es: no se hace pasar por un navegador
USER_AGENT = "InvestmentTracker/1.0"
# Durante este plazo no se vuelve a preguntar lo mismo, y un precio cuenta como actual
FRESH_FOR = timedelta(minutes=10)

Currency = Literal["USD", "EUR"]
T = TypeVar("T")


class Price(NamedTuple):
    """Precio de una unidad, en la moneda en que lo da la fuente."""

    amount: float
    currency: Currency
    source: str
    at: datetime  # cuándo respondió la fuente, en UTC
    estimated: bool = False  # la fuente no da este precio, sino una referencia

    @property
    def is_fresh(self) -> bool:
        return datetime.utcnow() - self.at < FRESH_FOR

    def in_eur(self, usd_to_eur: float) -> float:
        return self.amount * usd_to_eur if self.currency == "USD" else self.amount


class DailyPrices(NamedTuple):
    """Un precio por día (UTC): {'YYYY-MM-DD': precio}. Vacío si la fuente no lo tiene o no responde."""

    prices: dict[str, float]
    currency: Currency


class Reply(NamedTuple):
    status: int  # 0 si no hubo respuesta
    data: Any = None  # None si no es un JSON válido o el código no es 200
    headers: Mapping[str, str] = {}


class Http:
    """Única salida a la red de los proveedores. Un fallo no lanza un error: se devuelve en Reply."""

    def __init__(self):
        self.session = requests.Session(headers={"User-Agent": USER_AGENT})

    def get(self, url: str, source: str, context: str = "", headers: Optional[dict] = None, params: Optional[dict] = None,
            timeout: int = 10) -> Reply:
        label = f"{source} ({context})" if context else source
        try:
            response = self.session.get(url, headers=headers, params=params, timeout=timeout)
            if response.status_code != 200:
                return Reply(response.status_code, None, response.headers)
            try:
                return Reply(200, response.json(), response.headers)
            except ValueError:
                log.warning("[%s] Respuesta JSON inválida.", label)
                return Reply(200, None, response.headers)
        except Exception as exc:  # sin el mensaje: puede llevar la dirección con la clave
            log.warning("[%s] Error de conexión: %s", label, type(exc).__name__)
            return Reply(0)


class Provider:
    """Una fuente. Desactivada se comporta como si no respondiera."""

    id: str
    name: str

    def __init__(self, http: Http, enabled: bool = True):
        self.http = http
        self.enabled = enabled

    def _get(self, url: str, context: str = "", *, section: str = "", pause: float = 0, **options) -> Reply:
        """pause: segundos de espera antes de preguntar, para no saturar la fuente."""
        if not self.enabled:
            return Reply(0)
        if pause:
            time.sleep(pause)
        return self.http.get(url, f"{self.name} {section}".strip(), context, **options)

    def _warn(self, reply: Reply, context: str = "") -> None:
        """Anota un código de error. Sin respuesta, ya lo ha anotado Http."""
        if reply.status not in (0, 200):
            log.warning("[%s] HTTP %s%s", self.name, reply.status, f" para '{context}'" if context else "")


class Remembered(NamedTuple):
    value: Any
    at: datetime

    @property
    def is_fresh(self) -> bool:
        return datetime.utcnow() - self.at < FRESH_FOR


class Memory(Generic[T]):
    """Última respuesta a cada consulta. Pasado FRESH_FOR se vuelve a preguntar, pero sirve de respaldo si no contestan."""

    def __init__(self):
        self.entries: dict[str, Remembered] = {}

    def fresh(self, key: str) -> Optional[Remembered]:
        entry = self.entries.get(key)
        return entry if entry and entry.is_fresh else None

    def last(self, key: str) -> Optional[T]:
        entry = self.entries.get(key)
        return entry.value if entry else None

    def save(self, key: str, value: Optional[T], at: datetime) -> Optional[T]:
        self.entries[key] = Remembered(value, at)
        return value


def positive(raw: Any) -> float:
    """El número que da una fuente, o 0 si no es un precio utilizable."""
    try:
        amount = float(raw)
    except (TypeError, ValueError):
        return 0.0
    return amount if 0 < amount < float("inf") else 0.0


def utc_day(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")


def utc_timestamp(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())
