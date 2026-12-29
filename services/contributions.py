"""Lo que se ha puesto de verdad y lo que se ha ganado con ello, para enseñarlo."""

from datetime import date
from decimal import Decimal
from typing import Iterable

from dominio.comisiones import MODES
from dominio.libro import CashFlow, Lot, crossings
from dominio.rentabilidad import RealReturn, real_return
from dominio.valoracion import ZERO, percentage


def flow_name(flow: CashFlow) -> str:
    return f"{'Aportación' if flow.data.kind == 'deposit' else 'Retirada'} en {flow.data.symbol}"


def build_flows(flows: Iterable[CashFlow], fx_rate: Decimal) -> list[dict]:
    """Las apuntadas, de la más reciente a la más antigua. Las que no tienen fecha, primero: les falta algo."""
    found = [
        {
            "id": flow.id,
            "version": flow.version,
            "kind": flow.data.kind,
            "day": flow.data.operation_on,
            "symbol": flow.data.symbol,
            "amount": flow.data.quantity,
            "price": flow.data.unit_price,
            "price_currency": flow.data.currency,
            "value_eur": abs(flow.eur(fx_rate)),
            "counterparty": flow.data.counterparty,
            "location": flow.data.location,
            "note": flow.data.note,
            "imported": flow.data.origin != "user",
        }
        for flow in flows
        if not flow.trashed
    ]
    # Al revés antes de ordenar: en un mismo día, primero la última registrada
    return sorted(reversed(found), key=lambda flow: flow["day"] or "9999", reverse=True)


def build_real_return(
    lots: list[Lot], flows: list[CashFlow], summary: dict, trades: list[dict], stablecoins: list[dict], fx_rate: Decimal, today: date
) -> dict:
    """
    {modo: {"total", "crypto", "skins"}}. crypto y total son None si no consta de dónde salió el dinero de alguna
    criptomoneda: sin eso, lo que vale parecería todo ganancia.
    """
    crypto, skins = crossings(lots, flows, fx_rate)
    held = [lot for lot in lots if lot.asset_type == "crypto" and not lot.trashed]
    complete = any(flow.data.kind == "deposit" and not flow.trashed for flow in flows) or not stablecoins and all(lot.data.counterparty for lot in held)
    realized = {kind: sum((t["pnl_eur"] for t in trades if t["asset_type"] == kind), ZERO) for kind in ("crypto", "skin")}

    def of(mode: str) -> dict:
        coins, items = summary[mode]["crypto"], summary[mode]["skins"]
        gains = coins["pnl_eur"] + realized["crypto"], items["pnl_eur"] + realized["skin"]
        values = coins["total_value_eur"], items["total_value_eur"]

        def figures(moved, value: Decimal, recorded: Decimal) -> dict:
            return _figures(real_return(moved, value, recorded, today))

        return {
            "total": figures([*crypto, *skins], sum(values), sum(gains)) if complete else None,
            "crypto": figures(crypto, values[0], gains[0]) if complete else None,
            "skins": figures(skins, values[1], gains[1]),
        }

    return {mode: of(mode) for mode in MODES}


def _figures(real: RealReturn) -> dict:
    return {
        "contributed_eur": real.contributed,
        "withdrawn_eur": real.withdrawn,
        "net_contributed_eur": real.net,
        "unknown_in_eur": real.unknown_in,
        "unknown_out_eur": real.unknown_out,
        "value_eur": real.value,
        "result_eur": real.result,
        "result_percentage": percentage(real.result, real.contributed),
        "worst_case_eur": real.worst_case,
        "unreconciled_eur": real.unreconciled,
        "annual_pct": real.annual_pct,
        "annual_missing": real.annual_missing,
    }


def moved_by_trades(lots: Iterable[Lot], fx_rate: Decimal) -> tuple[Decimal, Decimal]:
    """Lo aportado y lo retirado con compras y ventas de criptomonedas: no está en la lista de aportaciones."""
    moved, _ = crossings(lots, (), fx_rate)
    return sum((c.eur for c in moved if c.eur > 0), ZERO), abs(sum((c.eur for c in moved if c.eur < 0), ZERO))
