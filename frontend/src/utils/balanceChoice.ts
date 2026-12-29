import type { AjusteSaldo, SaldoNuevo, StablecoinBalance, StablecoinSymbol } from '../types/api';
import { isEuroStablecoin } from '../types/investments';
import { explainNumber, parseNumber, toInputValue } from './formatters';

/** 'spend': se paga una compra con el saldo; 'collect': se cobra en él una venta. */
export type BalanceUse = 'spend' | 'collect';

/** El id de un saldo, 'new:USDT' para crear uno o 'none' para no tocar ninguno. */
export type BalanceTarget = string;

const find = (target: BalanceTarget, balances: StablecoinBalance[]) =>
  balances.find((coin) => String(coin.id) === target);

const newSymbol = (target: BalanceTarget) =>
  target.startsWith('new:') ? (target.slice(4) as StablecoinSymbol) : null;

/** Monedas de ese precio que equivalen a un importe, sin el ruido de los decimales de JavaScript. */
const coinsFor = (eur: number, price: number) => Number((eur / price).toFixed(4));

/** El saldo que se propone. Para pagar, el primero en el que hay bastante. */
export function defaultTarget(
  balances: StablecoinBalance[],
  use: BalanceUse,
  eur: number | null
): BalanceTarget {
  const coin =
    use === 'spend' ? balances.find((b) => coinsFor(eur ?? 0, b.price_eur) <= b.amount) : balances[0];
  if (coin) return String(coin.id);
  return use === 'spend' ? 'none' : 'new:USDT';
}

/** Monedas que equivalen a un importe, con el cambio de hoy; vacío si no se sabe. */
export function proposedCoins(
  target: BalanceTarget,
  balances: StablecoinBalance[],
  eur: number | null,
  usdEurRate: number
): string {
  const created = newSymbol(target);
  const price = created ? (isEuroStablecoin(created) ? 1 : usdEurRate) : find(target, balances)?.price_eur;
  if (!eur || !price) return '';
  return toInputValue(coinsFor(eur, price));
}

/** El ajuste que hay que enviar (ninguno con 'none') o qué falta. */
export function readBalance(
  target: BalanceTarget,
  amountText: string,
  balances: StablecoinBalance[],
  use: BalanceUse
): { balance: AjusteSaldo | SaldoNuevo | undefined } | { error: string } {
  if (target === 'none') return { balance: undefined };
  const amount = parseNumber(amountText);
  if (!(amount > 0)) {
    return { error: explainNumber(amountText) ?? 'La cantidad del saldo debe ser mayor que 0.' };
  }
  const symbol = newSymbol(target);
  if (symbol) return { balance: { symbol, amount } };
  const coin = find(target, balances);
  if (!coin) return { error: 'Ese saldo ya no existe. Elige otro.' };
  if (use === 'spend' && amount > coin.amount) {
    return { error: `El saldo de ${coin.symbol} es menor que lo que quieres descontar.` };
  }
  return { balance: { id: coin.id, version: coin.version, amount } };
}
