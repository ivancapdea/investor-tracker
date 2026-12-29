"""
Apunta aportaciones y retiradas desde un CSV:

    python importar_aportaciones.py movimientos.csv              -> solo muestra lo que haría
    python importar_aportaciones.py movimientos.csv --guardar    -> las guarda, con una copia previa en backups/

Columnas: identificador, fecha (AAAA-MM-DD, o vacía), tipo (entrada o salida), cantidad, moneda, precio, divisa (EUR o USD),
contraparte (banco, cartera, pago o desconocida), cuenta y nota. Los decimales, con punto. Repetirlo no duplica nada: el
identificador no puede cambiar.
"""
import argparse
import csv
import sys
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from casos_de_uso.aportaciones import import_flows
from database import DEFAULT_PORTFOLIO, backup_database, init_db
from dominio.errores import OperationError
from schemas import Aportacion

ORIGIN = "import:csv"
KINDS = {"entrada": "deposit", "salida": "withdrawal"}
COUNTERPARTIES = {"banco": "bank", "cartera": "own_wallet", "pago": "spending", "desconocida": "unknown"}
# Campo de Aportacion y su columna
COLUMNS = {"day": "fecha", "amount": "cantidad", "symbol": "moneda", "price": "precio", "price_currency": "divisa", "location": "cuenta",
           "note": "nota"}


def read_csv(path: Path) -> list[tuple[str, Aportacion]]:
    """Los movimientos del archivo con su identificador. Lanza ValueError en la primera fila que no sirve."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        missing = {"identificador", "tipo", "contraparte", *COLUMNS.values()} - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Faltan columnas: {', '.join(sorted(missing))}.")
        rows, seen = [], set()
        for number, row in enumerate(reader, start=2):
            if None in row or None in row.values() or any("\n" in value for value in row.values()):
                raise ValueError(f"Fila {number}: le faltan o le sobran columnas, o tiene unas comillas sin cerrar.")
            row = {name: value.strip() for name, value in row.items()}
            external_id = row["identificador"]
            if not external_id or external_id in seen:
                raise ValueError(f"Fila {number}: el identificador está {'repetido' if external_id else 'vacío'}.")
            if row["tipo"] not in KINDS or row["contraparte"] not in COUNTERPARTIES:
                raise ValueError(f"Fila {number}: el tipo o la contraparte no es ninguno de los admitidos.")
            seen.add(external_id)
            values = {field: row[column] for field, column in COLUMNS.items() if row[column]}
            try:
                item = Aportacion(kind=KINDS[row["tipo"]], counterparty=COUNTERPARTIES[row["contraparte"]], **values)
            except ValidationError as e:
                wrong = {COLUMNS.get(str(error["loc"][0]), "") if error["loc"] else "precio" for error in e.errors()}
                raise ValueError(f"Fila {number}: no es válido: {', '.join(sorted(wrong))}.")
            rows.append((external_id, item))
    return rows


def main(argv: list[str] | None = None, show: Callable[[str], None] = print) -> int:
    parser = argparse.ArgumentParser(description="Apunta aportaciones y retiradas desde un CSV.")
    parser.add_argument("csv", type=Path)
    parser.add_argument("--guardar", action="store_true", help="las guarda en la cartera")
    args = parser.parse_args(argv)
    try:
        rows = read_csv(args.csv)
    except (OSError, csv.Error, ValueError) as e:
        show(f"{e} No se ha modificado nada.")
        return 1
    entries = sum(item.kind == "deposit" for _, item in rows)
    show(f"{len(rows)} movimientos: {entries} entradas y {len(rows) - entries} salidas.")
    if not args.guardar:
        show("Simulación: no se ha modificado nada. Añade --guardar para apuntarlos.")
        return 0
    init_db()
    backup = backup_database("pre_aportaciones")
    try:
        done = import_flows(DEFAULT_PORTFOLIO, rows, ORIGIN)
    except OperationError as e:
        show(str(e))
        return 1
    show(f"Guardados: {done.added}. Ya estaban: {done.repeated}. Copia anterior: {backup.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
