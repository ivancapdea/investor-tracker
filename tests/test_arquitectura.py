"""Cada capa solo usa las que tiene debajo: rutas -> casos de uso -> servicios -> proveedores -> dominio."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Lo único que puede usar dominio/. Una lista de permitidos: así no se cuela ninguna biblioteca nueva
PURE = {"dominio", "collections", "dataclasses", "datetime", "decimal", "enum", "itertools", "json", "math", "re", "statistics", "typing"}
# Lo que leería el reloj: la hora se recibe como dato
CLOCK = {"now", "utcnow", "today"}


def modules(folder: str) -> dict[str, ast.Module]:
    found = {p.relative_to(ROOT).as_posix(): ast.parse(p.read_text(encoding="utf-8")) for p in (ROOT / folder).rglob("*.py")}
    assert found, f"No hay código en {folder}/"
    return found


def imported(tree: ast.Module) -> set[str]:
    """Primer nombre de cada módulo importado, también dentro de una función."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name.partition(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add("dominio" if node.level else node.module.partition(".")[0])
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("__import__", "open"):
            names.add(node.func.id)
    return names


class ArchitectureTests(unittest.TestCase):
    def test_el_dominio_solo_calcula(self):
        for path, tree in modules("dominio").items():
            with self.subTest(path):
                self.assertEqual(imported(tree) - PURE, set())
                self.assertEqual({n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} & CLOCK, set())

    def test_ninguna_capa_usa_las_de_encima(self):
        above = {
            "casos_de_uso": {"fastapi", "starlette", "main", "routers"},
            "services": {"fastapi", "starlette", "main", "routers", "casos_de_uso"},
            "proveedores": {"fastapi", "starlette", "main", "routers", "casos_de_uso", "services", "database", "sqlalchemy", "os"},
        }
        for folder, forbidden in above.items():
            for path, tree in modules(folder).items():
                with self.subTest(path):
                    self.assertEqual(imported(tree) & forbidden, set())

    def test_la_configuracion_se_lee_en_un_solo_sitio(self):
        """demo.py la prepara y notifications.py pasa el entorno a PowerShell; ninguno lee ajustes de la aplicación."""
        allowed = {"configuracion.py", "demo.py", "services/notifications.py"}
        paths = [*ROOT.glob("*.py"), *(p for f in ("routers", "casos_de_uso", "services", "proveedores", "dominio") for p in (ROOT / f).rglob("*.py"))]
        for path in paths:
            name = path.relative_to(ROOT).as_posix()
            with self.subTest(name):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                read = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} & {"getenv", "environ"}
                self.assertTrue(name in allowed or not read | (imported(tree) & {"dotenv"}))

    def test_las_rutas_no_calculan_importes(self):
        for path, tree in modules("routers").items():
            with self.subTest(path):
                math = [n.lineno for n in ast.walk(tree) if isinstance(n, (ast.BinOp, ast.AugAssign))
                        and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div))]
                self.assertEqual(math, [], "Operaciones en estas líneas: van en dominio/")


if __name__ == "__main__":
    unittest.main()
