import json
import re
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Boolean, CheckConstraint, create_engine, Column, Index, Integer, String, Float, Text, DateTime, TypeDecorator, UniqueConstraint, event, inspect, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker, with_loader_criteria
from sqlalchemy.sql import visitors

from configuracion import read_settings
from dominio.decimales import as_text, exact
from dominio.libro import KINDS, RESERVED_KINDS
from registro import log

DB_PATH = read_settings().db_path
BACKUP_DIR = DB_PATH.parent / "backups"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migraciones"
DAILY_BACKUPS_KEPT = 30
# Las hechas antes de migrar, importar o restaurar: solo se borran las que no están entre las últimas y son viejas
PREVIOUS_BACKUPS_KEPT = 20
PREVIOUS_BACKUPS_MIN_AGE = timedelta(days=30)
_DAILY_BACKUP_NAME = re.compile(r"inversiones_(\d{8}_\d{6})_\d{6}_diaria\.db")
_PREVIOUS_BACKUP_NAME = re.compile(r"inversiones_(\d{8}_\d{6})_\d{6}_pre_\w+\.db")
# Última copia diaria que se ha visto en BACKUP_COPY_DIR. Se recuerda para no mirar un disco lento en cada petición
_outside_copy: Path | None = None
_outside_failed = False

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


# La única cartera que enseña la aplicación. Las demás solo existen en los datos
DEFAULT_PORTFOLIO = 1


class Private:
    """Dato de una cartera. Solo se puede usar en una sesión de portfolio_session o write_session."""

    portfolio_id = Column(Integer, nullable=False)


# Sesión para los datos comunes: cotizaciones, histórico de precios y cambio USD/EUR
SessionLocal = sessionmaker(bind=engine)


def portfolio_session(portfolio_id: int) -> Session:
    """Sesión que solo ve y solo guarda datos de esa cartera."""
    return SessionLocal(info={"portfolio_id": portfolio_id})


@contextmanager
def write_session(portfolio_id: int | None):
    """
    Sesión que bloquea las demás escrituras antes de leer: lo leído sigue siendo cierto al guardar. Sin cartera, para
    los datos comunes. Dentro no se consulta la red.
    """
    with portfolio_session(portfolio_id) as session, session.begin():
        session.execute(text("BEGIN IMMEDIATE"))
        yield session


@contextmanager
def consistent_read(session: Session):
    """
    Lo que se lee dentro es de un mismo momento, aunque otra petición esté guardando: espera a que se termine de leer.
    Dentro no se consulta la red.
    """
    session.execute(text("BEGIN"))
    try:
        yield
    finally:
        session.rollback()


def portfolio_ids() -> list[int]:
    with SessionLocal() as session:
        return [id for (id,) in session.query(Portfolio.id).order_by(Portfolio.id)]


def portfolio_of(session: Session) -> int:
    """Cartera de la sesión."""
    portfolio_id = session.info.get("portfolio_id")
    if portfolio_id is None:
        raise RuntimeError("Datos privados fuera de la sesión de una cartera: usa portfolio_session o write_session.")
    return portfolio_id


@event.listens_for(SessionLocal, "do_orm_execute")
def _only_this_portfolio(state):
    """Añade el filtro a cada consulta: así ninguna puede olvidarlo."""
    # Por tabla y no por modelo: en query.count() el modelo solo aparece dentro de una subconsulta
    private = {model.__table__ for model in Private.__subclasses__()}
    if any(element in private for element in visitors.iterate(state.statement)):
        portfolio_id = portfolio_of(state.session)
        state.statement = state.statement.options(
            with_loader_criteria(Private, lambda model: model.portfolio_id == portfolio_id, include_aliases=True)
        )


@event.listens_for(SessionLocal, "before_flush")
def _in_this_portfolio(session, context, instances):
    for record in session.new:
        if isinstance(record, Private):
            portfolio_id = portfolio_of(session)
            if record.portfolio_id not in (None, portfolio_id):
                raise RuntimeError("Un registro de una cartera no se puede guardar en otra.")
            record.portfolio_id = portfolio_id


_LEDGER_TRIGGERS = {
    f"movements_no_{action}": f"CREATE TRIGGER movements_no_{action} BEFORE {action.upper()} ON movements "
    "BEGIN SELECT RAISE(ABORT, 'El libro no se cambia: se corrige con otro movimiento'); END"
    for action in ("update", "delete")
}


@contextmanager
def unlocked_ledger(session: Session):
    """
    Permite borrar movimientos: solo para vaciar la papelera y para restaurar una copia. Dentro de write_session: la
    protección se quita y vuelve en la misma transacción, así que un fallo tampoco la deja quitada.
    """
    if not session.connection().connection.driver_connection.in_transaction:
        raise RuntimeError("unlocked_ledger necesita una sesión de write_session.")
    for name in _LEDGER_TRIGGERS:
        session.execute(text(f"DROP TRIGGER {name}"))
    yield
    session.flush()
    for sql in _LEDGER_TRIGGERS.values():
        session.execute(text(sql))


class Portfolio(Base):
    """Cartera. De momento la aplicación solo usa DEFAULT_PORTFOLIO."""
    __tablename__ = 'portfolios'

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    alert_settings_json = Column(Text, nullable=True)  # vacío: los de services/alerts.py
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MovementRow(Private, Base):
    """
    Movimiento del libro: véase dominio/libro.py. La base rechaza cambiarlo o borrarlo; se lee y se escribe con
    services/ledger.py.
    """
    __tablename__ = 'movements'
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS + RESERVED_KINDS}"),
        UniqueConstraint("portfolio_id", "id", name="uq_movements_id"),
        UniqueConstraint("portfolio_id", "origin", "external_id", name="uq_movements_external"),
        Index("ix_movements_lot", "portfolio_id", "lot_id"),
        {"sqlite_autoincrement": True},
    )

    seq = Column(Integer, primary_key=True, autoincrement=True)  # orden en que se guardaron
    id = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    lot_id = Column(String, nullable=False)
    target_id = Column(String, nullable=True)
    group_id = Column(String, nullable=True)
    operation_on = Column(String, nullable=True)
    operation_at = Column(DateTime, nullable=True)
    recorded_at = Column(DateTime, nullable=False)
    asset_type = Column(String, nullable=False)
    coin_id = Column(String, nullable=True)
    symbol = Column(String, nullable=True)
    market_hash_name = Column(String, nullable=True)
    wear = Column(String, nullable=True)
    float_value = Column(Float, nullable=True)
    quantity = Column(Exact, nullable=True)
    unit_price = Column(Exact, nullable=True)
    currency = Column(String, nullable=True)
    fee_eur = Column(Exact, nullable=False)
    fx_rate = Column(Exact, nullable=True)
    fx_source = Column(String, nullable=True)
    origin = Column(String, nullable=False)
    external_id = Column(String, nullable=True)
    counterparty = Column(String, nullable=True)
    location = Column(String, nullable=True)
    note = Column(String, nullable=True)
    destination = Column(String, nullable=True)
    received = Column(Exact, nullable=True)


class Quote(Base):
    """Última cotización conocida de un artículo, común a todas las carteras. La clave es la de dominio/activos.py."""
    __tablename__ = 'quotes'

    asset_type = Column(String, primary_key=True)
    asset_key = Column(String, primary_key=True)
    # Última vez que un mercado confirmó el precio, en UTC
    updated_at = Column(DateTime, nullable=True)
    # Criptomonedas. El ID de CoinGecko ya verificado (ej: 'aster-2', 'sonic-3')
    coingecko_id = Column(String, nullable=True)
    price_usd = Column(Exact, nullable=True)
    price_eur = Column(Exact, nullable=True)
    # Variación del precio en EUR según CoinGecko, en %: {"1d": 1.2, "7d": -3.4, "30d": 5.6}
    price_changes_json = Column(Text, nullable=True)
    # Skins, en EUR
    csfloat_price = Column(Exact, nullable=True)
    steam_price = Column(Exact, nullable=True)
    skinport_price = Column(Exact, nullable=True)
    # Precios de marketplaces secundarios en formato JSON (ej: {"Skinport": 4.55, "Buff163": 4.20})
    external_prices_json = Column(Text, nullable=True)
    # Lecturas dudosas que aún no se usan: {mercado: {precio, momento de la primera}}
    pending_prices_json = Column(Text, nullable=True)
    # Última vez que respondió cada mercado, en UTC: {"csfloat": "2026-01-31T10:00:00", "Skinport": ...}
    price_dates_json = Column(Text, nullable=True)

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
        prices = {"csfloat": self.csfloat_price, "steam": self.steam_price, **self.external_prices}
        if self.skinport_price:
            prices["Skinport"] = self.skinport_price
        return {market: price for market, price in prices.items() if price and price > 0}

    @property
    def price_dates(self) -> dict[str, datetime]:
        """Última vez que respondió cada mercado. Falta en los precios guardados antes de anotarla."""
        return {market: datetime.fromisoformat(day) for market, day in json.loads(self.price_dates_json or "{}").items()}


class StablecoinBalance(Private, Versioned, Base):
    """Saldo de una moneda estable. No es una inversión: cuenta por su valor, sin ganancia ni pérdida."""
    __tablename__ = 'stablecoin_balances'
    USER_FIELDS = ("symbol", "amount", "location")

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String, nullable=False)    # ej: 'USDT', 'USDC'
    amount = Column(Exact, nullable=False)
    location = Column(String, nullable=True)   # dónde está guardada (ej: 'KuCoin')

class AppSetting(Base):
    __tablename__ = 'app_settings'

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow)


class PortfolioSnapshot(Private, Base):
    __tablename__ = 'portfolio_snapshots'
    __table_args__ = (Index("ix_portfolio_snapshots_date", "portfolio_id", "date", unique=True),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(String, nullable=False)  # formato ISO 'YYYY-MM-DD'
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

class PriceAlert(Private, Base):
    """Precio al que el usuario quiere que se le avise. Se borra al alcanzarse."""
    __tablename__ = 'price_alerts'

    id = Column(Integer, primary_key=True, autoincrement=True)
    asset_type = Column(String, nullable=False)        # 'crypto' o 'skin'
    asset_key = Column(String, nullable=False)         # como en price_history
    asset_name = Column(String, nullable=False)
    direction = Column(String, nullable=False)         # 'up': al subir hasta el precio; 'down': al bajar
    target_eur = Column(Exact, nullable=False)

class AlertEvent(Private, Base):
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


def _backups(folder: Path, name: re.Pattern) -> list[Path]:
    """Copias hechas por la app, de la más antigua a la más reciente."""
    return sorted(p for p in folder.glob("*.db") if name.fullmatch(p.name) and _made_at(p, name))


def _daily_backups() -> list[Path]:
    return _backups(BACKUP_DIR, _DAILY_BACKUP_NAME)


def daily_backup() -> None:
    """Guarda una copia al día y borra las más antiguas. Un fallo no detiene la app."""
    try:
        today = f"inversiones_{datetime.now():%Y%m%d}_"
        if not any(p.name.startswith(today) for p in _daily_backups()):
            backup_database("diaria")
        for old in _daily_backups()[:-DAILY_BACKUPS_KEPT]:
            old.unlink()
        for old in _backups(BACKUP_DIR, _PREVIOUS_BACKUP_NAME)[:-PREVIOUS_BACKUPS_KEPT]:
            if datetime.now(timezone.utc) - _made_at(old, _PREVIOUS_BACKUP_NAME) > PREVIOUS_BACKUPS_MIN_AGE:
                old.unlink()
    except (sqlite3.Error, OSError) as e:
        log.warning("[DB] No se pudo hacer la copia diaria: %s", type(e).__name__)


def copy_outside() -> None:
    """
    Repite la última copia diaria en BACKUP_COPY_DIR. Aparte de daily_backup porque un disco de red puede tardar
    y no debe retrasar el arranque. Si la carpeta no está, no la crea: se reintenta en la siguiente vuelta.
    """
    global _outside_copy, _outside_failed
    folder, daily = read_settings().backup_copy_dir, _daily_backups()
    if not folder or not daily:
        return
    latest = daily[-1]
    try:
        if folder.is_dir():
            _copy_whole(latest, folder / latest.name)
            _outside_copy = folder / latest.name
            for old in _backups(folder, _DAILY_BACKUP_NAME)[:-DAILY_BACKUPS_KEPT]:
                old.unlink()
    except OSError as e:
        log.warning("[DB] No se pudo guardar la copia fuera del disco: %s", type(e).__name__)
    _outside_failed = _outside_copy is None or _outside_copy.name != latest.name


def _copy_whole(source: Path, target: Path) -> None:
    if target.exists() and target.stat().st_size == source.stat().st_size:
        return
    partial = target.with_suffix(".tmp")
    try:
        shutil.copyfile(source, partial)
        partial.replace(target)
    except OSError:
        partial.unlink(missing_ok=True)
        raise
    log.info("[DB] Copia guardada también fuera del disco: %s", target.name)


def _made_at(backup: Path, name: re.Pattern = _DAILY_BACKUP_NAME) -> datetime | None:
    """Momento (UTC) de una copia, según su nombre. None si no es una fecha: ese archivo no lo ha hecho la app."""
    try:
        return datetime.strptime(name.fullmatch(backup.name)[1], "%Y%m%d_%H%M%S").astimezone(timezone.utc)
    except ValueError:
        return None


def last_daily_backup() -> datetime | None:
    backups = _daily_backups()
    return _made_at(backups[-1]) if backups else None


def outside_backup() -> tuple[datetime | None, bool]:
    """La última que se sabe que llegó a BACKUP_COPY_DIR desde que arrancó la app, y si falta la más reciente."""
    return _made_at(_outside_copy) if _outside_copy else None, _outside_failed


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
