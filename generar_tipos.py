"""
Escribe los tipos de TypeScript de la página a partir de lo que declara la API (schemas.py y respuestas.py):

    venv\\Scripts\\python generar_tipos.py

No arranca la aplicación ni abre su base de datos. tests/test_contrato.py avisa si el archivo no está al día.
"""
import re
from pathlib import Path

from main import app

OUTPUT = Path(__file__).resolve().parent / "frontend" / "src" / "types" / "api.ts"
HEADER = "// Generado por generar_tipos.py a partir de la API: no lo edites a mano.\n"
# La página manda la copia tal como la leyó del archivo
IGNORED_BODIES = {"/api/import/json"}
# FastAPI describe con 422 los datos no válidos: getErrorMessage lee su texto
IGNORED_STATUS = {"422"}


def type_of(schema: dict) -> str:
    """Tipo de TypeScript de un esquema de OpenAPI."""
    if "$ref" in schema:
        return schema["$ref"].rpartition("/")[2]
    if "const" in schema:
        return _literal(schema["const"])
    if "enum" in schema:
        return " | ".join(_literal(value) for value in schema["enum"])
    if "anyOf" in schema:
        options = schema["anyOf"]
        if any(o.get("type") == "number" for o in options):
            # Un Decimal también se admite escrito como texto: la página manda números
            options = [o for o in options if o.get("type") != "string"]
        return " | ".join(dict.fromkeys(type_of(o) for o in options))
    match schema.get("type"):
        case "string" | "boolean" | "null" as simple:
            return simple
        case "integer" | "number":
            return "number"
        case "array" if "prefixItems" in schema:
            return f"[{', '.join(type_of(item) for item in schema['prefixItems'])}]"
        case "array" if "items" in schema:
            item = type_of(schema["items"])
            return f"({item})[]" if "|" in item else f"{item}[]"
        case "object" if "additionalProperties" in schema and "properties" not in schema:
            value = type_of(schema["additionalProperties"])
            if "propertyNames" in schema:
                return f"Partial<Record<{type_of(schema['propertyNames'])}, {value}>>"
            return f"Record<string, {value}>"
    raise ValueError(f"No sé escribir este esquema en TypeScript: {schema}")


def _literal(value) -> str:
    return f"'{value}'" if isinstance(value, str) else str(value).lower()


def _comment(text: str | None, indent: str = "") -> str:
    if not text:
        return ""
    lines = [line.strip() for line in text.strip().splitlines()]
    if len(lines) == 1:
        return f"{indent}/** {lines[0]} */\n"
    return "".join([f"{indent}/**\n", *(f"{indent} * {line}".rstrip() + "\n" for line in lines), f"{indent} */\n"])


def _declaration(name: str, schema: dict) -> str:
    if "properties" not in schema:
        return f"{_comment(schema.get('description'))}export type {name} = {type_of(schema)};\n"
    required = set(schema.get("required", []))
    fields = "".join(
        f"{_comment(field.get('description'), '  ')}  {key}{'' if key in required else '?'}: {type_of(field)};\n"
        for key, field in schema["properties"].items()
    )
    return f"{_comment(schema.get('description'))}export interface {name} {{\n{fields}}}\n"


def _references(node) -> set[str]:
    return set(re.findall(r"'\$ref': '#/components/schemas/([^']+)'", str(node)))


def typescript() -> str:
    api = app.openapi()
    schemas = api["components"]["schemas"]
    pending = set()
    for path, operations in api["paths"].items():
        for operation in operations.values():
            pending |= _references({s: r for s, r in operation["responses"].items() if s not in IGNORED_STATUS})
            if path not in IGNORED_BODIES:
                pending |= _references(operation.get("requestBody", {}))
    used = set()
    while pending:
        name = pending.pop()
        used.add(name)
        pending |= _references(schemas[name]) - used
    return "\n".join([HEADER, *(_declaration(name, schemas[name]) for name in sorted(used))])


if __name__ == "__main__":
    OUTPUT.write_text(typescript(), encoding="utf-8")
    print(f"Tipos escritos en {OUTPUT}")
