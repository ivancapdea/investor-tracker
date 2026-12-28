import React, { useState, useEffect, useMemo } from 'react';
import {
  X,
  Loader2,
  AlertCircle,
  CheckCircle2,
  ArrowUpRight,
  TrendingUp,
  TrendingDown,
  DollarSign,
  Coins,
  Crosshair,
} from 'lucide-react';
import { getErrorMessage, sellInversion } from '../services/api';
import {
  formatAmount,
  formatCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatPrice,
  explainNumber,
  parseNumber,
  parseOptionalNumber,
  parseUnits,
  pnlColor,
  todayIso,
  toInputValue,
} from '../utils/formatters';
import { useDelayedClose } from '../utils/useDelayedClose';
import type { RegistrarVentaPayload } from '../types/investments';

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
  fee_eur: number; // Comisión de compra pendiente de imputar
}

interface SellInvestmentModalProps {
  onClose: () => void;
  onReload: () => void;
  item: SellableItem;
  usdEurRate?: number;
}

export const SellInvestmentModal: React.FC<SellInvestmentModalProps> = ({
  onClose,
  onReload,
  item,
  usdEurRate = 0,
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

  // Cerrar al pulsar Escape
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isSubmitting) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isSubmitting, onClose]);

  // Cálculos en tiempo real de preview
  const preview = useMemo(() => {
    const parsedAmount = item.tipo === 'skin' ? parseUnits(amountSold) : parseNumber(amountSold);
    const parsedPrice = parseNumber(sellPrice);
    const sellFee = parseOptionalNumber(feeEur);

    if (isNaN(parsedAmount) || parsedAmount <= 0 || isNaN(parsedPrice) || parsedPrice < 0 || isNaN(sellFee) || sellFee < 0) {
      return null;
    }

    // Crypto se vende en USD; las skins, en EUR
    const totalRevenueNative = parsedPrice * parsedAmount;
    const totalRevenueEur =
      item.tipo === 'crypto' ? totalRevenueNative * usdEurRate : totalRevenueNative;

    // Mismo cálculo que el backend: la comisión de compra se reparte por unidades vendidas
    const costEur = item.buy_price_eur * parsedAmount + (item.fee_eur * parsedAmount) / item.amount;
    const pnlEur = totalRevenueEur - sellFee - costEur;
    const pnlPercentage = costEur > 0 ? (pnlEur / costEur) * 100 : 0;
    const remainingAmount = Math.max(0, item.amount - parsedAmount);

    return {
      parsedAmount,
      parsedPrice,
      sellFee,
      totalRevenueNative,
      totalRevenueEur,
      pnlEur,
      pnlPercentage,
      remainingAmount,
      isTotalLiquidation: remainingAmount === 0,
    };
  }, [item, amountSold, sellPrice, feeEur, usdEurRate]);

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
      setErrorMessage(`La cantidad a vender supera el saldo disponible (${item.amount}).`);
      return;
    }

    if (item.tipo === 'skin' && (!Number.isInteger(preview.parsedAmount) || preview.parsedAmount < 1)) {
      setErrorMessage('Para skins, la cantidad debe ser un número entero mayor o igual a 1.');
      return;
    }

    const payload: RegistrarVentaPayload = {
      version: item.version,
      amount_sold: preview.parsedAmount,
      sell_price: preview.parsedPrice,
      sold_on: soldOn || null,
      fee_eur: preview.sellFee,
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

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-in fade-in duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) onClose();
      }}
    >
      <div className="relative w-full max-w-lg rounded-2xl bg-zinc-900 border border-zinc-800 shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Cabecera */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-zinc-800 bg-zinc-950/60">
          <div className="flex items-center gap-2.5">
            <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <ArrowUpRight className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-zinc-100">Registrar venta</h2>
              <p className="text-xs text-zinc-400">
                Vende toda la posición o una parte
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            className="p-1.5 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 rounded-lg transition-colors disabled:opacity-50"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Formulario */}
        <form onSubmit={handleSubmit} className="flex-1 overflow-y-auto p-6 space-y-4">
          {errorMessage && (
            <div className="p-3 bg-rose-950/40 border border-rose-900/60 rounded-xl flex items-start gap-2.5 text-xs text-rose-300">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
          )}

          {successMessage && (
            <div className="p-3 bg-emerald-950/40 border border-emerald-900/60 rounded-xl flex items-start gap-2.5 text-xs text-emerald-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <span>{successMessage}</span>
            </div>
          )}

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
                  Coste: {formatPrice(item.buy_price_eur)} por unidad
                </p>
              </div>
            </div>

            <div className="text-right">
              <span className="text-xs text-zinc-400 block">Posición actual</span>
              <span className="text-sm tabular-nums font-bold text-zinc-100">
                {formatAmount(item.amount)} u.
              </span>
            </div>
          </div>

          {/* Cantidad a Vender + Botones Rápidos */}
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-zinc-300">
                Cantidad a vender
              </label>
              <div className="flex items-center gap-1">
                {[25, 50, 75, 100].map((pct) => (
                  <button
                    key={pct}
                    type="button"
                    onClick={() => handleQuickPercent(pct)}
                    className="px-2 py-0.5 text-2xs font-semibold bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-zinc-100 rounded transition-colors"
                  >
                    {pct === 100 ? '100% (Todo)' : `${pct}%`}
                  </button>
                ))}
              </div>
            </div>
            <input
              type={item.tipo === 'skin' ? 'number' : 'text'}
              min={item.tipo === 'skin' ? '1' : undefined}
              step={item.tipo === 'skin' ? '1' : 'any'}
              value={amountSold}
              onChange={(e) => setAmountSold(e.target.value)}
              placeholder={`Máx: ${item.amount}`}
              required
              className="field"
            />
          </div>

          {/* Precio de Venta Unitario */}
          <div>
            <label className="field-label">
              Precio de venta por unidad ({item.tipo === 'crypto' ? '$' : '€'})
            </label>
            <div className="relative">
              {item.tipo === 'crypto' ? (
                <DollarSign className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
              ) : (
                <span className="text-zinc-500 font-semibold absolute left-3 top-2 text-sm">€</span>
              )}
              <input
                type="text"
                value={sellPrice}
                onChange={(e) => setSellPrice(e.target.value)}
                placeholder="0,00"
                required
                className="field pl-9"
              />
            </div>
            {item.current_price > 0 && (
              <p className="mt-1 text-2xs text-zinc-400">
                Precio actual:{' '}
                <span className="tabular-nums text-zinc-300">
                  {formatPrice(item.current_price, item.tipo === 'crypto' ? 'USD' : 'EUR')}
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

          {/* Preview en tiempo real del PnL Realizado */}
          {preview && (
            <div className="p-4 bg-zinc-950 border border-zinc-800/80 rounded-xl space-y-3">
              <div className="flex items-center justify-between text-xs border-b border-zinc-800 pb-2">
                <span className="text-zinc-400">Total a percibir (bruto):</span>
                <span className="tabular-nums font-bold text-zinc-100">
                  {formatCurrency(preview.totalRevenueEur)}
                  {item.tipo === 'crypto' && (
                    <span className="text-zinc-500 font-normal ml-1">
                      ({formatCurrency(preview.totalRevenueNative, 'USD')})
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
                    {formatMaskedPnl(preview.pnlEur, false)}
                  </span>
                  <span
                    className={`text-xs ml-1.5 ${pnlColor(preview.pnlEur)}`}
                  >
                    ({formatMaskedPercentage(preview.pnlPercentage, false)})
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
                  {preview.isTotalLiquidation ? (
                    <span className="text-amber-400 font-semibold">Liquidación total (0 u.)</span>
                  ) : (
                    `${formatAmount(preview.remainingAmount)} u.`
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
      </div>
    </div>
  );
};
