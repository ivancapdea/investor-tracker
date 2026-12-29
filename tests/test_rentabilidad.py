"""La rentabilidad del dinero puesto: qué se ha ganado de verdad y cuánto supone al año. Sin base de datos."""
import unittest
from datetime import date, timedelta
from decimal import Decimal as D

from dominio.rentabilidad import Crossing, annual_rate, real_return

TODAY = date(2026, 1, 31)


def ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


def move(amount, days=365, known=True):
    return Crossing(ago(days) if days is not None else None, D(amount), known)


def result(value, *moves, open_pnl=0, realized=0):
    return real_return(moves, D(value), D(open_pnl) + D(realized), TODAY)


class RealReturnTests(unittest.TestCase):
    def test_lo_que_vale_mas_lo_que_salio_menos_lo_que_entro(self):
        r = result(500, move(1000), move(200), move(-300))
        self.assertEqual((r.contributed, r.withdrawn, r.net, r.result), (1200, 300, 900, -400))

    def test_sin_mover_dinero_el_resultado_es_la_ganancia(self):
        self.assertEqual(result(110, move(100), open_pnl=10).unreconciled, 0)

    def test_la_diferencia_reune_lo_que_la_app_no_tiene_apuntado(self):
        r = result(60, move(100), open_pnl=-5, realized=-10)
        self.assertEqual((r.result, r.unreconciled), (-40, -25))

    def test_una_salida_desconocida_no_se_da_por_recuperada(self):
        r = result(50, move(100), move(30, known=False), move(-20, known=False), move(-10))
        self.assertEqual((r.unknown_in, r.unknown_out), (30, 20))
        self.assertEqual((r.result, r.worst_case), (-50, -70))

    def test_cartera_sin_movimientos(self):
        r = result(0)
        self.assertEqual((r.contributed, r.result, r.annual_pct), (0, 0, None))


class AnnualRateTests(unittest.TestCase):
    def rate(self, value, *moves):
        return annual_rate(moves, D(value), TODAY)

    def test_casos_resueltos_a_mano(self):
        for value, moves, expected in (
            (110, [move(100)], 10),
            (121, [move(100, 730)], 10),
            (50, [move(100)], -50),
            (100, [move(100)], 0),
            (55, [move(100, 730), move(-60)], 10),  # 100·1,1² = 60·1,1 + 55
            (0, [move(100, 730), move(-120)], 20),  # ya se retiró todo
        ):
            with self.subTest(value=value, moves=len(moves)):
                pct, missing = self.rate(value, *moves)
                self.assertIsNone(missing)
                self.assertAlmostEqual(pct, expected, places=6)

    def test_el_orden_no_importa(self):
        moves = [move(100, 900), move(-30, 500), move(50, 400)]
        self.assertAlmostEqual(self.rate(200, *moves)[0], self.rate(200, *reversed(moves))[0], places=9)

    def test_menos_de_un_año_no_se_anualiza(self):
        self.assertEqual(self.rate(110, move(100, 364)), (None, "short"))

    def test_hacen_falta_todas_las_fechas(self):
        self.assertEqual(self.rate(110, move(100), move(5, None)), (None, "undated"))

    def test_con_varias_soluciones_no_se_elige_una(self):
        # -100, +230, -132: tanto el 10 % como el 20 % la cumplen
        self.assertEqual(self.rate(0, move(100, 730), move(-230, 365), move(132, 0)), (None, "undefined"))

    def test_una_solucion_que_solo_toca_el_cero_tambien_cuenta(self):
        # El 0 % y, sin cambiar de signo, el 10 %
        moves = move(100, 1095), move(-320, 730), move(341, 365)
        self.assertEqual(self.rate(121, *moves), (None, "undefined"))

    def test_una_fecha_muy_antigua_no_desborda(self):
        pct, missing = self.rate(200, move(100, 365 * 150))
        self.assertIsNone(missing)
        self.assertAlmostEqual(pct, (2 ** (1 / 150) - 1) * 100, places=6)

    def test_sin_solucion(self):
        self.assertEqual(self.rate(0, move(100)), (None, "undefined"))
        self.assertEqual(self.rate(0), (None, "undefined"))


if __name__ == "__main__":
    unittest.main()
