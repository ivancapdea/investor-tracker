"""
Demostración: la aplicación real con una cartera, unos precios y unas noticias inventados.

    venv\\Scripts\\python demo.py

No sale a la red ni toca los datos del usuario: la base, la caché y las copias van a una carpeta temporal
que se borra al cerrar. Los precios y las noticias se sustituyen aquí, sin cambiar nada en la aplicación.
"""
import math
import os
import random
import signal
import socket
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import NamedTuple

signal.signal(signal.SIGINT, lambda *args: sys.exit())  # Ctrl+C cierra sin traza, también al arrancar

# Antes de importar la aplicación, que lee estas variables al cargarse
TEMP = tempfile.TemporaryDirectory(prefix="investor_demo_", ignore_cleanup_errors=True)
os.environ["INVESTOR_DB_PATH"] = str(Path(TEMP.name) / "demo.db")
os.environ["PYTHON_DOTENV_DISABLED"] = "1"  # sin las claves de .env
for variable in ("APP_ACCESS_TOKEN", "CSFLOAT_API_KEY", "STEAMWEBAPI_KEY", "DISABLED_SOURCES", "BACKUP_COPY_DIR"):
    os.environ.pop(variable, None)

try:
    import uvicorn

    import database
    import main
    import proveedores
    import routers.alerts
    from casos_de_uso.traspasos import move
    from database import (
        DEFAULT_PORTFOLIO, AlertEvent, AppSetting, PortfolioSnapshot, PriceAlert, PriceHistory, StablecoinBalance, write_session,
    )
    from dominio.decimales import exact
    from dominio.libro import Movement
    from proveedores.cliente import Price, Reply
    from proveedores.coingecko import CoinPrice
    from schemas import NuevoTraspaso
    from services import alerts, ledger, news, news_feeds, portfolio_service, price_series, skin_prices
    from services.news_feeds import Source
except ImportError as e:
    sys.exit(f"Falta una dependencia ({e.name}). Ejecuta instalar.bat y vuelve a intentarlo.")

PORT = 8010
DAYS = 120
STARTED = datetime.now(timezone.utc).replace(microsecond=0)
FX_RATE = 0.8573  # USD -> EUR, igual todos los días

# ---------------------------------------------------------------- precios inventados

# ID de CoinGecko: (símbolo, precio en EUR del primer día y de hoy)
COINS = {
    "solana": ("SOL", 112.43, 138.62),
    "cardano": ("ADA", 0.5124, 0.4371),
    "litecoin": ("LTC", 71.36, 83.94),
    "dogecoin": ("DOGE", 0.14812, 0.17135),
    "uniswap": ("UNI", 5.842, 6.718),
    "aave": ("AAVE", 171.27, 157.83),
    "algorand": ("ALGO", 0.15836, 0.18092),
    "tezos": ("XTZ", 0.6127, 0.5238),
}
# Nombre completo en el mercado de Steam: igual que las criptomonedas, con el desgaste en lugar del símbolo
SKINS = {
    "AK-47 | Redline (Field-Tested)": ("Field-Tested", 27.90, 33.42),
    "AWP | Asiimov (Field-Tested)": ("Field-Tested", 118.45, 131.26),
    "M4A4 | Neo-Noir (Minimal Wear)": ("Minimal Wear", 29.64, 25.31),
    "Desert Eagle | Printstream (Field-Tested)": ("Field-Tested", 38.72, 44.87),
    "Glock-18 | Water Elemental (Minimal Wear)": ("Minimal Wear", 7.85, 9.63),
    "USP-S | Kill Confirmed (Minimal Wear)": ("Minimal Wear", 47.18, 52.94),
    "Karambit | Doppler (Factory New)": ("Factory New", 968.35, 1074.52),
    "Revolution Case": (None, 0.74, 1.18),
}


def make_prices(key: str, first: float, last: float) -> list[float]:
    """Precio en EUR de cada día, hasta hoy. La semilla sale de la clave: siempre es la misma serie."""
    is_coin = key in COINS
    # Una parte del movimiento es común a todo su mercado
    own, market = random.Random(key), random.Random("crypto" if is_coin else "skin")
    walk = [0.0]
    for _ in range(DAYS - 1):
        walk.append(walk[-1] + (0.03 if is_coin else 0.013) * (0.6 * market.gauss() + 0.8 * own.gauss()))
    trend = (math.log(last / first) - walk[-1]) / (DAYS - 1)
    prices = [first * math.exp(step + trend * i) for i, step in enumerate(walk)]
    return [float(f"{p:.5g}") if is_coin else round(p, 2) for p in prices]


PRICES = {key: make_prices(key, first, last) for key, (_, first, last) in (COINS | SKINS).items()}


def day_of(index: int) -> datetime:
    """Mediodía del día que ocupa esa posición en las series, en UTC y sin zona, como en la base de datos."""
    return datetime.combine(STARTED.date(), datetime.min.time()) + timedelta(days=index - DAYS + 1, hours=12)


def change(key: str, days: int) -> float:
    return (PRICES[key][-1] / PRICES[key][-1 - days] - 1) * 100


def steam_price(price: float) -> float:
    return round(price * 1.27, 2)


# ---------------------------------------------------------------- cartera inventada


class Lot(NamedTuple):
    """Una compra al precio de su día. Si se vendió, fue entera y también al precio del día."""
    key: str
    day: int  # posición en la serie de precios
    amount: float
    fee: float = 0.0
    sold_day: int = DAYS

    @property
    def cost(self) -> float:
        return PRICES[self.key][self.day] * self.amount + self.fee

    @property
    def pnl(self) -> float:
        return round(PRICES[self.key][self.sold_day] * self.amount - self.cost, 2)


# Sin operaciones hoy ni ayer: así la variación del día es solo la de los precios
LOTS = [
    Lot("cardano", 0, 905.4, 0.74),
    Lot("litecoin", 0, 5.48, 0.63),
    Lot("tezos", 0, 562.8, 0.55, sold_day=74),
    Lot("Karambit | Doppler (Factory New)", 0, 1),
    Lot("AWP | Asiimov (Field-Tested)", 0, 2),
    Lot("USP-S | Kill Confirmed (Minimal Wear)", 3, 1, sold_day=92),
    Lot("solana", 6, 4.18, 0.79),
    Lot("AK-47 | Redline (Field-Tested)", 9, 2),
    Lot("algorand", 12, 2385, 0.61),
    Lot("Revolution Case", 16, 150),
    Lot("dogecoin", 21, 2910, 0.68),
    Lot("M4A4 | Neo-Noir (Minimal Wear)", 27, 2),
    Lot("litecoin", 33, 3.15, 0.37, sold_day=94),
    Lot("uniswap", 38, 67.6, 0.64),
    Lot("solana", 47, 3.07, 0.58),
    Lot("Desert Eagle | Printstream (Field-Tested)", 52, 2),
    Lot("aave", 58, 2.13, 0.52),
    Lot("AK-47 | Redline (Field-Tested)", 63, 3),
    Lot("Glock-18 | Water Elemental (Minimal Wear)", 70, 4),
    Lot("solana", 88, 5.36, 1.08),
]
# Dónde se compró cada criptomoneda. La que falta está sin ubicar
PLACES = {
    "solana": "KuCoin", "uniswap": "KuCoin", "algorand": "KuCoin", "tezos": "KuCoin",
    "litecoin": "Kraken", "dogecoin": "Kraken", "aave": "Kraken",
}


class Move(NamedTuple):
    """Un traspaso entre cuentas propias."""
    key: str
    day: int
    sent: float
    fee: float
    origin: str
    destination: str


MOVES = [Move("uniswap", 61, 67.6, 0.12, "KuCoin", "Ledger"), Move("solana", 90, 9, 0.01, "KuCoin", "Ledger")]
STABLECOINS = {"USDC": (486.35, "KuCoin"), "EURC": (312.80, "Kraken")}
# (tipo, día, cantidad, moneda, origen o destino, nota). Pagan las compras de criptomonedas; las skins se pagan aparte
CASH = [
    ("deposit", -400, 1500, "EUR", "bank", None),
    ("deposit", -260, 1650, "EUR", "bank", None),
    ("deposit", -45, 700, "USDC", "own_wallet", "Traspaso desde un monedero antiguo"),
    ("deposit", 44, 1600, "EUR", "bank", None),
    ("withdrawal", 96, 520, "EUR", "bank", "Parte de lo cobrado en dos ventas"),
]


def movements(lot: Lot) -> list[Movement]:
    """La compra y, si se vendió, su venta."""
    label, purchase_id = (COINS | SKINS)[lot.key][0], ledger.new_id()

    def movement(kind: str, movement_id: str, day: int, **values) -> Movement:
        if lot.key in COINS:
            values |= dict(asset_type="crypto", currency="USD", unit_price=exact(PRICES[lot.key][day] / FX_RATE),
                           fx_rate=exact(FX_RATE), fx_source="historical")
        else:
            values |= dict(asset_type="skin", currency="EUR", unit_price=exact(PRICES[lot.key][day]))
        return Movement(id=movement_id, kind=kind, lot_id=purchase_id, recorded_at=day_of(day), operation_on=f"{day_of(day):%Y-%m-%d}",
                        quantity=exact(lot.amount), **values)

    name = {"coin_id": lot.key, "symbol": label} if lot.key in COINS else {
        "market_hash_name": lot.key.removesuffix(f" ({label})"), "wear": label}
    purchase = movement("purchase", purchase_id, lot.day, fee_eur=exact(lot.fee), location=PLACES.get(lot.key), **name)
    return [purchase] if lot.sold_day == DAYS else [purchase, movement("sale", ledger.new_id(), lot.sold_day)]


def cash_movement(kind: str, day: int, amount: float, symbol: str, counterparty: str, note: str | None) -> Movement:
    new_id = ledger.new_id()
    in_usd = dict(currency="USD", fx_rate=exact(FX_RATE), fx_source="historical") if symbol != "EUR" else dict(currency="EUR")
    return Movement(id=new_id, kind=kind, lot_id=new_id, recorded_at=day_of(day), operation_on=f"{day_of(day):%Y-%m-%d}", asset_type="cash",
                    symbol=symbol, quantity=exact(amount), unit_price=exact(1), counterparty=counterparty, location="Kraken",
                    note=note, **in_usd)


def snapshot(index: int) -> PortfolioSnapshot:
    """Valor de la cartera ese día, sumado como en compute_portfolio_metrics."""
    held = [lot for lot in LOTS if lot.day <= index < lot.sold_day]
    stable = sum(round(amount * (FX_RATE if symbol == "USDC" else 1), 2) for symbol, (amount, _) in STABLECOINS.items())
    crypto = stable + sum(PRICES[lot.key][index] * lot.amount for lot in held if lot.key in COINS)
    crypto -= sum(PRICES[m.key][index] * m.fee for m in MOVES if m.day <= index)
    skins = sum(PRICES[lot.key][index] * lot.amount for lot in held if lot.key in SKINS)
    total, intraday = crypto + skins, random.Random(index)
    return PortfolioSnapshot(
        date=f"{day_of(index):%Y-%m-%d}", total_value_eur=round(total, 2),
        min_value_eur=round(total * (1 - intraday.uniform(0.001, 0.012)), 2),
        max_value_eur=round(total * (1 + intraday.uniform(0.001, 0.012)), 2),
        crypto_value_eur=round(crypto, 2), skins_value_eur=round(skins, 2),
        total_invested_eur=round(stable + sum(lot.cost for lot in held), 2),
        realized_pnl_eur=round(sum(lot.pnl for lot in LOTS if lot.sold_day <= index), 2),
    )


def price_history(key: str, index: int) -> PriceHistory:
    price = PRICES[key][index]
    if key in COINS:
        extra = {"asset_type": "crypto", "source": "coingecko", "price_usd": price / FX_RATE}
    else:
        extra = {"asset_type": "skin", "source": "csfloat", "steam_price_eur": steam_price(price)}
    return PriceHistory(asset_key=key, day=f"{day_of(index):%Y-%m-%d}", price_eur=price, **extra)


def fill_database() -> None:
    database.init_db()
    knife, sol = "Karambit | Doppler (Factory New)", PRICES["solana"]
    reached = next(i for i in range(105, DAYS) if sol[i] >= 150)
    with write_session(DEFAULT_PORTFOLIO) as session:
        session.add(AppSetting(key="usd_eur_rate", value=str(FX_RATE), updated_at=STARTED.replace(tzinfo=None)))
        session.add_all(StablecoinBalance(symbol=symbol, amount=amount, location=place) for symbol, (amount, place) in STABLECOINS.items())
        for lot in LOTS:
            ledger.record(session, *movements(lot))
        for moved in CASH:
            ledger.record(session, cash_movement(*moved))
        session.add_all(price_history(key, i) for key in PRICES for i in range(DAYS))
        session.add_all(snapshot(i) for i in range(DAYS))
        session.add_all([
            PriceAlert(asset_type="crypto", asset_key="solana", asset_name="SOL", direction="up", target_eur=160),
            PriceAlert(asset_type="skin", asset_key=knife, asset_name=knife, direction="down", target_eur=980),
            AlertEvent(kind="target", asset_type="crypto", asset_key="solana", asset_name="SOL", direction="up",
                       price_eur=sol[reached], target_eur=150, created_at=day_of(reached)),
        ])
    # Los precios actuales los guarda la propia aplicación, ya con las funciones de replace_network
    portfolio_service.refresh_crypto_prices(force=True)
    portfolio_service.refresh_skin_prices(force=True)
    for m in MOVES:
        move(DEFAULT_PORTFOLIO, NuevoTraspaso(asset_type="crypto", asset_key=m.key, sent=m.sent, received=round(m.sent - m.fee, 8),
                                              origin=m.origin, destination=m.destination, day=f"{day_of(m.day):%Y-%m-%d}"))


# ---------------------------------------------------------------- noticias inventadas

# La aplicación solo lee el texto de las notas del canal steam_cs2
SOURCES = tuple(
    Source(key, name, category, "es", official, f"https://example.com/{key}") for key, name, category, official in (
        ("cripto", "Cripto de Ejemplo", "cripto", False),
        ("cadena", "Boletín Cadena Ficticia", "cripto", False),
        ("economia", "Economía de Ejemplo", "economia", False),
        ("banco_central", "Banco Central Ficticio", "economia", True),
        ("bolsa", "Diario Bursátil Ficticio", "bolsa", False),
        ("steam_cs2", "Notas de CS2 de Ejemplo", "cs2", False),
    )
)
# (canal, horas de antigüedad, titular, texto)
NEWS = [
    ("cripto", 2, "Solana sube tras una actualización que abarata las comisiones de la red", ""),
    ("cripto", 11, "Una plataforma suspende las retiradas de criptomonedas por un robo de claves", ""),
    ("cripto", 46, "El mercado de criptomonedas cierra la semana con pocos cambios", ""),
    ("cadena", 5, "Una nueva norma obligará a las plataformas de criptomonedas a detallar sus comisiones", ""),
    ("cadena", 19, "Litecoin y Dogecoin reducen el tiempo medio de confirmación", ""),
    ("cadena", 38, "Cómo guardar la frase de recuperación de una cartera", ""),
    ("economia", 4, "La inflación baja dos décimas y se sitúa en el 2,3 %", ""),
    ("economia", 34, "El paro desciende por tercer mes consecutivo", ""),
    ("banco_central", 44, "El banco central mantiene los tipos de interés sin cambios", ""),
    ("bolsa", 7, "El crudo se encarece por el bloqueo de una ruta marítima", ""),
    ("bolsa", 14, "Las bolsas europeas cierran con ligeras subidas", ""),
    ("bolsa", 36, "Las empresas medianas aumentan su inversión en maquinaria", ""),
    ("steam_cs2", 9, "Actualización de Counter-Strike 2", "La nueva caja ya está disponible en la armería."),
    ("steam_cs2", 60, "Counter-Strike 2: cambios en los intercambios",
     "El periodo de espera de los intercambios se reduce a cinco días."),
]


def fake_http_get(url: str, headers: dict, timeout: float) -> news_feeds.Reply:
    items = "".join(
        f"<item><title>{title}</title><link>{url}/{n}</link><description>{text}</description>"
        f"<pubDate>{format_datetime(STARTED - timedelta(hours=hours))}</pubDate></item>"
        for n, (key, hours, title, text) in enumerate(NEWS, 1) if url.endswith(f"/{key}")
    )
    return news_feeds.Reply(200, {}, f"<rss version='2.0'><channel>{items}</channel></rss>".encode())


# ---------------------------------------------------------------- arranque


def fake_crypto_prices(ids: list[str]) -> dict[str, CoinPrice]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return {
        key: CoinPrice(Price(PRICES[key][-1] / FX_RATE, "USD", "demo", now), Price(PRICES[key][-1], "EUR", "demo", now), change(key, 1))
        for key in COINS if key in ids
    }


def fake_skin_prices(names: list[str], known: dict, usd_to_eur: float) -> dict[str, dict]:
    return {
        key: {"precio_csfloat": PRICES[key][-1], "precio_steam": steam_price(PRICES[key][-1]), "precio_skinport": None,
              "external_prices": {}, "pending": {}, "dates": {}, "fresh": True}
        for key in SKINS if key in names
    }


def fake_notification(title: str, body: str) -> bool:
    print(f"[Demo] Aquí se mostraría una notificación de Windows: {title}")
    return True


def replace_network() -> None:
    """Sustituye lo que usa la red o las notificaciones, en cada módulo que lo llama."""
    sources = proveedores.current
    sources.http.get = lambda *args, **kwargs: Reply(0)
    sources.frankfurter.latest = lambda: Price(FX_RATE, "EUR", "demo", datetime.now(timezone.utc).replace(tzinfo=None))
    sources.frankfurter.daily = lambda period: {period.partition("..")[0]: FX_RATE}
    sources.coingecko.prices = fake_crypto_prices
    sources.coingecko.long_changes = lambda ids: {key: {"7d": change(key, 7), "30d": change(key, 30)} for key in ids}
    skin_prices.unified_prices = fake_skin_prices
    alerts.notify_windows = routers.alerts.notify_windows = fake_notification
    news.SOURCES = SOURCES
    news_feeds.http_get = fake_http_get


def run() -> None:
    folder = Path(TEMP.name).resolve()
    for path in (database.DB_PATH, database.BACKUP_DIR, price_series.CACHE_DIR, news.CACHE_PATH):
        if folder not in Path(path).resolve().parents:
            sys.exit(f"La demo no se ha iniciado: {path} está fuera de su carpeta temporal.")
    if not (Path(main.FRONTEND_DIST_DIR) / "index.html").is_file():
        sys.exit("Falta la página compilada (frontend/dist). Ejecuta instalar.bat y vuelve a intentarlo.")
    try:
        # Windows deja abrir 127.0.0.1 aunque otro programa use el puerto en 0.0.0.0: hay que comprobarlo antes
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(("0.0.0.0", PORT))
        listener = socket.create_server(("127.0.0.1", PORT))
    except OSError as e:
        sys.exit(f"El puerto {PORT} no está disponible (error {e.errno}). Cierra el programa que lo usa.")

    replace_network()
    try:
        fill_database()
        news.start_refresh()
        while news.is_refreshing():
            time.sleep(0.01)
        print(f"\nDemo de Investment Tracker en http://localhost:{PORT}")
        print("La cartera, los precios y las noticias son inventados. No usa tu cartera ni sale a la red.")
        print("Lo que cambies se pierde al cerrarla. Para cerrarla, pulsa Ctrl+C.\n", flush=True)
        uvicorn.Server(uvicorn.Config(main.app, log_level="warning")).run(sockets=[listener])
    finally:
        database.engine.dispose()  # Windows no borra un archivo abierto
        TEMP.cleanup()


if __name__ == "__main__":
    run()
