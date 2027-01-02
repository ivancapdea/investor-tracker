"""Traspasos entre cuentas: adónde llega lo que se mueve y cuánto. No cambia ninguna fila."""
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("ALTER TABLE movements ADD COLUMN destination VARCHAR")
    op.execute("ALTER TABLE movements ADD COLUMN received TEXT")
