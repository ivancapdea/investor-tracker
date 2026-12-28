import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Boolean, create_engine, Column, Integer, String, Float, Text, DateTime, TypeDecorator, event, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

from dominio.compras import CONDITIONS
from dominio.decimales import as_text, exact
from registro import log

# Ruta absoluta: la base usada no depende de la carpeta desde la que se arranque la app.
# INVESTOR_DB_PATH permite apuntar a otra base (por ejemplo, en los tests).
DB_PATH = Path(os.getenv("INVESTOR_DB_PATH") or Path(__file__).resolve().parent / "inversiones.db")
BACKUP_DIR = DB_PATH.parent / "backups"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migraciones"
# Copias diarias que se conservan. Las hechas antes de migrar, importar o restaurar no se borran
DAILY_BACKUPS_KEPT = 30
_DAILY_BACKUP_NAME = re.compile(r"inversiones_(\d{8}_\d{6})_\d{6}_diaria\.db")

# hide_parameters: el texto de un error no incluye los datos que se iban a guardar
engine = create_engine(
    f"sqlite:///{DB_PATH.as_posix()}", echo=False, hide_parameters=True, connect_args={"timeout": 30}
)
Base = declarative_base()


class Exact(TypeDecorator):
    """Decimal guardado como texto: SQLite no tiene un tipo decimal y su FLOAT no representa bien 0,1."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else as_text(exact(value))

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(value)


def _new_version() -> str:
    return uuid4().hex


class Versioned:
    """
    Registro que el usuario puede cambiar. La versión se renueva sola al cambiar un campo de USER_FIELDS, así que
    una página cargada antes ya no puede modificarlo. No es un contador: SQLite reutiliza los ID.
    """

    USER_FIELDS: tuple[str, ...] = ()
    version = Column(String, default=_new_version)


@event.listens_for(Versioned, "before_update", propagate=True)
def _renew_version(mapper, connection, record):
    fields = inspect(record).attrs
    if any(fields[name].history.has_changes() for name in record.USER_FIELDS):
        record.version = _new_version()


@event.listens_for(Base, "attribute_instrument", propagate=True)
def _exact_on_set(model, name, attribute):
    """Un importe es Decimal desde que se asigna, aunque llegue como float de un mercado o como texto de una copia."""
    column = model.__table__.columns.get(name) if hasattr(model, "__table__") else None
    if column is not None and isinstance(column.type, Exact):
        event.listen(attribute, "set", lambda row, value, old, initiator: None if value is None else exact(value), retval=True)


SessionLocal = sessionmaker(bind=engine)


@contextmanager
def write_session():
    """
    Sesión que bloquea las demás escrituras antes de leer: lo leído sigue siendo cierto al guardar.
    Dentro no se consulta la red ni se llama a get_usd_to_eur_rate, que confirma la sesión que recibe.
    """
    with SessionLocal.begin() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        yield session


class CryptoInvestment(Versioned, Base):
    __tablename__ = 'crypto_investments'
    USER_FIELDS = (*CONDITIONS["crypto"], "amount", "fee_eur")
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    coin_id = Column(String, nullable=False) # ej: 'bitcoin', 'ethereum'
    symbol = Column(String, nullable=False)  # ej: 'BTC', 'ETH'
    amount = Column(Exact, nullable=False)
    buy_price = Column(Exact, nullable=False)  # precio unitario en USD
    # Precio unitario pagado si la compra se registró en EUR: no depende del cambio ni de la fecha
    paid_price_eur = Column(Exact, nullable=True)
    # Cambio USD->EUR del día de la compra: fija el coste en EUR para que no varíe con el dólar
    buy_fx_rate = Column(Exact, nullable=True)
    # True si el cambio no corresponde a una fecha de compra conocida
    buy_fx_estimated = Column(Boolean, nullable=True)
    buy_date = Column(String, nullable=True)   # 'YYYY-MM-DD'
    fee_eur = Column(Exact, nullable=True)     # comisión total de compra en EUR
    # Une la compra a sus ventas, para deshacerlas. Vacío hasta la primera
    lot_uid = Column(String, nullable=True)
    # Columnas persistentes para almacenar las últimas cotizaciones válidas
    last_price_usd = Column(Exact, nullable=True)
    last_price_eur = Column(Exact, nullable=True)
    prices_updated_at = Column(DateTime, nullable=True)
    # Variación del precio en EUR según CoinGecko, en %: {"1d": 1.2, "7d": -3.4, "30d": 5.6}
    price_changes_json = Column(Text, nullable=True)
    # ID resuelto y verificado de CoinGecko (ej: 'aster-2', 'verasity', 'sonic-3')
    coingecko_id = Column(String, nullable=True)

class SkinInvestment(Versioned, Base):
    __tablename__ = 'skin_investments'
    USER_FIELDS = (*CONDITIONS["skin"], "amount", "fee_eur")
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    market_hash_name = Column(String, nullable=False) # ej: 'AK-47 | Redline' o 'Revolution Case'
    wear = Column(String, nullable=True)              # ej: 'Field-Tested'
    float_value = Column(Float, nullable=True)        # ej: 0.154
    amount = Column(Integer, nullable=False, default=1)
    buy_price = Column(Exact, nullable=False)  # precio unitario en EUR
    buy_date = Column(String, nullable=True)   # 'YYYY-MM-DD'
    fee_eur = Column(Exact, nullable=True)     # comisión total de compra en EUR
    # Une la compra a sus ventas, para deshacerlas. Vacío hasta la primera
    lot_uid = Column(String, nullable=True)
    # Columnas persistentes para almacenar las últimas cotizaciones válidas
    last_csfloat_price = Column(Exact, nullable=True)
    last_steam_price = Column(Exact, nullable=True)
    last_skinport_price = Column(Exact, nullable=True)
    # Precios de marketplaces secundarios en formato JSON (ej: {"Skinport": 4.55, "Buff163": 4.20})
    external_prices_json = Column(Text, nullable=True)
    # Lecturas dudosas que aún no se usan: {mercado: {precio, momento de la primera}}
    pending_prices_json = Column(Text, nullable=True)
    # Última vez que respondió cada mercado, en UTC: {"csfloat": "2026-01-31T10:00:00", "Skinport": ...}
    price_dates_json = Column(Text, nullable=True)
    # Fecha y hora de la última actualización exitosa de precios
    prices_updated_at = Column(DateTime, nullable=True)

    @property
    def external_prices(self) -> dict[str, Decimal]:
        """Devuelve los precios de marketplaces secundarios como un diccionario."""
        if self.external_prices_json:
            try:
                data = json.loads(self.external_prices_json)
                if isinstance(data, dict):
                    excluded = {"steam", "steammarket", "steamcommunity", "csfloat", "float"}
                    return {
                        k: exact(v) for k, v in data.items()
                        if "extern" not in k.lower()
                        and k.lower().replace("-", "").replace("_", "").replace(".", "").replace(" ", "") not in excluded
                        and v is not None and v > 0
                    }
                return {}
            except Exception:
                return {}
        return {}

    @property
    def market_prices(self) -> dict[str, Decimal]:
        """Último precio en cada mercado: "csfloat", "steam" y los externos por su nombre."""
        prices = {"csfloat": self.last_csfloat_price, "steam": self.last_steam_price, **self.external_prices}
        if self.last_skinport_price:
            prices["Skinport"] = self.last_skinport_price
        return {market: price for market, price in prices.items() if price and price > 0}

    @property
    def price_dates(self) -> dict[str, datetime]:
        """Última vez que respondió cada mercado. Falta en los precios guardados antes de anotarla."""
        return {market: datetime.fromisoformat(day) for market, day in json.loads(self.price_dates_json or "{}").items()}

    @property
    def full_market_hash_name(self) -> str:
        """
        Devuelve el market_hash_name exacto concatenado con su desgaste si existe.
        Ejemplos:
          - 'AWP | Asiimov' con wear 'Field-Tested' -> 'AWP | Asiimov (Field-Tested)'
          - 'Revolution Case' sin wear -> 'Revolution Case'
        """
        name = self.market_hash_name.strip()
        if self.wear and self.wear.strip():
            w = self.wear.strip()
            # Evitar duplicar si el nombre ya incluye el desgaste
            has_wear_already = any(ext in name for ext in ["(Factory New)", "(Minimal Wear)", "(Field-Tested)", "(Well-Worn)", "(Battle-Scarred)"])
            if not has_wear_already:
                return f"{name} ({w})"
        return name

class StablecoinBalance(Versioned, Base):
    """Saldo de una moneda estable. No es una inversión: cuenta por su valor, sin ganancia ni pérdida."""
    __tablename__ = 'stablecoin_balances'
    USER_FIELDS = ("symbol", "amount", "location")

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String, nullable=False)    # ej: 'USDT', 'USDC'
    amount = Column(Exact, nullable=False)
    location = Column(String, nullable=True)   # dónde está guardada (ej: 'KuCoin')

class RealizedTrade(Base):
    __tablename__ = 'realized_trades'

    id = Column(Integer, primary_key=True, autoincrement=True)
    asset_type = Column(String, nullable=False) # 'crypto' o 'skin'
    asset_name = Column(String, nullable=False) # symbol (ej: 'BTC') o full_market_hash_name (ej: 'Revolution Case')
    detail = Column(String, nullable=True)      # coin_id en crypto o wear en skins
    amount_sold = Column(Exact, nullable=False)
    buy_price_eur = Column(Exact, nullable=False)  # coste unitario en EUR
    sell_price_eur = Column(Exact, nullable=False) # precio unitario de venta en EUR
    pnl_eur = Column(Exact, nullable=False)        # beneficio o pérdida neta en EUR
    pnl_percentage = Column(Exact, nullable=False)
    sold_at = Column(DateTime, default=datetime.utcnow)
    buy_date = Column(String, nullable=True)       # 'YYYY-MM-DD'
    fees_eur = Column(Exact, nullable=True)        # comisiones de compra y venta ya descontadas del PnL
    # Lo que la venta quitó de la compra y las condiciones de esta. Vacío: no se puede deshacer
    undo_json = Column(Text, nullable=True)

class AppSetting(Base):
    __tablename__ = 'app_settings'

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow)


class PortfolioSnapshot(Base):
    __tablename__ = 'portfolio_snapshots'

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(String, unique=True, index=True, nullable=False)  # formato ISO 'YYYY-MM-DD'
    total_value_eur = Column(Exact, nullable=False)                 # valoración bruta total en EUR
    min_value_eur = Column(Exact, nullable=True)                    # mínimo intradía en EUR
    max_value_eur = Column(Exact, nullable=True)                    # máximo intradía en EUR
    total_invested_eur = Column(Exact, nullable=False)              # capital invertido total en EUR
    crypto_value_eur = Column(Exact, nullable=False)                # valoración bruta de criptos en EUR
    skins_value_eur = Column(Exact, nullable=False)                 # valoración bruta de CS2 skins en EUR
    realized_pnl_eur = Column(Exact, nullable=False, default=0.0)   # PnL realizado acumulado hasta esa fecha
    created_at = Column(DateTime, default=datetime.utcnow)

class PriceHistory(Base):
    """Último precio confirmado de cada activo en cada día (UTC). Se conserva aunque se venda la posición."""
    __tablename__ = 'price_history'

    asset_type = Column(String, primary_key=True)      # 'crypto' o 'skin'
    asset_key = Column(String, primary_key=True)       # ID de CoinGecko o market_hash_name completo
    day = Column(String, primary_key=True)             # 'YYYY-MM-DD'
    price_eur = Column(Exact, nullable=False)          # precio usado en la valoración bruta
    price_usd = Column(Exact, nullable=True)           # solo criptomonedas
    steam_price_eur = Column(Exact, nullable=True)     # solo skins
    source = Column(String, nullable=False)            # 'coingecko', 'csfloat', 'steam', 'external'...

class PriceAlert(Base):
    """Precio al que el usuario quiere que se le avise. Se borra al alcanzarse."""
    __tablename__ = 'price_alerts'

    id = Column(Integer, primary_key=True, autoincrement=True)
    asset_type = Column(String, nullable=False)        # 'crypto' o 'skin'
    asset_key = Column(String, nullable=False)         # como en price_history
    asset_name = Column(String, nullable=False)
    direction = Column(String, nullable=False)         # 'up': al subir hasta el precio; 'down': al bajar
    target_eur = Column(Exact, nullable=False)

class AlertEvent(Base):
    """Aviso ya emitido: una alerta alcanzada ('target') o un movimiento brusco ('move')."""
    __tablename__ = 'alert_events'

    id = Column(Integer, primary_key=True, autoincrement=True)
    kind = Column(String, nullable=False)
    asset_type = Column(String, nullable=False)
    asset_key = Column(String, nullable=False)
    asset_name = Column(String, nullable=False)
    direction = Column(String, nullable=False)         # 'up' o 'down'
    price_eur = Column(Exact, nullable=False)          # precio al emitirse
    target_eur = Column(Exact, nullable=True)          # solo 'target'
    change_pct = Column(Float, nullable=True)          # solo 'move'
    since = Column(String, nullable=True)              # solo 'move': día de referencia; vacío = hace 24 h
    is_read = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


def backup_database(reason: str) -> Path | None:
    """Copia la base a backups/ de forma consistente aunque la app esté en uso."""
    if not DB_PATH.exists():
        return None
    BACKUP_DIR.mkdir(exist_ok=True)
    target = BACKUP_DIR / f"inversiones_{datetime.now():%Y%m%d_%H%M%S_%f}_{reason}.db"
    # Hasta que está completa no lleva el nombre definitivo: una copia a medias no debe parecer válida
    partial = target.with_suffix(".tmp")
    source = sqlite3.connect(DB_PATH)
    copy = sqlite3.connect(partial)
    try:
        source.backup(copy)
        copy.close()
        partial.replace(target)
    except Exception:
        copy.close()
        partial.unlink(missing_ok=True)
        raise
    finally:
        source.close()
    log.info("[DB] Copia de seguridad creada: %s", target.name)
    return target


def _daily_backups() -> list[Path]:
    """Copias diarias hechas por la app, de la más antigua a la más reciente."""
    return sorted(p for p in BACKUP_DIR.glob("*.db") if _DAILY_BACKUP_NAME.fullmatch(p.name))


def daily_backup() -> None:
    """Guarda una copia al día y borra las diarias más antiguas. Un fallo no detiene la app."""
    try:
        today = f"inversiones_{datetime.now():%Y%m%d}_"
        if not any(p.name.startswith(today) for p in _daily_backups()):
            backup_database("diaria")
        for old in _daily_backups()[:-DAILY_BACKUPS_KEPT]:
            old.unlink()
    except (sqlite3.Error, OSError) as e:
        log.warning("[DB] No se pudo hacer la copia diaria: %s", type(e).__name__)


def last_daily_backup() -> datetime | None:
    """Momento (UTC) de la última copia diaria, según su nombre."""
    backups = _daily_backups()
    if not backups:
        return None
    moment = _DAILY_BACKUP_NAME.fullmatch(backups[-1].name)[1]
    return datetime.strptime(moment, "%Y%m%d_%H%M%S").astimezone(timezone.utc)


def init_db() -> None:
    """Crea la base o la pone al día con migraciones/. Antes guarda una copia y, si algo falla, no cambia nada."""
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR).replace("%", "%%"))
    script = ScriptDirectory.from_config(config)
    with engine.connect() as conn:
        # Bloquea la base antes de mirar: dos arranques a la vez no la migran dos veces
        conn.execute(text("BEGIN IMMEDIATE"))
        current, head = MigrationContext.configure(conn).get_current_revision(), script.get_current_head()
        if current == head:
            return
        if current and current not in {r.revision for r in script.walk_revisions()}:
            raise RuntimeError(
                "La base de datos es de una versión posterior de la aplicación. Actualiza el código o "
                "restaura una copia anterior de backups/."
            )
        if conn.execute(text("SELECT 1 FROM sqlite_master")).first():
            backup_database("pre_migracion")
        config.attributes["connection"] = conn
        command.upgrade(config, head)
        conn.commit()
    log.info("[DB] Base de datos en la versión %s.", head)


if __name__ == "__main__":
    init_db()
    print("Base de datos inicializada correctamente.")
