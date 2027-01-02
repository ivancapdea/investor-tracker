import React, { useState, useMemo } from 'react';
import {
  Loader2,
  ArrowUpRight,
  TrendingUp,
  TrendingDown,
  DollarSign,
  Coins,
  Crosshair,
} from 'lucide-react';
import { BalanceFields } from './BalanceFields';
import { ChoiceField } from './ChoiceField';
import { FormMessage } from './FormMessage';
import { Modal } from './Modal';
import { getErrorMessage, sellInversion } from '../services/api';
import {
  formatMaskedAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatMaskedPrice,
  explainNumber,
  parseNumber,
  parseOptionalNumber,
  parseUnits,
  pnlColor,
  todayIso,
  toInputValue,
} from '../utils/formatters';
import { estimateSale } from '../utils/saleEstimate';
import { useBalanceChoice } from '../utils/useBalanceChoice';
import { useDelayedClose } from '../utils/useDelayedClose';
import { placeName, proposedPlace, takesFromElsewhere, type PlacedAmount } from '../features/transfers/places';
import type { RegistrarVenta, StablecoinBalance } from '../types/api';

const INCOMES = [
  { value: 'balance', label: 'Sigue en el exchange', hint: 'Como saldo de una moneda estable' },
  { value: 'bank', label: 'En mi banco', hint: 'Cuenta como dinero retirado' },
] as const;

export interface SellableItem {
  id: string;
  version: string;
  tipo: 'crypto' | 'skin';
  name: string; // Ticker (ej: 'BTC') o market_hash_name
  detail?: string | null; // coin_id o wear
  amount: number;
  buy_price: number; // USD para crypto, EUR para skins
  buy_price_eur: number; // Coste base unitario en EUR
  current_price: number; // USD para crypto, EUR para skins
  buy_date: string | null;
  added_cost_eur: number; // Comisiones de compra y de traspasos pendientes de imputar
  /** Dónde está la moneda, si se sabe, y de dónde se ha pedido vender. */
  places?: PlacedAmount[];
  place?: string | null;
}

interface SellInvestmentModalProps {
  onClose: () => void;
  onReload: () => void;
  item: SellableItem;
  usdEurRate?: number;
  /** Saldos en los que se puede cobrar. */
  stablecoins: StablecoinBalance[];
  isAnonymized: boolean;
}

export const SellInvestmentModal: React.FC<SellInvestmentModalProps> = ({
  onClose,
  onReload,
  item,
  usdEurRate = 0,
  stablecoins,
  isAnonymized,
}) => {
  const [amountSold, setAmountSold] = useState('');
  // Precio sugerido: el actual de mercado o, si no hay, el de compra
  const [sellPrice, setSellPrice] = useState(() => {
    const suggested = item.current_price > 0 ? item.current_price : item.buy_price;
    return suggested > 0 ? toInputValue(suggested) : '';
  });
  const [soldOn, setSoldOn] = useState(todayIso);
  const [feeEur, setFeeEur] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const delayedClose = useDelayedClose();

  // Cálculos en tiempo real de preview
  const preview = useMemo(() => {
    const parsedAmount = item.tipo === 'skin' ? parseUnits(amountSold) : parseNumber(amountSold);
    const parsedPrice = parseNumber(sellPrice);
    const sellFee = parseOptionalNumber(feeEur);

    if (isNaN(parsedAmount) || parsedAmount <= 0 || isNaN(parsedPrice) || parsedPrice < 0 || isNaN(sellFee) || sellFee < 0) {
      return null;
    }

    const estimate = estimateSale(
      item,
      { amount: parsedAmount, price: parsedPrice, feeEur: sellFee },
      usdEurRate
    );
    return { parsedAmount, parsedPrice, sellFee, ...estimate };
  }, [item, amountSold, sellPrice, feeEur, usdEurRate]);

  const places = item.places ?? [];
  const [chosenPlace, setChosenPlace] = useState<string | null | undefined>(item.place);
  const place = chosenPlace === undefined ? proposedPlace(places, parseNumber(amountSold)) : chosenPlace;

  const [income, setIncome] = useState<'balance' | 'bank' | ''>('');
  const received = preview ? preview.receivedEur - preview.sellFee : 0;
  const balanceChoice = useBalanceChoice(stablecoins, 'collect', received > 0 ? received : null, usdEurRate);

  // Botón rápido de porcentaje
  const handleQuickPercent = (pct: number) => {
    if (pct === 100) {
      setAmountSold(toInputValue(item.amount));
    } else {
      const calculated = (item.amount * (pct / 100));
      if (item.tipo === 'skin') {
        setAmountSold(Math.max(1, Math.floor(calculated)).toString());
      } else {
        // Redondear a decimales razonables
        setAmountSold(toInputValue(Number(calculated.toFixed(8))));
      }
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    if (!preview) {
      setErrorMessage(
        explainNumber(amountSold) ??
          explainNumber(sellPrice) ??
          explainNumber(feeEur) ??
          'Por favor, introduce una cantidad y un precio de venta válidos.'
      );
      return;
    }

    if (preview.parsedAmount > item.amount) {
      const available = formatMaskedAmount(item.amount, isAnonymized);
      setErrorMessage(`La cantidad a vender supera el saldo disponible (${available}).`);
      return;
    }

    if (item.tipo === 'skin' && (!Number.isInteger(preview.parsedAmount) || preview.parsedAmount < 1)) {
      setErrorMessage('Para skins, la cantidad debe ser un número entero mayor o igual a 1.');
      return;
    }

    if (item.tipo === 'crypto' && !income) {
      setErrorMessage('Indica dónde está el dinero de la venta.');
      return;
    }
    const collected = income === 'balance' ? balanceChoice.read() : { balance: undefined };
    if ('error' in collected) {
      setErrorMessage(collected.error);
      return;
    }

    const payload: RegistrarVenta = {
      version: item.version,
      amount_sold: preview.parsedAmount,
      sell_price: preview.parsedPrice,
      sold_on: soldOn || null,
      fee_eur: preview.sellFee,
      to_bank: income === 'bank',
      balance: collected.balance,
      location: place,
    };

    setIsSubmitting(true);
    try {
      const res = await sellInversion(item.tipo, item.id, payload);
      setSuccessMessage(res.message || 'Venta registrada con éxito.');
      onReload();
      delayedClose.schedule(onClose, res.warning);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo registrar la venta.'));
      onReload(); // puede fallar porque lo que muestra la página es antiguo
    } finally {
      setIsSubmitting(false);
    }
  };

  const privateField = isAnonymized ? 'field-private' : '';

  return (
    <Modal
      title="Registrar venta"
      subtitle="Vende toda la posición o una parte"
      icon={ArrowUpRight}
      isBusy={isSubmitting}
      onClose={onClose}
    >
      {/* Formulario */}
      <form onSubmit={handleSubmit} className="flex-1 overflow-y-auto p-6 space-y-4">
        {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}

        {successMessage && <FormMessage kind="success">{successMessage}</FormMessage>}

        {/* Tarjeta de Posición Seleccionada */}
        <div className="p-3.5 bg-zinc-950/80 border border-zinc-800 rounded-xl flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-zinc-800 flex items-center justify-center text-zinc-300">
              {item.tipo === 'crypto' ? <Coins className="w-5 h-5" /> : <Crosshair className="w-5 h-5" />}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold text-zinc-100">{item.name}</span>
                {item.detail && (
                  <span className="px-1.5 py-0.5 text-2xs font-medium bg-zinc-800 text-zinc-400 rounded">
                    {item.detail}
                  </span>
                )}
              </div>
              <p className="text-xs text-zinc-400">
                Coste: {formatMaskedPrice(item.buy_price_eur, isAnonymized)} por unidad
              </p>
            </div>
          </div>

          <div className="text-right">
            <span className="text-xs text-zinc-400 block">Posición actual</span>
            <span className="text-sm tabular-nums font-bold text-zinc-100">
              {formatMaskedAmount(item.amount, isAnonymized)} u.
            </span>
          </div>
        </div>

        {/* Cantidad a Vender + Botones Rápidos */}
        <div>
          <div className="flex items-center justify-between mb-1">
            <label htmlFor="sell-amount" className="text-xs font-medium text-zinc-300">
              Cantidad a vender
            </label>
            <div className="flex items-center gap-1">
              {[25, 50, 75, 100].map((pct) => (
                <button
                  key={pct}
                  type="button"
                  aria-label={`Vender el ${pct} %`}
                  onClick={() => handleQuickPercent(pct)}
                  className="px-2 py-0.5 text-2xs font-semibold bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-zinc-100 rounded transition-colors"
                >
                  {pct === 100 ? '100% (Todo)' : `${pct}%`}
                </button>
              ))}
            </div>
          </div>
          <input
            id="sell-amount"
            data-autofocus
            type={item.tipo === 'skin' ? 'number' : 'text'}
            min={item.tipo === 'skin' ? '1' : undefined}
            step={item.tipo === 'skin' ? '1' : 'any'}
            value={amountSold}
            onChange={(e) => setAmountSold(e.target.value)}
            placeholder={`Máx: ${formatMaskedAmount(item.amount, isAnonymized)}`}
            required
            className={`field ${privateField}`}
          />
        </div>

        {places.length > 1 && (
          <div>
            <label htmlFor="sell-place" className="field-label">
              ¿De dónde sale?
            </label>
            <select
              id="sell-place"
              className="field cursor-pointer"
              value={place ?? ''}
              onChange={(e) => setChosenPlace(e.target.value || null)}
            >
              {!places.some((p) => p.place === null) && <option value="">Sin indicar</option>}
              {places.map(({ place: name, amount }) => (
                <option key={name} value={name ?? ''}>
                  {placeName(name)} · {formatMaskedAmount(amount, isAnonymized, 6)}
                </option>
              ))}
            </select>
            {takesFromElsewhere(places, place, parseNumber(amountSold)) && (
              <p className="mt-1.5 text-xs text-zinc-400">Lo que falte ahí se descontará de donde más haya.</p>
            )}
          </div>
        )}

        {/* Precio de Venta Unitario */}
        <div>
          <label htmlFor="sell-price" className="field-label">
            Precio de venta por unidad ({item.tipo === 'crypto' ? '$' : '€'})
          </label>
          <div className="relative">
            {item.tipo === 'crypto' ? (
              <DollarSign className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
            ) : (
              <span className="text-zinc-500 font-semibold absolute left-3 top-2 text-sm">€</span>
            )}
            <input
              id="sell-price"
              type="text"
              value={sellPrice}
              onChange={(e) => setSellPrice(e.target.value)}
              placeholder="0,00"
              required
              className={`field pl-9 ${privateField}`}
            />
          </div>
          {item.current_price > 0 && (
            <p className="mt-1 text-2xs text-zinc-400">
              Precio actual:{' '}
              <span className="tabular-nums text-zinc-300">
                {formatMaskedPrice(item.current_price, isAnonymized, item.tipo === 'crypto' ? 'USD' : 'EUR')}
              </span>
            </p>
          )}
        </div>

        {/* Fecha y comisión de venta */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="sell-date" className="field-label">
              Fecha de venta
            </label>
            <input
              id="sell-date"
              type="date"
              min={item.buy_date || undefined}
              max={todayIso()}
              value={soldOn}
              onChange={(e) => setSoldOn(e.target.value)}
              className="field"
            />
          </div>
          <div>
            <label htmlFor="sell-fee" className="field-label">
              Comisión total (€)
            </label>
            <input
              id="sell-fee"
              type="text"
              inputMode="decimal"
              value={feeEur}
              onChange={(e) => setFeeEur(e.target.value)}
              placeholder="0,00"
              className="field"
            />
          </div>
        </div>

        {item.tipo === 'crypto' && (
          <ChoiceField
            id="sell-income"
            question="¿Dónde está el dinero de la venta?"
            choices={INCOMES}
            value={income}
            onChange={setIncome}
          >
            {income === 'balance' && (
              <BalanceFields id="sell-balance" isAnonymized={isAnonymized} {...balanceChoice.fields} />
            )}
          </ChoiceField>
        )}

        {/* Preview en tiempo real del PnL Realizado */}
        {preview && (
          <div className="p-4 bg-zinc-950 border border-zinc-800/80 rounded-xl space-y-3">
            <div className="flex items-center justify-between text-xs border-b border-zinc-800 pb-2">
              <span className="text-zinc-400">Total a percibir (bruto):</span>
              <span className="tabular-nums font-bold text-zinc-100">
                {formatMaskedCurrency(preview.receivedEur, isAnonymized)}
                {item.tipo === 'crypto' && (
                  <span className="text-zinc-500 font-normal ml-1">
                    ({formatMaskedCurrency(preview.received, isAnonymized, 'USD')})
                  </span>
                )}
              </span>
            </div>

            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                {preview.pnlEur >= 0 ? (
                  <TrendingUp className="w-4 h-4 text-emerald-400" />
                ) : (
                  <TrendingDown className="w-4 h-4 text-rose-400" />
                )}
                <span className="text-xs font-semibold text-zinc-300">PnL estimado:</span>
              </div>
              <div className="text-right">
                <span
                  className={`font-bold text-sm ${pnlColor(preview.pnlEur)}`}
                >
                  {formatMaskedPnl(preview.pnlEur, isAnonymized)}
                </span>
                <span
                  className={`text-xs ml-1.5 ${pnlColor(preview.pnlEur)}`}
                >
                  ({formatMaskedPercentage(preview.pnlPercentage, isAnonymized)})
                </span>
              </div>
            </div>

            {item.tipo === 'crypto' && soldOn && soldOn !== todayIso() && (
              <p className="text-2xs text-zinc-500">
                Estimado con el cambio USD/EUR actual. Al guardar se usará el del día de la venta.
              </p>
            )}

            <div className="flex items-center justify-between text-2xs pt-1 text-zinc-400">
              <span>Posición restante:</span>
              <span className="tabular-nums text-zinc-300">
                {preview.remaining === 0 ? (
                  <span className="text-amber-400 font-semibold">Liquidación total (0 u.)</span>
                ) : (
                  `${formatMaskedAmount(preview.remaining, isAnonymized)} u.`
                )}
              </span>
            </div>
          </div>
        )}

        {/* Botones de acción */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-zinc-800">
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            className="btn-secondary"
          >
            Cancelar
          </button>
          <button
            type="submit"
            disabled={isSubmitting || !preview || successMessage !== null}
            className="btn-primary"
          >
            {isSubmitting ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Guardando...</span>
              </>
            ) : (
              <>
                <ArrowUpRight className="w-3.5 h-3.5" />
                <span>Confirmar venta</span>
              </>
            )}
          </button>
        </div>
      </form>
    </Modal>
  );
};
