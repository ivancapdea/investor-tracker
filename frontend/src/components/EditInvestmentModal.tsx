import React, { useState, useEffect } from 'react';
import {
  X,
  Loader2,
  AlertCircle,
  CheckCircle2,
  Edit3,
  DollarSign,
  Coins,
  Crosshair,
} from 'lucide-react';
import { updateInversion } from '../services/api';
import type { EditarInversionPayload } from '../types/investments';
import axios from 'axios';

export interface EditableItem {
  id: number;
  tipo: 'crypto' | 'skin';
  symbol?: string;
  coin_id?: string;
  market_hash_name?: string;
  wear?: string | null;
  float_value?: number | null;
  amount: number;
  buy_price: number; // USD para crypto, EUR para skins
  buy_price_eur?: number;
}

interface EditInvestmentModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
  item: EditableItem | null;
}

const CS_WEARS = [
  { value: 'Factory New', label: 'Factory New (FN)' },
  { value: 'Minimal Wear', label: 'Minimal Wear (MW)' },
  { value: 'Field-Tested', label: 'Field-Tested (FT)' },
  { value: 'Well-Worn', label: 'Well-Worn (WW)' },
  { value: 'Battle-Scarred', label: 'Battle-Scarred (BS)' },
  { value: '', label: 'Sin desgaste (Cápsulas, Cajas, Stickers)' },
];

const TIPO_CAMBIO_USD_EUR = 0.925;

export const EditInvestmentModal: React.FC<EditInvestmentModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
  item,
}) => {
  // Estados para Crypto
  const [symbol, setSymbol] = useState('');
  const [coinId, setCoinId] = useState('');
  const [cryptoAmount, setCryptoAmount] = useState('');
  const [cryptoBuyPriceUsd, setCryptoBuyPriceUsd] = useState('');

  // Estados para Skin
  const [marketHashName, setMarketHashName] = useState('');
  const [wear, setWear] = useState('Field-Tested');
  const [floatValue, setFloatValue] = useState('');
  const [skinAmount, setSkinAmount] = useState('1');
  const [skinBuyPriceEur, setSkinBuyPriceEur] = useState('');

  // Estados de control
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  // Inicializar formulario cuando cambia el item
  useEffect(() => {
    if (item) {
      setErrorMessage(null);
      setSuccessMessage(null);

      if (item.tipo === 'crypto') {
        setSymbol(item.symbol || '');
        setCoinId(item.coin_id || '');
        setCryptoAmount(item.amount.toString());
        setCryptoBuyPriceUsd(item.buy_price.toString());
      } else {
        setMarketHashName(item.market_hash_name || '');
        setWear(item.wear || '');
        setFloatValue(item.float_value !== null && item.float_value !== undefined ? item.float_value.toString() : '');
        setSkinAmount(item.amount.toString());
        setSkinBuyPriceEur(item.buy_price.toString());
      }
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

  if (!isOpen || !item) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    if (item.tipo === 'crypto') {
      const amountNum = parseFloat(cryptoAmount.replace(',', '.'));
      if (isNaN(amountNum) || amountNum <= 0) {
        setErrorMessage('La cantidad debe ser mayor que 0.');
        return;
      }
      const buyPriceNum = parseFloat(cryptoBuyPriceUsd.replace(',', '.'));
      if (isNaN(buyPriceNum) || buyPriceNum < 0) {
        setErrorMessage('El precio de compra unitario en USD debe ser 0 o superior.');
        return;
      }
      if (!symbol.trim()) {
        setErrorMessage('El símbolo de la moneda no puede estar vacío.');
        return;
      }

      const payload: EditarInversionPayload = {
        amount: amountNum,
        buy_price: buyPriceNum,
        symbol: symbol.trim().toUpperCase(),
        coin_id: coinId.trim().toLowerCase() || undefined,
      };

      await sendUpdate(payload);
    } else {
      const amountNum = parseInt(skinAmount, 10);
      if (isNaN(amountNum) || amountNum <= 0) {
        setErrorMessage('La cantidad de items debe ser un número entero mayor o igual a 1.');
        return;
      }
      const buyPriceNum = parseFloat(skinBuyPriceEur.replace(',', '.'));
      if (isNaN(buyPriceNum) || buyPriceNum < 0) {
        setErrorMessage('El precio de compra unitario en EUR debe ser 0 o superior.');
        return;
      }
      if (!marketHashName.trim()) {
        setErrorMessage('El nombre del item de Steam no puede estar vacío.');
        return;
      }

      let parsedFloat: number | null = null;
      if (floatValue.trim()) {
        const f = parseFloat(floatValue.replace(',', '.'));
        if (isNaN(f) || f < 0 || f > 1) {
          setErrorMessage('El float value debe estar comprendido entre 0.0000 y 1.0000.');
          return;
        }
        parsedFloat = f;
      }

      const payload: EditarInversionPayload = {
        amount: amountNum,
        buy_price: buyPriceNum,
        market_hash_name: marketHashName.trim(),
        wear: wear.trim() || null,
        float_value: parsedFloat,
      };

      await sendUpdate(payload);
    }
  };

  const sendUpdate = async (payload: EditarInversionPayload) => {
    setIsSubmitting(true);
    try {
      const res = await updateInversion(item.tipo, item.id, payload);
      setSuccessMessage(res.message || 'Posición actualizada correctamente.');
      setTimeout(() => {
        onSuccess();
        onClose();
      }, 700);
    } catch (err: unknown) {
      if (axios.isAxiosError(err)) {
        if (!err.response) {
          setErrorMessage('No se pudo conectar con el servidor backend.');
        } else {
          setErrorMessage(
            err.response.data?.detail ||
              `Error ${err.response.status}: no se pudo actualizar la posición.`
          );
        }
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage('Ocurrió un error inesperado al actualizar la posición.');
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
            <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-blue-500/10 text-blue-400 border border-blue-500/20">
              <Edit3 className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-zinc-100">
                Editar Posición ({item.tipo === 'crypto' ? 'Criptomoneda' : 'CS Skin'})
              </h2>
              <p className="text-xs text-zinc-400">
                Ajusta las cantidades, costes de adquisición o datos de identificación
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

          {item.tipo === 'crypto' ? (
            <>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-zinc-300 mb-1">
                    Símbolo / Ticker
                  </label>
                  <div className="relative">
                    <Coins className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      value={symbol}
                      onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                      placeholder="BTC, ETH..."
                      required
                      className="w-full pl-9 pr-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-medium text-zinc-300 mb-1">
                    ID CoinGecko
                  </label>
                  <input
                    type="text"
                    value={coinId}
                    onChange={(e) => setCoinId(e.target.value.toLowerCase())}
                    placeholder="bitcoin, ethereum..."
                    className="w-full px-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-zinc-300 mb-1">
                  Cantidad Adquirida
                </label>
                <input
                  type="text"
                  value={cryptoAmount}
                  onChange={(e) => setCryptoAmount(e.target.value)}
                  placeholder="0.05"
                  required
                  className="w-full px-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500 font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-zinc-300 mb-1">
                  Precio de Compra Unitario ($ USD)
                </label>
                <div className="relative">
                  <DollarSign className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={cryptoBuyPriceUsd}
                    onChange={(e) => setCryptoBuyPriceUsd(e.target.value)}
                    placeholder="65000.00"
                    required
                    className="w-full pl-9 pr-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500 font-mono"
                  />
                </div>
                {parseFloat(cryptoBuyPriceUsd) > 0 && (
                  <p className="mt-1 text-[11px] text-zinc-400">
                    ≈ {(parseFloat(cryptoBuyPriceUsd) * TIPO_CAMBIO_USD_EUR).toFixed(4)} € EUR por unidad
                  </p>
                )}
              </div>
            </>
          ) : (
            <>
              <div>
                <label className="block text-xs font-medium text-zinc-300 mb-1">
                  Nombre de Mercado Steam
                </label>
                <div className="relative">
                  <Crosshair className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={marketHashName}
                    onChange={(e) => setMarketHashName(e.target.value)}
                    placeholder="AK-47 | Redline"
                    required
                    className="w-full pl-9 pr-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-zinc-300 mb-1">
                    Desgaste (Wear)
                  </label>
                  <select
                    value={wear}
                    onChange={(e) => setWear(e.target.value)}
                    className="w-full px-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 focus:outline-none focus:border-blue-500"
                  >
                    {CS_WEARS.map((w) => (
                      <option key={w.label} value={w.value}>
                        {w.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-zinc-300 mb-1">
                    Float Value (opcional)
                  </label>
                  <input
                    type="text"
                    value={floatValue}
                    onChange={(e) => setFloatValue(e.target.value)}
                    placeholder="0.1852"
                    className="w-full px-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500 font-mono"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-zinc-300 mb-1">
                    Unidades (Entero)
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={skinAmount}
                    onChange={(e) => setSkinAmount(e.target.value)}
                    required
                    className="w-full px-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500 font-mono"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-zinc-300 mb-1">
                    Precio Compra Unitario (€ EUR)
                  </label>
                  <input
                    type="text"
                    value={skinBuyPriceEur}
                    onChange={(e) => setSkinBuyPriceEur(e.target.value)}
                    placeholder="14.50"
                    required
                    className="w-full px-3 py-2 bg-zinc-950 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-blue-500 font-mono"
                  />
                </div>
              </div>
            </>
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
              disabled={isSubmitting}
              className="inline-flex items-center gap-2 px-5 py-2 text-xs font-bold text-white bg-blue-600 hover:bg-blue-500 active:bg-blue-700 rounded-xl shadow-lg shadow-blue-900/30 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Guardando...</span>
                </>
              ) : (
                <span>Guardar Cambios</span>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
