import React, { useState } from 'react';
import { CalendarDays, Loader2 } from 'lucide-react';
import { FormMessage } from '../../components/FormMessage';
import { Modal } from '../../components/Modal';
import { getErrorMessage, saveBuyDates } from '../../services/api';
import type { CryptoInvestment } from '../../types/api';
import {
  formatAmount,
  formatMaskedAmount,
  formatMaskedPnl,
  formatMaskedPrice,
  formatPrice,
  lacksBuyDate,
  privacyClass,
  todayIso,
} from '../../utils/formatters';
import { saveConfirmingSales } from '../../utils/salesChange';

interface BuyDatesModalProps {
  cryptos: CryptoInvestment[];
  isAnonymized: boolean;
  onClose: () => void;
  /** Recarga la cartera: las compras con fecha guardada desaparecen de la lista. */
  onSaved: () => Promise<void>;
}

/** Lista las compras de cripto sin fecha para rellenarlas todas en una sola pantalla. */
export const BuyDatesModal: React.FC<BuyDatesModalProps> = ({
  cryptos,
  isAnonymized,
  onClose,
  onSaved,
}) => {
  // Por versión y no por id: la lista se recarga sola, y si una compra cambia, su fecha hay que escribirla otra vez
  const [dates, setDates] = useState<Record<string, string>>({});
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [result, setResult] = useState<{
    message: string;
    warning: string | null;
    costChange: number;
  } | null>(null);

  const pending = cryptos.filter(lacksBuyDate);
  const groups = new Map<string, CryptoInvestment[]>();
  for (const c of pending) {
    const symbol = c.symbol.trim().toUpperCase();
    groups.set(symbol, [...(groups.get(symbol) ?? []), c]);
  }

  const dateOf = (c: CryptoInvestment) => dates[c.version] ?? c.buy_date ?? '';
  const ready = pending.filter((c) => dateOf(c) !== '');
  const unsaved = pending.filter((c) => dates[c.version] && dates[c.version] !== c.buy_date).length;
  const mask = privacyClass(isAnonymized);

  // Rellenar la lista lleva un rato: no se pierde por cerrar sin querer
  const requestClose = () => {
    const question =
      unsaved === 1
        ? 'Hay 1 fecha sin guardar. ¿Cerrar y descartarla?'
        : `Hay ${unsaved} fechas sin guardar. ¿Cerrar y descartarlas?`;
    if (unsaved === 0 || window.confirm(question)) onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setResult(null);
    setIsSubmitting(true);
    try {
      const fechas = ready.map((c) => ({ id: c.id, version: c.version, buy_date: dateOf(c) }));
      const res = await saveConfirmingSales(
        (confirmed) => saveBuyDates(fechas, confirmed),
        isAnonymized
      );
      if (!res) return;
      await onSaved();
      setResult({ message: res.message, warning: res.warning, costChange: res.cost_change_eur });
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudieron guardar las fechas.'));
      await onSaved(); // puede fallar porque la lista es antigua: se conservan las fechas de lo que no ha cambiado
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      title="Fechas de compra"
      subtitle="Con la fecha, el coste en euros usa el cambio dólar/euro de ese día"
      icon={CalendarDays}
      isBusy={isSubmitting}
      onClose={requestClose}
    >
      <form onSubmit={handleSubmit} className="flex-1 min-h-0 flex flex-col">
        {errorMessage && <FormMessage kind="error" className="mx-6 mt-4">{errorMessage}</FormMessage>}

        {result && (
          <FormMessage kind="success" className="mx-6 mt-4 tabular-nums">
            <p>
              {result.message} Cambio en tu capital invertido:{' '}
              <span className={mask}>{formatMaskedPnl(result.costChange, isAnonymized)}</span>
            </p>
            {result.warning && <p className="mt-1 text-amber-300">{result.warning}</p>}
          </FormMessage>
        )}

        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-5 tabular-nums">
          {pending.length === 0 && (
            <p className="py-6 text-center text-sm text-zinc-400">
              Todas tus compras de cripto tienen fecha.
            </p>
          )}

          {[...groups].map(([symbol, lots]) => (
            <div key={symbol}>
              <h3 className="pb-1.5 text-sm font-semibold text-amber-400 border-b border-zinc-800">
                {symbol}
              </h3>
              <ul className="divide-y divide-zinc-800/60">
                {lots.map((c, index) => (
                  <li key={c.id} className="flex items-center justify-between gap-3 py-2">
                    <div className="min-w-0 text-sm text-zinc-200">
                      <span className={`font-medium ${mask}`}>
                        {formatMaskedAmount(c.amount, isAnonymized, 6)}
                      </span>{' '}
                      <span className={`text-xs text-zinc-400 ${mask}`}>
                        a {formatMaskedPrice(c.buy_price, isAnonymized, 'USD')}
                      </span>
                    </div>
                    <input
                      type="date"
                      aria-label={
                        isAnonymized
                          ? `Fecha de la compra ${index + 1} de ${symbol}`
                          : `Fecha de compra de ${formatAmount(c.amount, 6)} ${symbol} a ${formatPrice(c.buy_price, 'USD')}`
                      }
                      min="2009-01-01"
                      max={todayIso()}
                      value={dateOf(c)}
                      disabled={isSubmitting}
                      onChange={(e) => {
                        setResult(null);
                        setDates((prev) => ({ ...prev, [c.version]: e.target.value }));
                      }}
                      className="field w-40 shrink-0"
                    />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="flex items-center justify-between gap-3 px-6 py-4 border-t border-zinc-800">
          <p className="text-xs text-zinc-400 tabular-nums">
            {pending.length > 0 && `${ready.length} de ${pending.length} rellenadas`}
          </p>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={requestClose}
              disabled={isSubmitting}
              className="btn-secondary"
            >
              Cerrar
            </button>
            {pending.length > 0 && (
              <button
                type="submit"
                disabled={isSubmitting || ready.length === 0}
                className="btn-primary"
              >
                {isSubmitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                {isSubmitting ? 'Guardando...' : 'Guardar fechas'}
              </button>
            )}
          </div>
        </div>
      </form>
    </Modal>
  );
};
