import React, { useState } from 'react';
import { CircleDollarSign, Loader2, Trash2 } from 'lucide-react';
import { FormMessage } from '../../components/FormMessage';
import { Modal } from '../../components/Modal';
import { deleteStablecoin, getErrorMessage, saveStablecoin } from '../../services/api';
import type { StablecoinBalance, StablecoinSymbol } from '../../types/api';
import { STABLECOIN_SYMBOLS } from '../../types/investments';
import { explainNumber, parseNumber, toInputValue } from '../../utils/formatters';

interface StablecoinModalProps {
  /** Saldo que se edita; null para añadir uno. */
  balance: StablecoinBalance | null;
  isAnonymized: boolean;
  onClose: () => void;
  onSaved: () => Promise<void>;
}

/** Añade, edita o elimina el saldo de una moneda estable. */
export const StablecoinModal: React.FC<StablecoinModalProps> = ({
  balance,
  isAnonymized,
  onClose,
  onSaved,
}) => {
  const [symbol, setSymbol] = useState<StablecoinSymbol>(balance?.symbol ?? 'USDT');
  const [amount, setAmount] = useState(toInputValue(balance?.amount));
  const [location, setLocation] = useState(balance?.location ?? '');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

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

  const privateField = isAnonymized && balance ? 'field-private' : '';

  return (
    <Modal
      title={balance ? 'Editar moneda estable' : 'Añadir moneda estable'}
      subtitle="Suma al valor total sin afectar a tu PnL"
      icon={CircleDollarSign}
      tone="cyan"
      size="md"
      isBusy={isSubmitting}
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="overflow-y-auto">
        <div className="p-6 space-y-4">
          {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}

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
                data-autofocus={!isAnonymized || !balance || undefined}
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder="100,00"
                className={`field ${privateField}`}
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
    </Modal>
  );
};
