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
import { sellInversion } from '../services/api';
import type { RegistrarVentaPayload } from '../types/investments';
import axios from 'axios';

export interface SellableItem {
  id: number;
  tipo: 'crypto' | 'skin';
  name: string; // Ticker (ej: 'BTC') o market_hash_name
  detail?: string | null; // coin_id o wear
  amount: number;
  buy_price: number; // USD para crypto, EUR para skins
  buy_price_eur: number; // Coste base unitario en EUR
  current_price: number; // USD para crypto, EUR para skins
  current_price_eur: number; // Precio actual en EUR
  fx_rate?: number; // Tipo de cambio EUR / USD
}

interface SellInvestmentModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
  item: SellableItem | null;
}

const TIPO_CAMBIO_USD_EUR = 0.925;

export const SellInvestmentModal: React.FC<SellInvestmentModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
  item,
}) => {
  const [amountSold, setAmountSold] = useState('');
  const [sellPrice, setSellPrice] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  // Inicializar campos al abrir con el item
  useEffect(() => {
    if (item) {
      setErrorMessage(null);
      setSuccessMessage(null);
      setAmountSold('');
      // Pre-rellenar precio sugerido con el precio actual de mercado
      const suggestedPrice = item.current_price > 0 ? item.current_price : (item.buy_price || 0);
      setSellPrice(suggestedPrice > 0 ? suggestedPrice.toString() : '');
    }
  }, [item]);

  // Cerrar al pulsar Escape
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isOpen && !isSubmitting) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, isSubmitting, onClose]);

  // Cálculos en tiempo real de preview
  const preview = useMemo(() => {
    if (!item) return null;

    const parsedAmount = item.tipo === 'skin'
      ? parseInt(amountSold, 10)
      : parseFloat(amountSold.replace(',', '.'));
    const parsedPrice = parseFloat(sellPrice.replace(',', '.'));

    if (isNaN(parsedAmount) || parsedAmount <= 0 || isNaN(parsedPrice) || parsedPrice < 0) {
      return null;
    }

    const fxRate = item.fx_rate || (item.current_price_eur && item.current_price ? (item.current_price_eur / item.current_price) : TIPO_CAMBIO_USD_EUR);

    let sellPriceEur: number;
    let buyPriceEur: number;
    let totalRevenueEur: number;
    let totalRevenueNative: number;

    if (item.tipo === 'crypto') {
      sellPriceEur = parsedPrice * fxRate;
      buyPriceEur = item.buy_price_eur;
      totalRevenueNative = parsedPrice * parsedAmount; // USD
      totalRevenueEur = sellPriceEur * parsedAmount;
    } else {
      sellPriceEur = parsedPrice;
      buyPriceEur = item.buy_price_eur;
      totalRevenueNative = parsedPrice * parsedAmount; // EUR
      totalRevenueEur = totalRevenueNative;
    }

    const costEur = buyPriceEur * parsedAmount;
    const pnlEur = totalRevenueEur - costEur;
    const pnlPercentage = buyPriceEur > 0 ? ((sellPriceEur - buyPriceEur) / buyPriceEur) * 100 : 0;
    const remainingAmount = Math.max(0, item.amount - parsedAmount);

    return {
      parsedAmount,
      parsedPrice,
      sellPriceEur,
      buyPriceEur,
      totalRevenueNative,
      totalRevenueEur,
      pnlEur,
      pnlPercentage,
      remainingAmount,
      isTotalLiquidation: remainingAmount <= (item.tipo === 'crypto' ? 1e-8 : 0),
    };
  }, [item, amountSold, sellPrice]);

  if (!isOpen || !item) return null;

  // Botón rápido de porcentaje
  const handleQuickPercent = (pct: number) => {
    if (!item) return;
    if (pct === 100) {
      setAmountSold(item.amount.toString());
    } else {
      const calculated = (item.amount * (pct / 100));
      if (item.tipo === 'skin') {
        setAmountSold(Math.max(1, Math.floor(calculated)).toString());
      } else {
        // Redondear a decimales razonables
        setAmountSold(calculated.toFixed(6).replace(/\.?0+$/, ''));
      }
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    if (!preview) {
      setErrorMessage('Por favor, introduce una cantidad y un precio de venta válidos.');
      return;
    }

    if (preview.parsedAmount > (item.amount + 1e-9)) {
      setErrorMessage(`La cantidad a vender supera el saldo disponible (${item.amount}).`);
      return;
    }

    if (item.tipo === 'skin' && (!Number.isInteger(preview.parsedAmount) || preview.parsedAmount < 1)) {
      setErrorMessage('Para skins, la cantidad debe ser un número entero mayor o igual a 1.');
      return;
    }

    const payload: RegistrarVentaPayload = {
      amount_sold: preview.parsedAmount,
      sell_price: preview.parsedPrice,
    };

    setIsSubmitting(true);
    try {
      const res = await sellInversion(item.tipo, item.id, payload);
      setSuccessMessage(res.message || 'Venta registrada con éxito.');
      setTimeout(() => {
        onSuccess();
        onClose();
      }, 700);
    } catch (err: unknown) {
      if (axios.isAxiosError(err)) {
        if (!err.response) {
          setErrorMessage('No se pudo conectar con el backend.');
        } else {
          setErrorMessage(
            err.response.data?.detail ||
              `Error ${err.response.status}: no se pudo registrar la venta.`
          );
        }
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage('Ocurrió un error inesperado al procesar la venta.');
      }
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
              <h2 className="text-base font-bold text-zinc-100">Registrar Venta</h2>
              <p className="text-xs text-zinc-400">
                Liquidación parcial o total con registro de PnL Realizado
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
            <div className="p-3 bg-red-950/50 border border-red-500/30 rounded-xl flex items-start gap-2.5 text-xs text-red-200">
              <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
          )}

          {successMessage && (
            <div className="p-3 bg-emerald-950/50 border border-emerald-500/30 rounded-xl flex items-start gap-2.5 text-xs text-emerald-200">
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
                    <span className="px-1.5 py-0.5 text-[10px] font-medium bg-zinc-800 text-zinc-400 rounded">
                      {item.detail}
                    </span>
                  )}
                </div>
                <p className="text-xs text-zinc-400">
                  Coste base: {item.buy_price_eur.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 4 })} €
                </p>
              </div>
            </div>

            <div className="text-right">
              <span className="text-xs text-zinc-400 block">Posición Activa</span>
              <span className="text-sm font-mono font-bold text-zinc-100">
                {item.amount.toLocaleString('es-ES')} u.
              </span>
            </div>
          </div>

          {/* Cantidad a Vender + Botones Rápidos */}
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-zinc-300">
                Cantidad a Vender
              </label>
              <div className="flex items-center gap-1">
                {[25, 50, 75, 100].map((pct) => (
                  <button
                    key={pct}
                    type="button"
                    onClick={() => handleQuickPercent(pct)}
                    className="px-2 py-0.5 text-[10px] font-semibold bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-zinc-100 rounded transition-colors"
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
              className="w-full px-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-emerald-500 font-mono"
            />
          </div>

          {/* Precio de Venta Unitario */}
          <div>
            <label className="block text-xs font-medium text-zinc-300 mb-1">
              Precio Unitario de Venta ({item.tipo === 'crypto' ? '$ USD' : '€ EUR'})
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
                placeholder="0.00"
                required
                className="w-full pl-9 pr-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-emerald-500 font-mono"
              />
            </div>
            {item.current_price > 0 && (
              <p className="mt-1 text-[11px] text-zinc-400">
                Sugerido (precio actual):{' '}
                <span className="font-mono text-zinc-300">
                  {item.current_price.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 6 })}{' '}
                  {item.tipo === 'crypto' ? '$' : '€'}
                </span>
              </p>
            )}
          </div>

          {/* Preview en tiempo real del PnL Realizado */}
          {preview && (
            <div className="p-4 bg-zinc-950 border border-zinc-800/80 rounded-xl space-y-3">
              <div className="flex items-center justify-between text-xs border-b border-zinc-800 pb-2">
                <span className="text-zinc-400">Total a percibir (bruto):</span>
                <span className="font-mono font-bold text-zinc-100">
                  {preview.totalRevenueEur.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €
                  {item.tipo === 'crypto' && (
                    <span className="text-zinc-500 font-normal ml-1">
                      (${preview.totalRevenueNative.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 })})
                    </span>
                  )}
                </span>
              </div>

              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  {preview.pnlEur >= 0 ? (
                    <TrendingUp className="w-4 h-4 text-emerald-400" />
                  ) : (
                    <TrendingDown className="w-4 h-4 text-red-400" />
                  )}
                  <span className="text-xs font-semibold text-zinc-300">PnL Realizado Estimado:</span>
                </div>
                <div className="text-right">
                  <span
                    className={`font-mono font-bold text-sm ${
                      preview.pnlEur >= 0 ? 'text-emerald-400' : 'text-red-400'
                    }`}
                  >
                    {preview.pnlEur >= 0 ? '+' : ''}
                    {preview.pnlEur.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €
                  </span>
                  <span
                    className={`text-xs ml-1.5 font-mono ${
                      preview.pnlPercentage >= 0 ? 'text-emerald-400/90' : 'text-red-400/90'
                    }`}
                  >
                    ({preview.pnlPercentage >= 0 ? '+' : ''}
                    {preview.pnlPercentage.toFixed(2)}%)
                  </span>
                </div>
              </div>

              <div className="flex items-center justify-between text-[11px] pt-1 text-zinc-400">
                <span>Posición restante:</span>
                <span className="font-mono text-zinc-300">
                  {preview.isTotalLiquidation ? (
                    <span className="text-amber-400 font-semibold">Liquidación total (0 u.)</span>
                  ) : (
                    `${preview.remainingAmount.toLocaleString('es-ES')} u.`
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
              className="px-4 py-2 text-xs font-semibold text-zinc-300 hover:text-zinc-100 hover:bg-zinc-800 rounded-xl transition-colors disabled:opacity-50"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={isSubmitting || !preview}
              className="inline-flex items-center gap-2 px-5 py-2 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-500 active:bg-emerald-700 rounded-xl shadow-lg shadow-emerald-900/30 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Registrando Venta...</span>
                </>
              ) : (
                <>
                  <ArrowUpRight className="w-3.5 h-3.5" />
                  <span>Confirmar Venta</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
