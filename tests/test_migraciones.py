"""La base se crea y se actualiza con migraciones/: desde cero, desde versiones antiguas y sin quedarse a medias."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

from tests.base import database  # antes que nada: la base temporal

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory

from dominio.migracion_v1 import MigrationError
from services import ledger

# La primera versión de la aplicación
FIRST = """
create table crypto_investments (id integer not null, coin_id varchar not null, symbol varchar not null,
    amount float not null, buy_price float not null, primary key (id));
create table skin_investments (id integer not null, market_hash_name varchar not null, wear varchar, float_value float,
    amount integer not null, buy_price float not null, primary key (id));
insert into crypto_investments values (1, 'btc', 'BTC', 0.1, 100);
insert into skin_investments values (1, 'Caja', null, null, 3, 9.99);
"""


class MigrationTestCase(unittest.TestCase):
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

    def migrate_to(self, revision):
        """Deja la base como la dejaría una versión anterior de la aplicación."""
        with mock.patch.object(ScriptDirectory, "get_current_head", return_value=revision):
            database.init_db()

    def assert_schema_is_current(self):
        """Nadie ha cambiado un modelo sin su migración."""
        with self.engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"compare_type": True})
            changes = [c for c in compare_metadata(context, database.Base.metadata)
                       if not (c[0] == "remove_table" and c[1].name.startswith("old_"))]  # se conservan una versión
            self.assertEqual(changes, [])


class MigrationTests(MigrationTestCase):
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
        self.assertEqual(self.query("select kind, coalesce(symbol, market_hash_name), quantity, unit_price, currency, fx_rate, origin "
                                    "from movements order by seq"),
                         [("purchase", "BTC", "0.1", "100", "USD", None, "migration"),
                          ("purchase", "Caja", "3", "9.99", "EUR", None, "migration")])

    def test_los_importes_pasan_a_texto_sin_cambiar_de_valor(self):
        self.migrate_to("0001")
        numbers = [0.1, 1 / 3, 1e-07, 0.1 + 0.2, 123456789.12345678, 80.0]
        con = sqlite3.connect(self.path)
        con.executemany("insert into crypto_investments (coin_id, symbol, amount, buy_price) values ('btc', 'BTC', ?, 1)",
                        [(n,) for n in numbers])
        con.execute("insert into price_history values ('crypto', 'bitcoin', '2026-01-01', 95.5, null, null, 'coingecko')")
        con.execute("insert into skin_investments (market_hash_name, float_value, amount, buy_price) values ('Caja', 0.15, 3, 9.99)")
        con.commit()
        con.close()
        self.migrate_to("0003")
        rows = self.query("select amount, typeof(amount), fee_eur from crypto_investments order by id")
        self.assertEqual([(float(text), kind, fee) for text, kind, fee in rows], [(n, "text", None) for n in numbers])
        self.assertEqual([text for text, *_ in rows][::2], ["0.1", "0.0000001", "123456789.12345678"])
        self.assertEqual(self.query("select price_eur, price_usd from price_history"), [("95.5", None)])
        self.assertEqual(self.query("select float_value, amount, buy_price from skin_investments"), [(0.15, 3, "9.99")])

    def test_cada_registro_existente_recibe_su_version(self):
        self.sql(FIRST + "insert into skin_investments values (2, 'Caja', null, null, 1, 5);")
        self.migrate_to("0003")
        versions = self.query("select version from skin_investments union all select version from crypto_investments")
        self.assertEqual((len(set(versions)), {len(v) for (v,) in versions}), (3, {32}))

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


class LedgerMigrationTests(MigrationTestCase):
    """De una fila por compra y otra por venta (0003) al libro de movimientos (0004)."""

    UNDO = {"coin_id": "btc", "symbol": "BTC", "buy_price": 100, "paid_price_eur": None, "buy_fx_rate": 0.8, "buy_fx_estimated": False,
            "buy_date": "2024-01-02", "coingecko_id": "bitcoin", "amount": 0.25, "fee_eur": 1, "lot_uid": "x", "sale_uid": "y"}
    BEFORE = f"""
    insert into crypto_investments (id, coin_id, symbol, coingecko_id, amount, buy_price, buy_fx_rate, buy_fx_estimated, buy_date, fee_eur,
        last_price_usd, last_price_eur, prices_updated_at) values
        (1, 'btc', 'BTC', 'bitcoin', '0.5', '100', '0.8', 0, '2024-01-02', '2', '150', '135', '2026-01-01 10:00:00.000000'),
        (2, 'btc', 'BTC', 'bitcoin', '1', '90', null, null, null, null, '150', '135', '2026-01-01 10:00:00.000000');
    insert into skin_investments (id, market_hash_name, wear, amount, buy_price, last_steam_price, prices_updated_at) values
        (1, 'AWP | Asiimov', 'Field-Tested', 3, '9.99', '12', '2026-01-01 10:00:00.000000');
    insert into realized_trades (id, asset_type, asset_name, detail, amount_sold, buy_price_eur, sell_price_eur, pnl_eur, pnl_percentage,
        buy_date, fees_eur, sold_at, undo_json) values
        (1, 'crypto', 'BTC', 'btc', '0.25', '80', '100', '3', '14', '2024-01-02', '2', '2024-03-01 09:30:00.000000', '{json.dumps(UNDO)}'),
        (2, 'skin', 'Caja', null, '1', '1', '2', '1', '100', null, null, '2023-03-01 12:00:00.000000', null);
    insert into app_settings values ('usd_eur_rate', '0.9', '2026-01-01 10:00:00.000000'),
        ('alert_settings', '{{"crypto_pct": 7}}', '2026-01-01 10:00:00.000000');
    insert into portfolio_snapshots (date, total_value_eur, total_invested_eur, crypto_value_eur, skins_value_eur, realized_pnl_eur)
        values ('2026-01-01', '1', '1', '1', '0', '0');
    insert into stablecoin_balances (symbol, amount) values ('USDT', '5');
    """

    def setUp(self):
        super().setUp()
        self.migrate_to("0003")
        self.sql(self.BEFORE)

    def lots(self):
        with database.portfolio_session(1) as s:
            return ledger.load_lots(s)

    def test_conserva_compras_ventas_y_lo_demas(self):
        with mock.patch.object(database.SessionLocal, "kw", {**database.SessionLocal.kw, "bind": self.engine}):
            database.init_db()
            self.assert_schema_is_current()
            lots = self.lots()
        held = [(lot.asset_type, lot.amount, lot.cost_eur(D(1)), lot.fee_eur, lot.buy_date, lot.buy_fx_estimated) for lot in ledger.held(lots)]
        self.assertEqual(held, [("crypto", D("0.5"), 80, 2, "2024-01-02", False), ("crypto", 1, 81, 0, None, True),
                                ("skin", 3, D("9.99"), 0, None, False)])
        sales = [(sale.amount, sale.result(D(1)).pnl, sale.result(D(1)).fees, ledger.sold_at(sale)) for _, sale in ledger.closed_sales(lots)]
        self.assertEqual(sales, [(D("0.25"), 3, 2, datetime(2024, 3, 1, 9, 30)), (1, 1, 0, datetime(2023, 3, 1, 12))])
        self.assertEqual(self.query("select asset_key, coalesce(price_eur, steam_price), coingecko_id from quotes order by asset_key"),
                         [("AWP | Asiimov (Field-Tested)", "12", None), ("BTC:btc", "135", "bitcoin")])
        self.assertEqual(self.query("select id, alert_settings_json from portfolios"), [(1, '{"crypto_pct": 7}')])
        self.assertEqual(self.query("select key from app_settings"), [("usd_eur_rate",)])
        self.assertEqual(self.query("select portfolio_id from portfolio_snapshots union all select portfolio_id from stablecoin_balances"),
                         [(1,), (1,)])
        self.assertEqual(self.query("select (select count(*) from old_crypto_investments), (select count(*) from old_skin_investments), "
                                    "(select count(*) from old_realized_trades)"), [(2, 1, 2)])
        self.assertEqual(self.backups(), 1)

    def test_si_una_compra_no_cuadra_no_se_migra_nada(self):
        self.sql("update skin_investments set amount = 0")
        before = self.query("select sql from sqlite_master order by name")
        with self.assertRaises(MigrationError):
            database.init_db()
        self.assertEqual(self.query("select sql from sqlite_master order by name"), before)
        self.assertEqual(self.query("select version_num from alembic_version"), [("0003",)])

    def test_un_libro_ya_migrado_no_se_puede_cambiar(self):
        database.init_db()
        for sql in ("update movements set quantity = '9'", "delete from movements"):
            with self.subTest(sql), self.assertRaisesRegex(sqlite3.IntegrityError, "El libro no se cambia"):
                self.sql(sql)


if __name__ == "__main__":
    unittest.main()
