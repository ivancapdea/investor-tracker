"""La base se crea y se actualiza con migraciones/: desde cero, desde versiones antiguas y sin quedarse a medias."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.base import database  # antes que nada: la base temporal

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

# La primera versión de la aplicación
FIRST = """
create table crypto_investments (id integer not null, coin_id varchar not null, symbol varchar not null,
    amount float not null, buy_price float not null, primary key (id));
create table skin_investments (id integer not null, market_hash_name varchar not null, wear varchar, float_value float,
    amount integer not null, buy_price float not null, primary key (id));
insert into crypto_investments values (1, 'btc', 'BTC', 0.1, 100);
insert into skin_investments values (1, 'Caja', null, null, 3, 9.99);
"""


class MigrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "prueba.db"
        self.engine = database.create_engine(f"sqlite:///{self.path.as_posix()}")
        self.addCleanup(self.engine.dispose)
        patch = mock.patch.multiple(database, engine=self.engine, DB_PATH=self.path,
                                    BACKUP_DIR=Path(folder.name) / "backups")
        patch.start()
        self.addCleanup(patch.stop)

    def sql(self, script):
        con = sqlite3.connect(self.path)
        try:
            con.executescript(script)
        finally:
            con.close()

    def query(self, sql):
        con = sqlite3.connect(self.path)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def backups(self):
        return len(list(database.BACKUP_DIR.glob("*pre_migracion.db")))

    def assert_schema_is_current(self):
        """Nadie ha cambiado un modelo sin su migración."""
        with self.engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"compare_type": True})
            self.assertEqual(compare_metadata(context, database.Base.metadata), [])

    def test_base_nueva(self):
        database.init_db()
        self.assert_schema_is_current()
        self.assertEqual(self.backups(), 0)  # no había nada que copiar

    def test_desde_la_primera_version(self):
        self.sql(FIRST)
        database.init_db()
        database.init_db()
        self.assert_schema_is_current()
        self.assertEqual(self.backups(), 1)
        self.assertEqual(self.query("select symbol, amount + 0, buy_fx_rate from crypto_investments"), [("BTC", 0.1, None)])
        self.assertEqual(self.query("select market_hash_name, amount, buy_price + 0 from skin_investments"), [("Caja", 3, 9.99)])

    def test_un_fallo_a_medias_deja_la_base_como_estaba(self):
        self.sql(FIRST)
        before = self.query("select sql from sqlite_master order by name")
        # Falla al anotar la versión, con las tablas y las columnas ya creadas
        with mock.patch.object(MigrationContext, "_ensure_version_table", side_effect=RuntimeError("corte")):
            with self.assertRaises(RuntimeError):
                database.init_db()
        self.assertEqual(self.query("select sql from sqlite_master order by name"), before)
        database.init_db()
        self.assert_schema_is_current()

    def test_una_base_de_una_version_posterior_no_se_toca(self):
        database.init_db()
        self.sql("update alembic_version set version_num = '9999'")
        with self.assertRaisesRegex(RuntimeError, "versión posterior"):
            database.init_db()
        self.assertEqual(self.query("select version_num from alembic_version"), [("9999",)])


if __name__ == "__main__":
    unittest.main()
