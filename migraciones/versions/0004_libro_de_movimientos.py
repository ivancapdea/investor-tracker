"""
Libro de movimientos, cotizaciones comunes y carteras.

Cada compra y cada venta pasa a movimientos iniciales, y los precios que repetía cada compra, a una fila por artículo.
Si una compra no conserva sus cifras, la migración se detiene y la base queda como estaba.
"""
import json
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

from dominio.decimales import as_text, exact
from dominio.migracion_v1 import movements_from_v1, quotes_from_v1
from registro import log

revision = "0004"
down_revision = "0003"

DEFAULT_PORTFOLIO = 1
TABLES = [
    """
    CREATE TABLE portfolios (
        id INTEGER NOT NULL, name VARCHAR NOT NULL, alert_settings_json TEXT, created_at DATETIME NOT NULL, PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE quotes (
        asset_type VARCHAR NOT NULL, asset_key VARCHAR NOT NULL, updated_at DATETIME, coingecko_id VARCHAR, price_usd TEXT,
        price_eur TEXT, price_changes_json TEXT, csfloat_price TEXT, steam_price TEXT, skinport_price TEXT,
        external_prices_json TEXT, pending_prices_json TEXT, price_dates_json TEXT, PRIMARY KEY (asset_type, asset_key)
    )
    """,
    """
    CREATE TABLE movements (
        seq INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, portfolio_id INTEGER NOT NULL, id VARCHAR NOT NULL,
        kind VARCHAR NOT NULL, lot_id VARCHAR NOT NULL, target_id VARCHAR, group_id VARCHAR, operation_on VARCHAR,
        operation_at DATETIME, recorded_at DATETIME NOT NULL, asset_type VARCHAR NOT NULL, coin_id VARCHAR, symbol VARCHAR,
        market_hash_name VARCHAR, wear VARCHAR, float_value FLOAT, quantity TEXT, unit_price TEXT, currency VARCHAR,
        fee_eur TEXT NOT NULL, fx_rate TEXT, fx_source VARCHAR, origin VARCHAR NOT NULL, external_id VARCHAR,
        CHECK (kind IN ('purchase', 'sale', 'correction', 'void', 'deposit', 'withdrawal', 'transfer', 'swap')),
        CONSTRAINT uq_movements_id UNIQUE (portfolio_id, id),
        CONSTRAINT uq_movements_external UNIQUE (portfolio_id, origin, external_id)
    )
    """,
    "CREATE INDEX ix_movements_lot ON movements (portfolio_id, lot_id)",
]
TRIGGERS = [
    f"CREATE TRIGGER movements_no_{action} BEFORE {action.upper()} ON movements "
    "BEGIN SELECT RAISE(ABORT, 'El libro no se cambia: se corrige con otro movimiento'); END"
    for action in ("update", "delete")
]
PRIVATE = ("stablecoin_balances", "price_alerts", "alert_events", "portfolio_snapshots")
REPLACED = ("crypto_investments", "skin_investments", "realized_trades")

# Las que Movement ha ganado después: las crean las migraciones siguientes
LATER = {"counterparty", "location", "note", "destination", "received"}

DATES = {"prices_updated_at", "sold_at"}
NUMBERS = {"amount", "buy_price", "paid_price_eur", "buy_fx_rate", "fee_eur", "last_price_usd", "last_price_eur", "last_csfloat_price",
           "last_steam_price", "last_skinport_price", "amount_sold", "buy_price_eur", "sell_price_eur", "pnl_eur", "pnl_percentage",
           "fees_eur"}


def _values(row) -> dict:
    def read(name, value):
        if value is None:
            return None
        return datetime.fromisoformat(value) if name in DATES else exact(value) if name in NUMBERS else value

    return {name: read(name, value) for name, value in dict(row).items()}


def _rows(conn, table: str) -> list[dict]:
    return [_values(row) for row in conn.exec_driver_sql(f"SELECT * FROM {table} ORDER BY id").mappings()]


def _insert(conn, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    kinds = {"operation_at": sa.DateTime, "recorded_at": sa.DateTime, "updated_at": sa.DateTime, "created_at": sa.DateTime,
             "float_value": sa.Float, "portfolio_id": sa.Integer}
    columns = [sa.column(name, kinds.get(name, sa.Text)) for name in rows[0]]
    conn.execute(sa.insert(sa.table(table, *columns)),
                 [{k: as_text(v) if isinstance(v, Decimal) else v for k, v in row.items()} for row in rows])


def upgrade() -> None:
    conn, now = op.get_bind(), datetime.utcnow()
    for sql in TABLES:
        op.execute(sql)

    settings = dict(conn.exec_driver_sql("SELECT key, value FROM app_settings").all())
    _insert(conn, "portfolios", [dict(id=DEFAULT_PORTFOLIO, name="Mi cartera", alert_settings_json=settings.get("alert_settings"),
                                      created_at=now)])
    op.execute("DELETE FROM app_settings WHERE key = 'alert_settings'")
    for table in PRIVATE:
        op.execute(f"ALTER TABLE {table} ADD COLUMN portfolio_id INTEGER NOT NULL DEFAULT {DEFAULT_PORTFOLIO}")
    op.execute("DROP INDEX ix_portfolio_snapshots_date")
    op.execute("CREATE UNIQUE INDEX ix_portfolio_snapshots_date ON portfolio_snapshots (portfolio_id, date)")

    cryptos, skins, trades = (_rows(conn, table) for table in REPLACED)
    for t in trades:
        t["undo"] = _values(json.loads(t["undo_json"])) if t["undo_json"] else None
    rate = settings.get("usd_eur_rate")
    movements, changed = movements_from_v1(
        cryptos, skins, trades, now=now, new_id=lambda: uuid4().hex, fx_rate=exact(rate) if rate else None
    )
    _insert(conn, "movements", [
        {"portfolio_id": DEFAULT_PORTFOLIO, **{name: value for name, value in asdict(m).items() if name not in LATER}} for m in movements
    ])
    quotes = quotes_from_v1(cryptos, skins)
    for kind in ("crypto", "skin"):  # cada tipo rellena unas columnas distintas
        _insert(conn, "quotes", [q for q in quotes if q["asset_type"] == kind])
    if changed:
        log.warning("[DB] %s ventas antiguas cambian de beneficio en más de un céntimo: sus cifras no cuadraban entre sí.", changed)

    for sql in TRIGGERS:
        op.execute(sql)
    # Se conservan una versión, por si hiciera falta comparar. Si no había nada, sobran
    for table, rows in zip(REPLACED, (cryptos, skins, trades)):
        op.execute(f"ALTER TABLE {table} RENAME TO old_{table}" if rows else f"DROP TABLE {table}")
