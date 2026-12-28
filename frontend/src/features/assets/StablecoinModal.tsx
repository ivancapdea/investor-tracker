import React, { useEffect, useState } from 'react';
import { AlertCircle, CircleDollarSign, Loader2, Trash2, X } from 'lucide-react';
import { deleteStablecoin, getErrorMessage, saveStablecoin } from '../../services/api';
import type { StablecoinBalance, StablecoinSymbol } from '../../types/api';
import { STABLECOIN_SYMBOLS } from '../../types/investments';
import { explainNumber, parseNumber, toInputValue } from '../../utils/formatters';

interface StablecoinModalProps {
  /** Saldo que se edita; null para añadir uno. */
  balance: StablecoinBalance | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
}

/** Añade, edita o elimina el saldo de una moneda estable. */
export const StablecoinModal: React.FC<StablecoinModalProps> = ({ balance, onClose, onSaved }) => {
  const [symbol, setSymbol] = useState<StablecoinSymbol>(balance?.symbol ?? 'USDT');
  const [amount, setAmount] = useState(toInputValue(balance?.amount));
  const [location, setLocation] = useState(balance?.location ?? '');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isSubmitting) onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isSubmitting, onClose]);

  const run = async (action: () => Promise<void>, fallback: string) => {
    setErrorMessage(null);
    setIsSubmitting(true);
    try {
      await action();
      await onSaved();
      onClose();
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, fallback));
      void onSaved(); // puede fallar porque lo que muestra la página es antiguo
      setIsSubmitting(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const value = parseNumber(amount);
    if (!Number.isFinite(value) || value <= 0) {
      setErrorMessage(explainNumber(amount) ?? 'La cantidad debe ser mayor que 0.');
      return;
    }
    run(
      () =>
        saveStablecoin({ symbol, amount: value, location: location.trim() || null }, balance),
      'no se pudo guardar el saldo.'
    );
  };

  const handleDelete = () => {
    if (!balance || !window.confirm(`¿Eliminar el saldo de ${balance.symbol}?`)) return;
    run(() => deleteStablecoin(balance), 'no se pudo eliminar el saldo.');
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="stablecoin-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-in fade-in duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) onClose();
      }}
    >
      <form
        onSubmit={handleSubmit}
        className="relative w-full max-w-md rounded-2xl bg-zinc-900 border border-zinc-800 shadow-2xl overflow-hidden"
      >
        <div className="flex items-center justify-between gap-3 px-6 py-4 border-b border-zinc-800 bg-zinc-950/60">
          <div className="flex items-center gap-2.5">
            <div className="flex items-center justify-center w-8 h-8 shrink-0 rounded-lg bg-cyan-500/10 text-cyan-300 border border-cyan-500/20">
              <CircleDollarSign className="w-4 h-4" />
            </div>
            <div>
              <h2 id="stablecoin-title" className="text-base font-bold text-zinc-100">
                {balance ? 'Editar moneda estable' : 'Añadir moneda estable'}
              </h2>
              <p className="text-xs text-zinc-400">Suma al valor total sin afectar a tu PnL</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="Cerrar"
            className="p-1.5 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 rounded-lg transition-colors cursor-pointer disabled:opacity-50"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 space-y-4">
          {errorMessage && (
            <div
              role="alert"
              className="p-3 bg-rose-950/40 border border-rose-900/60 rounded-xl flex items-start gap-2.5 text-xs text-rose-300"
            >
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="stablecoin-symbol" className="field-label">
                Moneda
              </label>
              <select
                id="stablecoin-symbol"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value as StablecoinSymbol)}
                className="field"
              >
                {STABLECOIN_SYMBOLS.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="stablecoin-amount" className="field-label">
                Cantidad
              </label>
              <input
                id="stablecoin-amount"
                type="text"
                inputMode="decimal"
                autoFocus
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder="100,00"
                className="field"
              />
            </div>
          </div>

          <div>
            <label htmlFor="stablecoin-location" className="field-label">
              Dónde está (opcional)
            </label>
            <input
              id="stablecoin-location"
              type="text"
              maxLength={40}
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="Exchange o monedero"
              className="field"
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 px-6 py-4 border-t border-zinc-800">
          {balance ? (
            <button
              type="button"
              onClick={handleDelete}
              disabled={isSubmitting}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium text-rose-400 hover:bg-rose-950/40 transition-colors cursor-pointer disabled:opacity-50"
            >
              <Trash2 className="w-4 h-4" />
              Eliminar
            </button>
          ) : (
            <span />
          )}
          <div className="flex items-center gap-3">
            <button type="button" onClick={onClose} disabled={isSubmitting} className="btn-secondary">
              Cancelar
            </button>
            <button type="submit" disabled={isSubmitting} className="btn-primary">
              {isSubmitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              Guardar
            </button>
          </div>
        </div>
      </form>
    </div>
  );
};
