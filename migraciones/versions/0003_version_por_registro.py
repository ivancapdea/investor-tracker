"""Cada compra y cada saldo de moneda estable lleva una versión que cambia al editarlo o venderlo."""
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    for table in ("crypto_investments", "skin_investments", "stablecoin_balances"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN version VARCHAR")
        op.execute(f"UPDATE {table} SET version = lower(hex(randomblob(16)))")
