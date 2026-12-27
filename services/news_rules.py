"""
Reglas de las noticias: de qué trata cada titular, cuánto importa y por qué, y cuáles se destacan.

Todo se decide en el equipo con las listas de news_terms.py. La cartera solo se compara con los
titulares ya descargados: no influye en lo que se pide a los medios.
"""
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta
from typing import Iterable, NamedTuple

from services.news_feeds import NewsItem, Source, clean_text, shorten
from services.news_terms import (
    COINS,
    CS2_NAMES,
    EVENTS,
    HALF_LIFE_HOURS,
    LEVELS,
    MAJOR_COINS,
    MAJOR_STABLECOINS,
    OFFICIAL_POINTS,
    OWNED_POINTS,
    PENALTIES,
    PENALTY_TAGS,
    TERMS,
)

MAX_NAMES_IN_REASON = 3
COIN_SUFFIX = re.compile(r" (?:protocol|network|token|coin|finance|chain|dao)(?!\w)")
NUMBERED_LIST = re.compile(r"(?<!\w)\d+ (?:claves|cosas|acciones|valores|preguntas|errores|razones|trucos)(?!\w)")
QUOTED_PERSON = re.compile(r": [\"“«]")
ETF = re.compile(r"(?<!\w)etfs?(?!\w)")
# «Una empresa se dispara en Bolsa» no es un movimiento de la bolsa
LISTED_IN = re.compile(r"(?<!\w)en (?:bolsa|la bolsa de)(?!\w)")
CS2_TITLE = re.compile(r"(?<!\w)(?:counter-strike|cs2)(?!\w)")
BLOCK_TAG = re.compile(r"</?(?:br|li|p|div|tr|h[1-6])\b[^<>]*>", re.IGNORECASE)
SENTENCE_END = re.compile(r"[.!?;]")
DETAIL_END = re.compile(r"[.!?;·]")
# Valve publica sus notas a la vez que la versión del juego. Los archivos se comparan después: casi siempre en
# media hora, y como mucho en 1,2 horas entre agosto de 2025 y diciembre de 2026
SAME_RELEASE = timedelta(minutes=90)
MAX_FINDING_LENGTH = 240


def _fold(text: str) -> str:
    """Sin acentos y con todos los guiones como «-». Conserva las mayúsculas."""
    text = unicodedata.normalize("NFKD", re.sub("[\u2010-\u2015\u2212]", "-", text))
    return "".join(char for char in text if not unicodedata.combining(char))


def _whole_words(pattern: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{pattern})(?!\w)", flags)


def _any_of(words: Iterable[str]) -> re.Pattern[str]:
    """Cualquiera de esos textos. Gana el más largo: «bitcoin cash» no es bitcoin."""
    return _whole_words("|".join(map(re.escape, sorted(words, key=len, reverse=True))))


def _words_pattern(words: str) -> str:
    words = words.strip()
    # Un término vacío coincidiría con todo, y uno con «~» suelto, con nada
    if not words or "~" in words:
        raise ValueError("Hay un término vacío o con un «~» mal escrito en las listas de noticias")
    return re.escape(words).replace(r"\*", r"\w*")


def _term_pattern(term: str) -> str:
    near = re.fullmatch(r"([^~]+) ~(\d+) ([^~]+)", term.strip())
    if not near:
        return _words_pattern(term)
    a, b = ("(?:" + "|".join(map(_words_pattern, side.split("/"))) + ")" for side in near.group(1, 3))
    gap = rf"(?:\W+\w+){{0,{near[2]}}}\W+"
    return f"{a}{gap}{b}|{b}{gap}{a}"


def _compile_terms(terms: str, flags: int = 0) -> re.Pattern[str]:
    return _whole_words("|".join(map(_term_pattern, terms.split("|"))), flags)


class Coin(NamedTuple):
    key: str
    tickers: list[str]
    names: list[str]  # Con «*» al final si también es una palabra corriente


def _parse_coin(line: str) -> Coin:
    key, tickers, names = (part.strip() for part in line.split("|"))
    return Coin(key, tickers.split(), [name.strip() for name in names.split(",")])


class CoinFinder:
    """Reconoce monedas en un titular. No comprueba que el titular trate de criptomonedas."""

    def __init__(self, coins: Iterable[Coin], acronyms: set[str], verbs: re.Pattern[str]):
        self._tickers: dict[str, set[str]] = {}
        self._names: dict[str, set[str]] = {}
        self._common_names: set[str] = set()
        for coin in coins:
            for ticker in coin.tickers:
                if len(ticker) > 1 and ticker not in acronyms:
                    self._tickers.setdefault(ticker, set()).add(coin.key)
            for name in coin.names:
                self._names.setdefault(name.rstrip("*"), set()).add(coin.key)
                if name.endswith("*"):
                    self._common_names.add(name.rstrip("*"))
        self._ticker_pattern = _any_of(self._tickers)
        self._name_pattern = _any_of(self._names)
        self._verb_follows = re.compile(rf" (?:se )?{verbs.pattern}")

    def find(self, cased: str) -> set[str]:
        """Claves de las monedas citadas en un titular ya sin acentos, con sus mayúsculas."""
        found: set[str] = set()
        if cased != cased.upper():
            for match in self._ticker_pattern.finditer(cased):
                found |= self._tickers[match[0]]
        for match in self._name_pattern.finditer(cased.lower()):
            if match[0] not in self._common_names or self._is_coin(cased, match.start(), match.end()):
                found |= self._names[match[0]]
        return found

    def _is_coin(self, cased: str, start: int, end: int) -> bool:
        """Si una palabra corriente se usa como nombre de una moneda. Ante la duda, no."""
        text = cased.lower()
        if COIN_SUFFIX.match(text, end):
            return True
        if not cased[start].isupper():
            return False
        before = cased[:start].rstrip()
        # Al abrir frase, la mayúscula no dice nada
        opens_sentence = not before or before[-1] in ":.?!¿¡\"“«'‘"
        return not opens_sentence or bool(self._verb_follows.match(text, end))


class Portfolio(NamedTuple):
    symbols: dict[str, str]  # Clave de la moneda → símbolo que se muestra
    has_skins: bool
    finder: CoinFinder


class Verdict(NamedTuple):
    event: str
    base: int
    reasons: list[str]
    cs2: dict[str, str] = {}  # Objeto de CS2 que cambia → texto que lo dice, por orden de importancia


class Candidate(NamedTuple):
    item: NewsItem
    source: Source
    verdict: Verdict
    score: int


class Rules:
    def __init__(self, terms: str = TERMS, coins: str = COINS) -> None:
        lists = dict(line.split(": ", 1) for line in re.sub(r"\n +", " ", terms).strip().splitlines())
        self._acronyms = set(lists.pop("SIGLAS").split())
        # BORRAR se aplica antes de pasar a minúsculas
        self.terms = {
            name: _compile_terms(value, re.IGNORECASE if name == "BORRAR" else 0) for name, value in lists.items()
        }
        self._cs2_names = {name: _compile_terms(value) for name, value in CS2_NAMES.items()}

        self._coins = {coin.key: coin for coin in map(_parse_coin, coins.strip().splitlines())}
        self._key_by_ticker = {ticker: coin.key for coin in self._coins.values() for ticker in coin.tickers}
        self._distinctive_names = _any_of(
            name for coin in self._coins.values() for name in coin.names if not name.endswith("*"))

    def portfolio(self, coins: Iterable[tuple[str, str]], stablecoins: Iterable[str], has_skins: bool) -> Portfolio:
        """`coins` son pares (clave de CoinGecko, símbolo); `stablecoins`, solo símbolos."""
        symbols: dict[str, str] = {}
        for key, symbol in coins:
            symbols.setdefault(key, symbol.strip().upper())
        for symbol in (stablecoin.strip().upper() for stablecoin in stablecoins):
            symbols.setdefault(self._key_by_ticker.get(symbol, symbol.lower()), symbol)

        unlisted = [_unlisted_coin(key, symbol) for key, symbol in symbols.items() if key not in self._coins]
        finder = CoinFinder([*self._coins.values(), *unlisted], self._acronyms, self.terms["VERBOS"])
        return Portfolio(symbols, has_skins, finder)

    def judge(self, item: NewsItem, source: Source, portfolio: Portfolio) -> Verdict | None:
        """De qué trata la noticia, sus puntos sin contar la antigüedad y los motivos. None si no es relevante."""
        cased = self._normalize(item.title)
        text = cased.lower()

        def has(name: str) -> bool:
            return bool(self.terms[name].search(text))

        # En los archivos del juego, un «token» es una moneda de CS2
        names_crypto = not source.is_github and (has("CRIPTO") or bool(self._distinctive_names.search(text)))
        is_crypto = names_crypto or source.category == "cripto"
        coins = portfolio.finder.find(cased) if is_crypto else set()
        owned = coins & portfolio.symbols.keys()
        cs2 = self._find_cs2_changes(item, source, text)
        names_index = self.terms["INDICES"].search(LISTED_IN.sub(" ", text))

        happened = {
            "seguridad": has("SEGURIDAD") and (is_crypto or has("BANCA")),
            "macro": has("MACRO"),
            "brusco": has("BRUSCO") and (names_index or coins & (MAJOR_COINS | MAJOR_STABLECOINS) or owned),
            "regulacion": has("REGULACION_GENERAL") or has("REGULACION") and (
                is_crypto or has("BANCA") or has("INVERSION") or has("COMERCIO")),
            "cs2": bool(cs2),
            "geopolitica": has("GEOPOLITICA") and (has("ECONOMICO") or names_crypto),
            "mercado": (
                has("MERCADO") and (has("INDICES") or coins & MAJOR_COINS or owned)
                or has("BRUSCO") and (has("INDICES") or coins)
                or ETF.search(text) and has("ETF_CAMBIO")
            ),
            "tecnologia": has("TECNOLOGIA") and is_crypto,
        }
        if source.is_github:
            happened = {"cs2": bool(cs2)}
        event = max((name for name in EVENTS if happened.get(name)), key=lambda name: EVENTS[name].points, default=None)
        if event is None:
            return None

        base = EVENTS[event].points
        reasons = [_describe_cs2(cs2) if event == "cs2" else EVENTS[event].text]
        owned_reasons = []
        if owned:
            owned_reasons.append(_describe_owned([s for key, s in portfolio.symbols.items() if key in owned]))
        if event == "cs2" and portfolio.has_skins:
            owned_reasons.append("Tienes skins de CS2")
        if owned_reasons:
            base += OWNED_POINTS
            reasons += owned_reasons
        if source.official:
            base += OFFICIAL_POINTS
            reasons.append("Fuente oficial")
        if source.is_github:
            reasons.append("Visto en los archivos del juego")
        if penalty := self._penalty(item, text):
            base -= penalty
            reasons.append(PENALTIES[penalty])
        return Verdict(event, base, reasons, cs2)

    def _normalize(self, text: str) -> str:
        return " ".join(self.terms["BORRAR"].sub(" ", _fold(text)).split())

    def _find_cs2_changes(self, item: NewsItem, source: Source, title: str) -> dict[str, str]:
        """
        Objetos de CS2 cuya oferta, precio o reglas cambian y el texto que lo dice. El objeto y el cambio deben
        estar en la misma frase: «caja» también es un elemento de los mapas y casi todas las notas dicen «nuevo».
        """
        texts, language, end = [item.title], "CS2", SENTENCE_END
        if source.is_github:
            texts += item.body.splitlines()
            language, end = "ARCHIVOS", DETAIL_END
        elif source.id == "steam_cs2":
            texts += map(clean_text, BLOCK_TAG.split(item.body))
        elif not CS2_TITLE.search(title):
            return {}
        objects, changes, unrelated = (self.terms[f"{language}_{name}"] for name in ("OBJETO", "CAMBIO", "AJENO"))

        found: dict[str, str] = {}
        for text in texts:
            start = 0
            for part in end.split(text):
                sentence = self._normalize(part).lower()
                if objects.search(sentence) and changes.search(sentence) and not unrelated.search(sentence):
                    # Un texto que se vaya a recortar empieza en la frase, para que el recorte no la quite
                    shown = text if len(text) <= MAX_FINDING_LENGTH else text[start:].strip()
                    for name, pattern in self._cs2_names.items():
                        if pattern.search(sentence):
                            found.setdefault(name, shown)
                start += len(part) + 1
        return {name: found[name] for name in self._cs2_names if name in found}

    def _penalty(self, item: NewsItem, text: str) -> int:
        """Puntos que se restan: solo el mayor de los que correspondan."""
        title = item.title.lower()
        penalties = [PENALTY_TAGS.get(_fold(tag).lower(), 0) for tag in item.tags]
        # Con acento: «Como se esperaba, …» no es una guía
        if self.terms["RESTA_30"].search(text) or title.startswith("cómo ") or NUMBERED_LIST.search(text):
            penalties.append(30)
        if self.terms["RESTA_25"].search(text) or title.startswith("¿") or title.endswith("?"):
            penalties.append(25)
        if self.terms["RESTA_10"].search(text) or QUOTED_PERSON.search(title):
            penalties.append(10)
        return max(penalties, default=0)


def _unlisted_coin(key: str, symbol: str) -> Coin:
    """Una moneda fuera de la tabla: su nombre sale de la clave, «dos-palabras-2» → «dos palabras»."""
    name = re.sub(r"-\d+$", "", key.lower()).replace("-", " ").strip()
    return Coin(key, [symbol], [name] if name and name != symbol.lower() else [])


def _describe_owned(symbols: list[str]) -> str:
    symbols = list(dict.fromkeys(symbols))  # Una moneda puede estar con dos claves
    text = "En tu cartera: " + ", ".join(symbols[:MAX_NAMES_IN_REASON])
    rest = len(symbols) - MAX_NAMES_IN_REASON
    return f"{text} y {rest} más" if rest > 0 else text


def _describe_cs2(objects: Iterable[str]) -> str:
    return EVENTS["cs2"].text + ": " + ", ".join(list(objects)[:MAX_NAMES_IN_REASON])


# Las listas se compilan una sola vez, al importar
RULES = Rules()


def score(base: int, published_at: datetime, now: datetime) -> int:
    """Puntos según la antigüedad, con 0,5 redondeado hacia arriba."""
    hours = max(0, (now - published_at).total_seconds() / 3600)
    return max(0, math.floor(base * 2 ** (-hours / HALF_LIFE_HOURS) + 0.5))


def keep_unannounced(candidates: list[Candidate]) -> list[Candidate]:
    """
    De los archivos del juego, solo los objetos que no menciona la nota de Valve de esa misma versión, con la
    frase que lo cuenta como titular. Si la nota ya los menciona todos, no se destacan.
    """
    kept = []
    for candidate in candidates:
        item, source, verdict, _ = candidate
        if source.is_github:
            announced = {
                name for note in candidates
                if note.source.id == "steam_cs2" and abs(note.item.published_at - item.published_at) < SAME_RELEASE
                for name in note.verdict.cs2
            }
            if "pegatinas" in announced:
                announced.add("cápsulas")
            cs2 = {name: text for name, text in verdict.cs2.items() if name not in announced}
            if not cs2:
                continue
            candidate = candidate._replace(
                item=item.model_copy(update={"title": shorten(next(iter(cs2.values())), MAX_FINDING_LENGTH)}),
                verdict=verdict._replace(reasons=[_describe_cs2(cs2), *verdict.reasons[1:]], cs2=cs2))
        kept.append(candidate)
    return kept


def pick_featured(candidates: list[Candidate]) -> list[tuple[str, Candidate]]:
    """
    Nivel y noticia de las que se muestran aparte, ya ordenadas. Los cupos evitan que una fuente o un tema
    ocupen todo; la que no cabe en un nivel pasa al siguiente.
    """
    pending = sorted(candidates, key=lambda c: (-c.score, -c.item.published_at.timestamp(), c.item.id))
    featured: list[tuple[str, Candidate]] = []
    for level in LEVELS:
        sources, kinds, left = Counter(), Counter(), []
        for candidate in pending:
            source, kind = candidate.source.id, EVENTS[candidate.verdict.event].kind
            if (candidate.score >= level.min_score and sources.total() < level.max_items
                    and sources[source] < level.max_per_source and kinds[kind] < level.max_per_kind):
                sources[source] += 1
                kinds[kind] += 1
                featured.append((level.name, candidate))
            else:
                left.append(candidate)
        pending = left
    return featured
