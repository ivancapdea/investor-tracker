"""Aportaciones y retiradas: de dónde viene o adónde va el dinero, en qué cuenta y una nota. No cambia ninguna fila."""
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    for column in ("counterparty", "location", "note"):
        op.execute(f"ALTER TABLE movements ADD COLUMN {column} VARCHAR")
