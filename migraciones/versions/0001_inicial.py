"""
Versión inicial: las tablas tal como estaban al empezar a numerar las versiones.

Sirve para una base vacía y para las anteriores, a las que les añade lo que les falte. No cambia: las
modificaciones van en archivos nuevos.
"""
from alembic import op
from sqlalchemy import text

revision = "0001"
down_revision = None

TABLES = [
    """
    CREATE TABLE IF NOT EXISTS alert_events (
        id INTEGER NOT NULL,
        kind VARCHAR NOT NULL,
        asset_type VARCHAR NOT NULL,
        asset_key VARCHAR NOT NULL,
        asset_name VARCHAR NOT NULL,
        direction VARCHAR NOT NULL,
        price_eur FLOAT NOT NULL,
        target_eur FLOAT,
        change_pct FLOAT,
        since VARCHAR,
        is_read BOOLEAN NOT NULL,
        created_at DATETIME NOT NULL,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS app_settings (
        "key" VARCHAR NOT NULL,
        value VARCHAR NOT NULL,
        updated_at DATETIME,
        PRIMARY KEY ("key")
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS crypto_investments (
        id INTEGER NOT NULL,
        coin_id VARCHAR NOT NULL,
        symbol VARCHAR NOT NULL,
        amount FLOAT NOT NULL,
        buy_price FLOAT NOT NULL,
        paid_price_eur FLOAT,
        buy_fx_rate FLOAT,
        buy_fx_estimated BOOLEAN,
        buy_date VARCHAR,
        fee_eur FLOAT,
        lot_uid VARCHAR,
        last_price_usd FLOAT,
        last_price_eur FLOAT,
        prices_updated_at DATETIME,
        price_changes_json TEXT,
        coingecko_id VARCHAR,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS portfolio_snapshots (
        id INTEGER NOT NULL,
        date VARCHAR NOT NULL,
        total_value_eur FLOAT NOT NULL,
        min_value_eur FLOAT,
        max_value_eur FLOAT,
        total_invested_eur FLOAT NOT NULL,
        crypto_value_eur FLOAT NOT NULL,
        skins_value_eur FLOAT NOT NULL,
        realized_pnl_eur FLOAT NOT NULL,
        created_at DATETIME,
        PRIMARY KEY (id)
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_portfolio_snapshots_date ON portfolio_snapshots (date)",
    """
    CREATE TABLE IF NOT EXISTS price_alerts (
        id INTEGER NOT NULL,
        asset_type VARCHAR NOT NULL,
        asset_key VARCHAR NOT NULL,
        asset_name VARCHAR NOT NULL,
        direction VARCHAR NOT NULL,
        target_eur FLOAT NOT NULL,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS price_history (
        asset_type VARCHAR NOT NULL,
        asset_key VARCHAR NOT NULL,
        day VARCHAR NOT NULL,
        price_eur FLOAT NOT NULL,
        price_usd FLOAT,
        steam_price_eur FLOAT,
        source VARCHAR NOT NULL,
        PRIMARY KEY (asset_type, asset_key, day)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS realized_trades (
        id INTEGER NOT NULL,
        asset_type VARCHAR NOT NULL,
        asset_name VARCHAR NOT NULL,
        detail VARCHAR,
        amount_sold FLOAT NOT NULL,
        buy_price_eur FLOAT NOT NULL,
        sell_price_eur FLOAT NOT NULL,
        pnl_eur FLOAT NOT NULL,
        pnl_percentage FLOAT NOT NULL,
        sold_at DATETIME,
        buy_date VARCHAR,
        fees_eur FLOAT,
        undo_json TEXT,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skin_investments (
        id INTEGER NOT NULL,
        market_hash_name VARCHAR NOT NULL,
        wear VARCHAR,
        float_value FLOAT,
        amount INTEGER NOT NULL,
        buy_price FLOAT NOT NULL,
        buy_date VARCHAR,
        fee_eur FLOAT,
        lot_uid VARCHAR,
        last_csfloat_price FLOAT,
        last_steam_price FLOAT,
        last_skinport_price FLOAT,
        external_prices_json TEXT,
        pending_prices_json TEXT,
        price_dates_json TEXT,
        prices_updated_at DATETIME,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS stablecoin_balances (
        id INTEGER NOT NULL,
        symbol VARCHAR NOT NULL,
        amount FLOAT NOT NULL,
        location VARCHAR,
        PRIMARY KEY (id)
    )
    """,
]

# Columnas añadidas después de la primera versión: {tabla: [(columna, tipo)]}
ADDED = {
    "skin_investments": [
        ("last_csfloat_price", "FLOAT"),
        ("last_steam_price", "FLOAT"),
        ("last_skinport_price", "FLOAT"),
        ("external_prices_json", "TEXT"),
        ("prices_updated_at", "DATETIME"),
        ("buy_date", "VARCHAR"),
        ("fee_eur", "FLOAT"),
        ("pending_prices_json", "TEXT"),
        ("price_dates_json", "TEXT"),
        ("lot_uid", "VARCHAR"),
    ],
    "crypto_investments": [
        ("last_price_usd", "FLOAT"),
        ("last_price_eur", "FLOAT"),
        ("prices_updated_at", "DATETIME"),
        ("coingecko_id", "VARCHAR"),
        ("buy_fx_rate", "FLOAT"),
        ("buy_fx_estimated", "BOOLEAN"),
        ("buy_date", "VARCHAR"),
        ("fee_eur", "FLOAT"),
        ("price_changes_json", "TEXT"),
        ("paid_price_eur", "FLOAT"),
        ("lot_uid", "VARCHAR"),
    ],
    "portfolio_snapshots": [
        ("min_value_eur", "FLOAT"),
        ("max_value_eur", "FLOAT"),
    ],
    "realized_trades": [
        ("buy_date", "VARCHAR"),
        ("fees_eur", "FLOAT"),
        ("undo_json", "TEXT"),
    ],
}


def upgrade() -> None:
    for sql in TABLES:
        op.execute(sql)
    conn = op.get_bind()
    for table, columns in ADDED.items():
        existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
        for name, kind in columns:
            if name not in existing:
                op.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
