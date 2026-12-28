"""El contrato entre el servidor y la página: lo que declara cada ruta y los tipos de TypeScript que salen de ahí."""
import unittest
from decimal import Decimal
from pathlib import Path

from tests.base import main

import generar_tipos
import respuestas

# Descargan un archivo
FILES = {"/api/export/json", "/api/export/csv"}


class ContractTests(unittest.TestCase):
    def test_cada_ruta_declara_su_respuesta(self):
        for path, operations in main.app.openapi()["paths"].items():
            if path in FILES:
                continue
            for method, operation in operations.items():
                with self.subTest(f"{method} {path}"):
                    success = next(r for status, r in operation["responses"].items() if status.startswith("2"))
                    self.assertIn("$ref", str(success["content"]["application/json"]["schema"]))

    def test_los_tipos_de_la_pagina_estan_al_dia(self):
        saved = generar_tipos.OUTPUT.read_text(encoding="utf-8")
        self.assertEqual(saved, generar_tipos.typescript(), "Ejecuta: venv\\Scripts\\python generar_tipos.py")

    def test_un_importe_sale_como_numero(self):
        coin = respuestas.StablecoinBalance(
            id=1, version="v", symbol="USDT", amount=Decimal("12.5"), location=None, price_eur=Decimal("0.9"), value_eur=Decimal("11.25")
        )
        self.assertIn('"amount":12.5', coin.model_dump_json())

    def test_un_dato_sin_declarar_no_pasa_inadvertido(self):
        with self.assertRaises(ValueError):
            respuestas.Message(message="Hecho.", otro=1)


class TypeScriptTests(unittest.TestCase):
    def check(self, schema: dict, expected: str):
        self.assertEqual(generar_tipos.type_of(schema), expected)

    def test_tipos_simples(self):
        self.check({"type": "string"}, "string")
        self.check({"type": "integer"}, "number")
        self.check({"type": "boolean"}, "boolean")
        self.check({"enum": ["a", "b"], "type": "string"}, "'a' | 'b'")
        self.check({"const": 2}, "2")
        self.check({"$ref": "#/components/schemas/Cosa"}, "Cosa")

    def test_puede_faltar(self):
        self.check({"anyOf": [{"type": "string"}, {"type": "null"}]}, "string | null")

    def test_un_decimal_de_entrada_se_envia_como_numero(self):
        self.check({"anyOf": [{"type": "number", "minimum": 0}, {"type": "string", "pattern": r"^\d+$"}]}, "number")

    def test_listas_y_diccionarios(self):
        self.check({"type": "array", "items": {"anyOf": [{"type": "string"}, {"type": "null"}]}}, "(string | null)[]")
        self.check({"type": "array", "prefixItems": [{"type": "string"}, {"type": "number"}]}, "[string, number]")
        self.check({"type": "object", "additionalProperties": {"type": "number"}}, "Record<string, number>")
        self.check(
            {"type": "object", "propertyNames": {"enum": ["1d", "7d"]}, "additionalProperties": {"type": "number"}},
            "Partial<Record<'1d' | '7d', number>>",
        )

    def test_algo_que_no_sabe_traducir(self):
        with self.assertRaises(ValueError):
            generar_tipos.type_of({"allOf": []})


if __name__ == "__main__":
    unittest.main()
