import { useState } from 'react';
import type { StablecoinBalance } from '../types/api';
import { defaultTarget, proposedCoins, readBalance, type BalanceTarget, type BalanceUse } from './balanceChoice';

/** El saldo que cambia con una compra o una venta de `eur` euros: propone cuál y cuánto hasta que se corrige. */
export function useBalanceChoice(
  balances: StablecoinBalance[],
  use: BalanceUse,
  eur: number | null,
  usdEurRate: number
) {
  const [chosen, setChosen] = useState<BalanceTarget | null>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const target = chosen ?? defaultTarget(balances, use, eur);
  const amount = typed ?? proposedCoins(target, balances, eur, usdEurRate);

  const choose = (next: BalanceTarget | null) => {
    setChosen(next);
    setTyped(null); // la cantidad depende de la moneda
  };
  return {
    fields: { use, balances, target, amount, onTarget: choose, onAmount: setTyped },
    read: () => readBalance(target, amount, balances, use),
    reset: () => choose(null),
  };
}
