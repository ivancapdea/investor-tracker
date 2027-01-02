"""
Graba la cartera inventada de demo.py para la demo de un solo archivo, y cómo responde el servidor a una serie de
operaciones: con ellas cartera.test.ts comprueba que los cálculos del navegador dan las mismas cifras.

    venv\\Scripts\\python frontend\\demo\\grabar.py
"""
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

import demo  # noqa: E402  (elige una base de datos temporal)
from fastapi.testclient import TestClient  # noqa: E402
from services import portfolio_service  # noqa: E402

TODAY = date.today().isoformat()
WEEK_AGO = (date.today() - timedelta(days=7)).isoformat()
quotes: dict[tuple[str, str], dict] = {}


def rounded(value):
    """Las cifras, sin los decimales en los que difieren los del servidor y los del navegador."""
    if isinstance(value, float):
        return round(value, 6) + 0.0
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    return [rounded(v) for v in value] if isinstance(value, list) else value


def main() -> None:
    client = TestClient(demo.main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))

    def get(path: str, **params):
        response = client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    def portfolio() -> dict:
        while (data := get("/api/inversiones", passive=True))["refreshing"] or portfolio_service.is_refreshing():
            time.sleep(0.01)
        for item in (*data["cryptos"], *data["skins"]):
            quotes[item["asset_key"], item["asset_name"]] = {
                "type": "crypto" if "coin_id" in item else "skin", "key": item["asset_key"], "name": item["asset_name"],
                "priceEur": item["gross"]["price_eur"], "steamEur": item.get("precio_steam"), "changes": item["price_changes"],
            }
        return data

    def figures() -> dict:
        data = portfolio()
        fields = ("amount", "total_invested_eur", "added_cost_eur", "fee_eur", "buy_price_eur", "buy_date", "new_money")
        return rounded({
            **{k: data[k] for k in ("summary", "real_return", "places", "known_places")},
            "lots": [{"name": i["asset_name"], **{k: i[k] for k in fields if k in i}} for i in (*data["cryptos"], *data["skins"])],
            "stablecoins": [[c["symbol"], c["location"], c["amount"]] for c in data["stablecoins"]],
            "trades": [[t["asset_name"], t["amount_sold"], t["pnl_eur"], t["fees_eur"]] for t in data["realized_trades"]],
            "trash": [[t["asset_name"], t["amount"]] for t in data["trash"]],
            "flows": [[f["kind"], f["amount"], f["value_eur"]] for f in get("/api/aportaciones")["flows"]],
            "transfers": [[t["symbol"], t["sent"], t["fee"], t["origin"], t["destination"]] for t in get("/api/traspasos")["transfers"]],
        })

    first = portfolio()
    data = {
        "day": TODAY, "fx": demo.FX_RATE, "movements": get("/api/export/json")["movements"],
        "balances": [{k: c[k] for k in ("id", "symbol", "amount", "location")} for c in sorted(first["stablecoins"], key=lambda c: c["id"])],
        "alerts": get("/api/alertas"), "news": get("/api/noticias"), "snapshots": get("/api/snapshots"),
    }
    expected = {"portfolio": first, "start": figures(), "steps": []}
    made: list[dict] = []

    def version_of(item: str) -> str:
        now = portfolio()
        entries = (*now["cryptos"], *now["skins"], *now["stablecoins"], *get("/api/aportaciones")["flows"])
        return next(e["version"] for e in entries if str(e["id"]) == item)

    def step(method: str, path: str, body: dict | None = None, versioned: str | None = None) -> None:
        """Las versiones cambian en cada grabación y la demo no las usa: se ponen aquí y no se guardan."""
        sent = json.loads(json.dumps(body)) if body else {}
        if versioned:
            sent["version"] = version_of(versioned)
        if sent.get("balance", {}).get("id"):
            sent["balance"]["version"] = version_of(str(sent["balance"]["id"]))
        response = client.request(method, path, **({"params": sent} if method == "DELETE" else {"json": sent or None}))
        made.append(response.json())
        expected["steps"].append({"method": method, "path": path, "body": body, "id": made[-1].get("trade_id") or made[-1].get("id"), "status": response.status_code, "after": figures()})

    def lot(name: str, position: int = 0) -> str:
        now = portfolio()
        return [i["id"] for i in (*now["cryptos"], *now["skins"]) if i["asset_name"].startswith(name)][position]

    def sell(name: str, position: int = 0, **body) -> None:
        item = lot(name, position)
        kind = "skin" if "|" in name or "Case" in name else "crypto"
        step("POST", f"/api/inversiones/{kind}/{item}/vender", body, item)

    def trade(name: str) -> str:
        return next(t["id"] for t in portfolio()["realized_trades"] if t["asset_name"].startswith(name))

    def moved(symbol: str) -> str:
        return next(t["id"] for t in get("/api/traspasos")["transfers"] if t["symbol"] == symbol)

    usdc, eurc = (next(b["id"] for b in data["balances"] if b["symbol"] == s) for s in ("USDC", "EURC"))
    coin, buy, transfer = "/api/inversiones/crypto", "/api/inversiones", "/api/traspasos"
    step("POST", buy, {"tipo": "crypto", "coin_id": "ada", "symbol": "ADA", "buy_currency": "USD", "amount": 100, "buy_price": 0.5,
                       "buy_date": TODAY, "fee_eur": 0.2, "new_money": True, "location": "kraken"})
    step("POST", buy, {"tipo": "crypto", "coin_id": "sol", "symbol": "SOL", "buy_currency": "EUR", "amount": 1, "buy_price": 120,
                       "buy_date": WEEK_AGO, "fee_eur": 0, "new_money": False, "location": "Ledger", "balance": {"id": eurc, "amount": 120}})
    step("POST", buy, {"tipo": "skin", "market_hash_name": "Revolution Case", "amount": 10, "buy_price": 1, "buy_date": WEEK_AGO})
    sell("SOL", amount_sold=2, sell_price=170, sold_on=WEEK_AGO, fee_eur=0.3, location="Ledger", balance={"id": usdc, "amount": 340})
    step("POST", transfer, {"asset_type": "crypto", "asset_key": "solana", "sent": 1, "received": 0.99, "origin": "KuCoin", "destination": "Ledger"})
    step("POST", transfer, {"asset_type": "crypto", "asset_key": "cardano", "sent": 905.4, "received": 905.4, "origin": None, "destination": "Kraken"})
    step("POST", transfer, {"asset_type": "cash", "asset_key": "USDC", "sent": 100, "received": 99, "origin": "KuCoin", "destination": "Ledger"})
    step("POST", transfer, {"asset_type": "crypto", "asset_key": "litecoin", "sent": 50, "received": 50, "origin": "Kraken", "destination": "Ledger"})
    step("POST", f"{transfer}/{moved('UNI')}/deshacer")
    step("POST", f"{transfer}/{moved('USDC')}/deshacer")
    sell("SOL", amount_sold=1, sell_price=150, fee_eur=0, location="Ledger", to_bank=True)
    step("POST", f"{transfer}/{moved('SOL')}/deshacer")  # ya cuenta en la venta anterior
    sell("Revolution Case", amount_sold=50, sell_price=1.1, sold_on=WEEK_AGO)
    sell("AAVE", amount_sold=2.13, sell_price=190, location="Kraken", to_bank=True)
    sell("LTC", amount_sold=99, sell_price=1)
    for name in ("XTZ", "USP-S"):
        step("POST", f"/api/realized-trades/{trade(name)}/deshacer")
    step("DELETE", f"/api/realized-trades/{trade('Revolution')}")
    step("DELETE", f"{coin}/{lot('DOGE')}", {}, lot("DOGE"))
    step("DELETE", f"{coin}/{lot('SOL')}", {}, lot("SOL"))  # tiene ventas
    doge = portfolio()["trash"][0]["id"]
    step("POST", f"/api/papelera/{doge}/restaurar")
    step("DELETE", f"{coin}/{doge}", {}, doge)
    step("DELETE", f"/api/papelera/{doge}")
    step("PUT", f"{coin}/{lot('LTC')}", {"amount": 6, "buy_price": 80, "buy_date": WEEK_AGO, "fee_eur": 1, "new_money": True}, lot("LTC"))
    change = {"amount": 1, "buy_price": 100, "buy_date": demo.day_of(6).date().isoformat(), "fee_eur": 1}
    step("PUT", f"{coin}/{lot('SOL')}", change, lot("SOL"))  # cambia el beneficio de sus ventas: hay que confirmarlo
    step("PUT", f"{coin}/{lot('SOL')}", {**change, "confirm_sales_change": True}, lot("SOL"))
    flow = {"kind": "deposit", "day": TODAY, "amount": 200, "symbol": "EUR", "price": 1, "price_currency": "EUR", "counterparty": "bank"}
    step("POST", "/api/aportaciones", {**flow, "location": "Kraken"})
    added = made[-1]["id"]
    step("PUT", f"/api/aportaciones/{added}", {**flow, "amount": 250, "day": WEEK_AGO, "counterparty": "unknown"}, added)
    step("DELETE", f"/api/aportaciones/{added}", {}, added)
    step("POST", "/api/estables", {"symbol": "USDT", "amount": 50, "location": "kucoin", "external": True})
    step("PUT", f"/api/estables/{usdc}", {"symbol": "USDC", "amount": 300, "location": "KuCoin", "external": True}, str(usdc))
    step("DELETE", f"/api/estables/{eurc}", {"external": False}, str(eurc))

    # Al final: así están también las que solo aparecen al deshacer una venta
    data["quotes"] = [quotes[key] for key in sorted(quotes)]
    data["histories"] = {f"{q['type']}/{q['key']}": demo_history(q["key"]) for q in data["quotes"]}
    for name, content in (("datos", data), ("esperado", expected)):
        text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
        (HERE / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"{name}.json: {len(text) // 1024} KB")
    print([s["status"] for s in expected["steps"]])


def demo_history(key: str) -> list[float]:
    """El precio de cada día, hasta hoy."""
    return demo.PRICES[key]


if __name__ == "__main__":
    demo.replace_network()
    try:
        demo.fill_database()
        demo.news.start_refresh()
        while demo.news.is_refreshing():
            time.sleep(0.01)
        main()
    finally:
        demo.database.engine.dispose()
        demo.TEMP.cleanup()
