"""La demo prepara su cartera inventada sin salir a la red."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# En otro proceso: sustituye partes de la aplicación y elige su propia base de datos
SCRIPT = """
import demo, database, socket
def no_network(*args): raise AssertionError("La demo ha intentado usar la red")
socket.getaddrinfo = no_network
demo.proveedores.current.http.session.get = no_network
demo.replace_network()
demo.fill_database()
from services import exchange, ledger
with database.portfolio_session(database.DEFAULT_PORTFOLIO) as s:
    holdings = ledger.load_holdings(s)
    assert holdings and all(h.quote.updated_at for h in holdings), "Hay compras sin precio"
    assert not exchange.load_rate(s).is_emergency
    assert len(ledger.load_flows(s)) == len(demo.CASH), "Faltan aportaciones"
database.engine.dispose()
demo.TEMP.cleanup()
"""


class DemoTests(unittest.TestCase):
    def test_se_prepara_sin_red(self):
        done = subprocess.run([sys.executable, "-W", "ignore", "-c", SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
