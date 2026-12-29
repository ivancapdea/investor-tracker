import type { StablecoinBalance } from '../types/api';
import { STABLECOIN_SYMBOLS } from '../types/investments';
import type { BalanceTarget, BalanceUse } from '../utils/balanceChoice';
import { formatMaskedAmount } from '../utils/formatters';

interface BalanceFieldsProps {
  id: string;
  use: BalanceUse;
  balances: StablecoinBalance[];
  target: BalanceTarget;
  amount: string;
  isAnonymized: boolean;
  onTarget: (target: BalanceTarget) => void;
  onAmount: (amount: string) => void;
}

/** Qué saldo de moneda estable cambia con una compra o una venta, y cuánto. */
export function BalanceFields({
  id,
  use,
  balances,
  target,
  amount,
  isAnonymized,
  onTarget,
  onAmount,
}: BalanceFieldsProps) {
  const isSpending = use === 'spend';
  if (isSpending && balances.length === 0) {
    return (
      <p className="mt-2.5 text-2xs text-zinc-400">
        No tienes ningún saldo de moneda estable apuntado, así que no se descuenta nada. Si pagaste con otra
        criptomoneda, registra también su venta.
      </p>
    );
  }
  return (
    <>
      <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor={`${id}-target`} className="field-label">
            {isSpending ? 'Restar de' : 'Sumar a'}
          </label>
          <select
            id={`${id}-target`}
            value={target}
            onChange={(e) => onTarget(e.target.value)}
            className="field cursor-pointer"
          >
            {balances.map((coin) => (
              <option key={coin.id} value={coin.id}>
                {[coin.symbol, formatMaskedAmount(coin.amount, isAnonymized, 2), coin.location]
                  .filter(Boolean)
                  .join(' · ')}
              </option>
            ))}
            {!isSpending &&
              STABLECOIN_SYMBOLS.map((symbol) => (
                <option key={symbol} value={`new:${symbol}`}>
                  Saldo nuevo de {symbol}
                </option>
              ))}
            <option value="none">Ninguno: no cambiar saldos</option>
          </select>
        </div>
        {target !== 'none' && (
          <div>
            <label htmlFor={`${id}-coins`} className="field-label">
              {isSpending ? 'Monedas que se restan' : 'Monedas que se suman'}
            </label>
            <input
              id={`${id}-coins`}
              type="text"
              inputMode="decimal"
              value={amount}
              onChange={(e) => onAmount(e.target.value)}
              className={`field ${isAnonymized ? 'field-private' : ''}`}
            />
          </div>
        )}
      </div>
      <p className="mt-1.5 text-2xs text-zinc-400">
        {target === 'none'
          ? isSpending
            ? 'Elígelo si ya restaste el saldo o si pagaste con otra criptomoneda: en ese caso, registra también su venta.'
            : 'Elígelo si ya sumaste el saldo o si lo cambiaste por otra criptomoneda: en ese caso, registra también su compra.'
          : 'Cantidad calculada con el cambio de hoy. Corrígela si la real es otra.'}
      </p>
    </>
  );
}
