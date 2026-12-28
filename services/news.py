"""
Noticias: cuándo se descarga cada canal, qué se conserva y qué se responde.

Siempre se piden los mismos canales. La cartera se cruza al responder, en el equipo, y no se guarda con
las noticias. Lo descargado va a cache/, fuera de la base de datos.
"""
import threading
from datetime import datetime, timedelta, timezone
from typing import Literal, Mapping

from pydantic import AwareDatetime, BaseModel

from configuracion import read_settings
from database import DB_PATH, StablecoinBalance
from registro import log
from services.news_feeds import SOURCES as ALL_SOURCES, NewsItem, Source, download, parse_date, parse_feed, parse_summaries
from services.news_rules import RULES, Candidate, Portfolio, keep_unannounced, pick_featured, score
from services.news_terms import EVENTS
from services.ledger import load_holdings
from services.portfolio_service import resolve_coingecko_id

CACHE_PATH = DB_PATH.parent / "cache" / "noticias.json"
REFRESH_WAIT = timedelta(minutes=15)
RETRY_WAIT = timedelta(minutes=5)
FORCE_WAIT = timedelta(minutes=1)
MAX_RETRY_AFTER = timedelta(hours=24)
SOURCES = tuple(source for source in ALL_SOURCES if source.id not in read_settings().disabled_sources)


class FeedState(BaseModel):
    """Lo último que se sabe de un canal. No se modifica: cada cambio crea otro."""
    started_at: AwareDatetime | None = None
    last_success_at: AwareDatetime | None = None
    retry_after: AwareDatetime | None = None
    outcome: Literal["ok", "empty", "down"] | None = None
    etag: str | None = None
    last_modified: str | None = None
    items: list[NewsItem] = []


class NewsCache(BaseModel):
    version: Literal[1]
    feeds: dict[str, FeedState]


# Estado de cada canal y canales que se están descargando, protegidos por _lock
_lock = threading.Lock()
_feeds: dict[str, FeedState] = {}
_running: set[str] = set()
# Un canal termina cada vez, para que el último guarde lo de todos
_finish_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


# ------------------------------------------------------------------------------
# Caché
# ------------------------------------------------------------------------------


def _load_cache() -> None:
    """Recupera lo guardado si aún no hay nada en memoria. Requiere _lock."""
    if _feeds:
        return
    try:
        _feeds.update(NewsCache.model_validate_json(CACHE_PATH.read_bytes()).feeds)
    except (OSError, ValueError):
        pass  # No existe o no se entiende: se descarga todo de nuevo


def _write_cache(feeds: dict[str, FeedState]) -> None:
    try:
        CACHE_PATH.parent.mkdir(exist_ok=True)
        partial = CACHE_PATH.with_suffix(".tmp")
        partial.write_text(NewsCache(version=1, feeds=feeds).model_dump_json(), encoding="utf-8")
        partial.replace(CACHE_PATH)
    except OSError as e:
        log.warning("[Noticias] No se pudieron guardar: %s", type(e).__name__)


# ------------------------------------------------------------------------------
# Descarga
# ------------------------------------------------------------------------------


def is_refreshing() -> bool:
    with _lock:
        return bool(_running)


def start_refresh(force: bool = False) -> None:
    """Descarga en segundo plano los canales que toquen. `force` acorta la espera a un minuto."""
    with _lock:
        _load_cache()
        now = _now()
        for source in SOURCES:
            state = _feeds.get(source.id, FeedState())
            if source.id in _running or not _is_due(state, force, now):
                continue
            state = state.model_copy(update={"started_at": now})
            # El hilo necesita _lock para terminar: no puede salir de _running antes de entrar
            threading.Thread(target=_refresh, args=(source, state), daemon=True).start()
            _feeds[source.id] = state
            _running.add(source.id)


def _is_due(state: FeedState, force: bool, now: datetime) -> bool:
    wait = FORCE_WAIT if force else RETRY_WAIT if state.outcome == "down" else REFRESH_WAIT
    return state.outcome is None or _waiting_until(state, wait, now) is None


def _waiting_until(state: FeedState, wait: timedelta, now: datetime) -> datetime | None:
    """
    Hora hasta la que no se pide otra vez el canal, o None si ya se puede. Si el reloj del equipo se atrasa
    unos segundos, la espera sigue; si queda muy atrás, las horas anotadas dejan de contar.
    """
    times = []
    if state.started_at and abs(now - state.started_at) < wait:
        times.append(state.started_at + wait)
    if state.retry_after and now < state.retry_after <= now + MAX_RETRY_AFTER:
        times.append(state.retry_after)
    return max(times, default=None)


def _refresh(source: Source, previous: FeedState) -> None:
    state = previous.model_copy(update={"outcome": "down", "retry_after": None})
    try:
        state = _fetch(source, previous)
    except Exception as e:
        log.warning("[Noticias] %s no responde bien: %s: %s", source.name, type(e).__name__, e)
    finally:
        _finish(source, state)


def _fetch(source: Source, previous: FeedState) -> FeedState:
    """Estado del canal tras descargarlo. Lanza una excepción si no se llega a leer."""
    reply = download(source, previous.etag, previous.last_modified)
    now = _now()
    if reply.status not in (200, 304):
        log.warning("[Noticias] %s responde con el código %s", source.name, reply.status)
        retry_after = _read_retry_after(reply.headers, now) if reply.status in (429, 503) else None
        return previous.model_copy(update={"outcome": "down", "retry_after": retry_after})

    success = {"outcome": "ok", "last_success_at": now, "retry_after": None}
    if reply.status == 200:
        if source.is_github:
            listed = parse_summaries(reply.body)
        else:
            listed = parse_feed(reply.body, with_body=source.id == "steam_cs2")
        if listed:
            success |= {
                "etag": reply.headers.get("ETag"),
                "last_modified": reply.headers.get("Last-Modified"),
                "items": _merge(source, previous.items, listed, now),
            }
        else:
            success["outcome"] = "empty"
    return previous.model_copy(update=success)


def _read_retry_after(headers: Mapping[str, str], now: datetime) -> datetime | None:
    """Hora a partir de la que el canal admite otra petición. Puede venir en segundos o como fecha."""
    value = headers.get("Retry-After", "").strip()
    if value.isdecimal():
        return now + timedelta(seconds=min(int(value), MAX_RETRY_AFTER.total_seconds()))
    until = parse_date(value)
    return until and min(until, now + MAX_RETRY_AFTER)


def _merge(source: Source, saved: list[NewsItem], listed: list[NewsItem], now: datetime) -> list[NewsItem]:
    """
    Las que lista el canal y las guardadas que siguen en su ventana. Las que aún lista se conservan aunque
    sean antiguas: si se olvidara su fecha, volverían a parecer nuevas al cambiarla el canal.
    """
    known = {item.id: item for item in saved}
    kept = {item.id: item for item in saved if now - item.published_at <= source.window}
    # Si el canal repite un enlace, queda el titular más reciente
    for item in reversed(listed):
        published_at = min(item.published_at, known.get(item.id, item).published_at, now)
        known[item.id] = kept[item.id] = item.model_copy(update={"published_at": published_at})
    return list(kept.values())


def _finish(source: Source, state: FeedState) -> None:
    """
    Publica el estado del canal y, si es el último, guarda la caché. No sale de _running hasta después: así,
    cuando is_refreshing() dice que no, ya está guardado. Se escribe sin _lock para no detener las consultas.
    """
    with _finish_lock:
        try:
            with _lock:
                _feeds[source.id] = state
                feeds = dict(_feeds) if _running == {source.id} else None
            if feeds:
                _write_cache(feeds)
        finally:
            with _lock:
                _running.discard(source.id)


# ------------------------------------------------------------------------------
# Respuesta
# ------------------------------------------------------------------------------


def build_news(session) -> dict:
    """Respuesta de /api/noticias con lo que haya en memoria, sin esperar a las descargas."""
    with _lock:
        feeds = {source.id: _feeds.get(source.id, FeedState()) for source in SOURCES}
        refreshing = bool(_running)
    now = _now()

    # Si varios canales traen la misma noticia, vale la fecha más antigua
    dates: dict[str, datetime] = {}
    for state in feeds.values():
        for item in state.items:
            dates[item.id] = min(item.published_at, dates.get(item.id, item.published_at))

    portfolio = _read_portfolio(session)
    news: dict[str, tuple[NewsItem, Source]] = {}
    sources = []
    for source in SOURCES:
        state = feeds[source.id]
        visible = [item for item in state.items if now - dates[item.id] <= source.window]
        if source.is_github:
            # Casi todo son detalles técnicos: solo se muestra lo que puede afectar a los precios
            visible = [item for item in visible if RULES.judge(item, source, portfolio)]
        for item in visible:
            news.setdefault(item.id, (item.model_copy(update={"published_at": dates[item.id]}), source))
        sources.append(_describe_source(source, state, len(visible), now))

    candidates = keep_unannounced([
        Candidate(item, source, verdict, score(verdict.base, item.published_at, now))
        for item, source in news.values() if (verdict := RULES.judge(item, source, portfolio))
    ])
    # El titular de un hallazgo en los archivos del juego es la frase que lo cuenta
    news.update((c.item.id, (c.item, c.source)) for c in candidates)
    return {
        "refreshing": refreshing,
        "updated_at": _iso(max((s.last_success_at for s in feeds.values() if s.last_success_at), default=None)),
        "featured": [
            {
                "item_id": candidate.item.id,
                "level": level,
                "score": candidate.score,
                "event": EVENTS[candidate.verdict.event].kind,
                "reasons": candidate.verdict.reasons,
            }
            for level, candidate in pick_featured(candidates)
        ],
        "items": [
            {
                "id": item.id,
                "source": source.id,
                "category": source.category,
                "title": item.title,
                "url": item.url,
                "lang": source.lang,
                "published_at": _iso(item.published_at),
            }
            for item, source in sorted(news.values(), key=lambda n: (n[0].published_at, n[0].id), reverse=True)
        ],
        "sources": sources,
    }


def _describe_source(source: Source, state: FeedState, count: int, now: datetime) -> dict:
    if state.outcome is None:
        status = "pending"
    elif state.outcome != "ok":
        status = state.outcome
    else:
        status = "ok" if count else "quiet"

    return {
        "id": source.id,
        "name": source.name,
        "category": source.category,
        "official": source.official,
        "status": status,
        "count": count,
        "last_success_at": _iso(state.last_success_at),
        "retry_at": _iso(_waiting_until(state, FORCE_WAIT, now)),
    }


def _read_portfolio(session) -> Portfolio:
    holdings = load_holdings(session)
    return RULES.portfolio(
        coins=[(resolve_coingecko_id(lot, quote.coingecko_id), lot.symbol) for lot, quote in holdings if lot.asset_type == "crypto"],
        stablecoins=[symbol for symbol, in session.query(StablecoinBalance.symbol)],
        has_skins=any(lot.asset_type == "skin" for lot, _ in holdings),
    )


def _iso(value: datetime | None) -> str | None:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else None
