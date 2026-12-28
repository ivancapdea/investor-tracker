"""Lo ejecuta Alembic. La conexión, ya dentro de una transacción, la pone database.init_db."""
from alembic import context

context.configure(connection=context.config.attributes["connection"])
context.run_migrations()
