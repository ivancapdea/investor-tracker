"""
Importes y cantidades exactos: pasan de FLOAT a TEXT, con el mismo valor que se mostraba.

SQLite no puede cambiar el tipo de una columna: se crea cada tabla de nuevo y se copian sus filas. La
conversión no usa CAST, que solo conserva 15 cifras.
"""
from decimal import Decimal

from alembic import op

revision = "0002"
down_revision = "0001"

# {tabla: (columnas que pasan a texto, definición nueva)}
TABLES = {
    "alert_events": ("price_eur target_eur", """
        id INTEGER NOT NULL, kind VARCHAR NOT NULL, asset_type VARCHAR NOT NULL, asset_key VARCHAR NOT NULL,
        asset_name VARCHAR NOT NULL, direction VARCHAR NOT NULL, price_eur TEXT NOT NULL, target_eur TEXT,
        change_pct FLOAT, since VARCHAR, is_read BOOLEAN NOT NULL, created_at DATETIME NOT NULL, PRIMARY KEY (id)"""),
    "crypto_investments": ("amount buy_price paid_price_eur buy_fx_rate fee_eur last_price_usd last_price_eur", """
        id INTEGER NOT NULL, coin_id VARCHAR NOT NULL, symbol VARCHAR NOT NULL, amount TEXT NOT NULL,
        buy_price TEXT NOT NULL, paid_price_eur TEXT, buy_fx_rate TEXT, buy_fx_estimated BOOLEAN, buy_date VARCHAR,
        fee_eur TEXT, lot_uid VARCHAR, last_price_usd TEXT, last_price_eur TEXT, prices_updated_at DATETIME,
        price_changes_json TEXT, coingecko_id VARCHAR, PRIMARY KEY (id)"""),
    "portfolio_snapshots": (
        "total_value_eur min_value_eur max_value_eur total_invested_eur crypto_value_eur skins_value_eur realized_pnl_eur", """
        id INTEGER NOT NULL, date VARCHAR NOT NULL, total_value_eur TEXT NOT NULL, min_value_eur TEXT,
        max_value_eur TEXT, total_invested_eur TEXT NOT NULL, crypto_value_eur TEXT NOT NULL,
        skins_value_eur TEXT NOT NULL, realized_pnl_eur TEXT NOT NULL, created_at DATETIME, PRIMARY KEY (id)"""),
    "price_alerts": ("target_eur", """
        id INTEGER NOT NULL, asset_type VARCHAR NOT NULL, asset_key VARCHAR NOT NULL, asset_name VARCHAR NOT NULL,
        direction VARCHAR NOT NULL, target_eur TEXT NOT NULL, PRIMARY KEY (id)"""),
    "price_history": ("price_eur price_usd steam_price_eur", """
        asset_type VARCHAR NOT NULL, asset_key VARCHAR NOT NULL, day VARCHAR NOT NULL, price_eur TEXT NOT NULL,
        price_usd TEXT, steam_price_eur TEXT, source VARCHAR NOT NULL, PRIMARY KEY (asset_type, asset_key, day)"""),
    "realized_trades": ("amount_sold buy_price_eur sell_price_eur pnl_eur pnl_percentage fees_eur", """
        id INTEGER NOT NULL, asset_type VARCHAR NOT NULL, asset_name VARCHAR NOT NULL, detail VARCHAR,
        amount_sold TEXT NOT NULL, buy_price_eur TEXT NOT NULL, sell_price_eur TEXT NOT NULL, pnl_eur TEXT NOT NULL,
        pnl_percentage TEXT NOT NULL, sold_at DATETIME, buy_date VARCHAR, fees_eur TEXT, undo_json TEXT,
        PRIMARY KEY (id)"""),
    "skin_investments": ("buy_price fee_eur last_csfloat_price last_steam_price last_skinport_price", """
        id INTEGER NOT NULL, market_hash_name VARCHAR NOT NULL, wear VARCHAR, float_value FLOAT,
        amount INTEGER NOT NULL, buy_price TEXT NOT NULL, buy_date VARCHAR, fee_eur TEXT, lot_uid VARCHAR,
        last_csfloat_price TEXT, last_steam_price TEXT, last_skinport_price TEXT, external_prices_json TEXT,
        pending_prices_json TEXT, price_dates_json TEXT, prices_updated_at DATETIME, PRIMARY KEY (id)"""),
    "stablecoin_balances": ("amount", """
        id INTEGER NOT NULL, symbol VARCHAR NOT NULL, amount TEXT NOT NULL, location VARCHAR, PRIMARY KEY (id)"""),
}


def _number_text(value) -> str | None:
    """El número tal como lo muestra Python, sin exponente: 0.1 -> '0.1', 80.0 -> '80'."""
    if value is None:
        return None
    text = f"{Decimal(str(value)):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def upgrade() -> None:
    conn = op.get_bind()
    conn.connection.driver_connection.create_function("number_text", 1, _number_text, deterministic=True)
    for table, (numbers, definition) in TABLES.items():
        op.execute(f"CREATE TABLE new_{table} ({definition})")
        # Por nombre: en una base antigua las columnas están en otro orden
        columns = [row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info(new_{table})")]
        values = [f"number_text({c})" if c in numbers.split() else c for c in columns]
        conn.exec_driver_sql(f"INSERT INTO new_{table} ({', '.join(columns)}) SELECT {', '.join(values)} FROM {table}")
        op.execute(f"DROP TABLE {table}")
        op.execute(f"ALTER TABLE new_{table} RENAME TO {table}")
    op.execute("CREATE UNIQUE INDEX ix_portfolio_snapshots_date ON portfolio_snapshots (date)")
