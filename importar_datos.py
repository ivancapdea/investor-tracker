"""
Importa la cartera desde el CSV original de Google Sheets.

    python importar_datos.py                  -> solo muestra qué importaría
    python importar_datos.py --reemplazar     -> sustituye las posiciones actuales

Antes de escribir hace una copia en backups/. Si el CSV falta o no contiene
posiciones, no se toca la base de datos.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

from database import init_db, backup_database, SessionLocal, CryptoInvestment, SkinInvestment

CSV_NAME = "Copia_de_CSGO_Investments_STEAM_MARKET.csv"
DEFAULT_CSV = Path(__file__).resolve().parent / "exclude" / CSV_NAME

VALID_TICKERS = {
    "BTC", "ETH", "LINK", "RUNE", "DOT", "XRP", "HBAR", "SONIC", "DAG",
    "VRA", "NEAR", "AVAX", "RENDER", "ONDO", "XLM", "ASTER", "HYPE",
}


def parse_amount(raw: str) -> float:
    """Cantidades: la coma es siempre separador decimal."""
    return float(raw.strip().replace(",", "."))


def parse_price(raw: str) -> float:
    """Precios en formato '1,234.56', '1.234,56', '12,50' o '12.50', con o sin símbolo de moneda."""
    value = re.sub(r"[€$\s]", "", raw)
    if "," in value and "." in value:
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+", value):
        value = value.replace(",", "")
    else:
        value = value.replace(",", ".")
    return float(value)


def read_csv(path: Path) -> tuple[list[dict], list[dict]]:
    """Devuelve (skins, criptos) sin tocar la base de datos."""
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        rows = list(csv.reader(f))

    skins: list[dict] = []
    cryptos: list[dict] = []

    def add_crypto(row, ticker, amount_col, price_col, require_positive):
        try:
            amount = parse_amount(row[amount_col]) if row[amount_col].strip() else 0.0
            price = parse_price(row[price_col]) if row[price_col].strip() else 0.0
        except ValueError:
            return
        if amount <= 0 or (require_positive and price <= 0):
            return
        cryptos.append(dict(coin_id=ticker.lower(), symbol=ticker, amount=amount, buy_price=price))

    for idx, r in enumerate(rows):
        if idx == 0:
            continue

        # Skins (columnas izquierdas)
        if len(r) >= 6:
            name = r[2].strip()
            is_number = name.replace(".", "", 1).isnumeric()
            if name and name not in ("nan", "Item") and not is_number and not name.startswith("http"):
                try:
                    amount = int(parse_amount(r[4])) if r[4].strip() else 1
                    price = parse_price(r[5]) if r[5].strip() else 0.0
                    if amount >= 1:
                        skins.append(dict(market_hash_name=name, amount=amount, buy_price=price))
                except ValueError:
                    pass

        # Criptomonedas de la tabla principal (columna 13)
        if len(r) >= 17 and r[13].strip() in VALID_TICKERS:
            add_crypto(r, r[13].strip(), 14, 16, require_positive=False)

        # Criptomonedas en tablas secundarias desplazadas
        for i, value in enumerate(r):
            if value.strip() in VALID_TICKERS and i != 13 and i + 2 < len(r):
                add_crypto(r, value.strip(), i + 1, i + 2, require_positive=True)

        # Filas sueltas al final del CSV
        if idx >= 169 and len(r) >= 4 and r[0].strip() in VALID_TICKERS:
            add_crypto(r, r[0].strip(), 1, 3, require_positive=True)

    return skins, cryptos


def replace_positions(skins: list[dict], cryptos: list[dict]) -> None:
    """Sustituye las posiciones en una única transacción: o se aplica todo o nada."""
    init_db()
    backup_database("pre_importacion")
    with SessionLocal.begin() as session:
        session.query(CryptoInvestment).delete()
        session.query(SkinInvestment).delete()
        session.add_all([SkinInvestment(**s) for s in skins])
        session.add_all([CryptoInvestment(**c) for c in cryptos])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Importa la cartera desde el CSV original.")
    parser.add_argument("csv", nargs="?", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--reemplazar", action="store_true", help="sustituye las posiciones actuales")
    args = parser.parse_args(argv)

    if not args.csv.is_file():
        print(f"Error: no se encontró '{args.csv}'. No se ha modificado nada.")
        return 1

    skins, cryptos = read_csv(args.csv)
    print(f"Encontradas {len(skins)} skins y {len(cryptos)} criptomonedas en '{args.csv.name}'.")
    if not skins and not cryptos:
        print("El CSV no contiene posiciones. No se ha modificado nada.")
        return 1
    if not args.reemplazar:
        print("Simulación: no se ha modificado nada. Añade --reemplazar para sustituir la cartera actual.")
        return 0

    replace_positions(skins, cryptos)
    print("Importación completada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
