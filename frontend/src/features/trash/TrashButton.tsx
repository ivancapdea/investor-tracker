import { useEffect, useState } from 'react';
import { Trash2, Undo2, X } from 'lucide-react';
import { getErrorMessage, purgePurchase, restorePurchase } from '../../services/api';
import type { TrashedPurchase } from '../../types/investments';
import {
  formatAmount,
  formatDay,
  formatMaskedPrice,
  formatMoment,
  privacyClass,
} from '../../utils/formatters';

interface TrashButtonProps {
  /** Compras eliminadas; sin ninguna no se muestra este botón. */
  trash: TrashedPurchase[];
  isAnonymized: boolean;
  /** Recarga la cartera. */
  onChanged: () => Promise<void>;
}

/** Abre la papelera: cada compra eliminada se puede restaurar o eliminar definitivamente. */
export function TrashButton({ trash, isAnonymized, onChanged }: TrashButtonProps) {
  const [isOpen, setIsOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => setIsOpen(true)}
        className="inline-flex items-center gap-1.5 px-2.5 py-2 rounded-lg border border-zinc-800 bg-zinc-950 text-xs font-medium text-zinc-400 hover:text-zinc-200 whitespace-nowrap transition-colors cursor-pointer self-start sm:self-auto"
      >
        <Trash2 className="w-3.5 h-3.5" />
        Papelera ({trash.length})
      </button>
      {isOpen && (
        <TrashModal
          trash={trash}
          isAnonymized={isAnonymized}
          onChanged={onChanged}
          onClose={() => setIsOpen(false)}
        />
      )}
    </>
  );
}

function TrashModal({ trash, isAnonymized, onChanged, onClose }: TrashButtonProps & { onClose: () => void }) {
  const [isBusy, setIsBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isBusy) onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isBusy, onClose]);

  const run = async (action: () => Promise<void>, fallback: string) => {
    setIsBusy(true);
    setErrorMessage(null);
    try {
      await action();
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, fallback));
    }
    await onChanged(); // también si falla: la lista puede ser antigua
    setIsBusy(false);
  };

  const handlePurge = (item: TrashedPurchase) => {
    const question = `¿Eliminar definitivamente la compra de "${item.asset_name}" (${formatAmount(item.amount)} u.)? No podrás restaurarla. Las copias de seguridad ya hechas la conservan.`;
    if (window.confirm(question)) {
      run(() => purgePurchase(item.id), 'no se pudo eliminar la compra.');
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="trash-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-in fade-in duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isBusy) onClose();
      }}
    >
      <div className="relative w-full max-w-lg rounded-2xl bg-zinc-900 border border-zinc-800 shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="flex items-center justify-between gap-3 px-6 py-4 border-b border-zinc-800 bg-zinc-950/60">
          <div className="flex items-center gap-2.5">
            <div className="flex items-center justify-center w-8 h-8 shrink-0 rounded-lg bg-zinc-800 text-zinc-300 border border-zinc-700">
              <Trash2 className="w-4 h-4" />
            </div>
            <div>
              <h2 id="trash-title" className="text-base font-bold text-zinc-100">
                Papelera
              </h2>
              <p className="text-xs text-zinc-400">
                No cuentan en la cartera. Se eliminan solas a los 30 días
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isBusy}
            aria-label="Cerrar"
            className="p-1.5 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 rounded-lg transition-colors cursor-pointer disabled:opacity-50"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {errorMessage && (
          <p role="alert" className="mx-6 mt-4 p-3 bg-rose-950/40 border border-rose-900/60 rounded-xl text-xs text-rose-300">
            {errorMessage}
          </p>
        )}

        <ul className="flex-1 overflow-y-auto px-6 py-2 divide-y divide-zinc-800/60 tabular-nums">
          {trash.map((item) => (
            <li key={item.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 py-3">
              <div className="min-w-0">
                <p className="text-sm font-medium text-zinc-200 break-words">{item.asset_name}</p>
                <p className="text-xs text-zinc-400">
                  {formatAmount(item.amount, 6)} u. a{' '}
                  <span className={privacyClass(isAnonymized)}>
                    {formatMaskedPrice(item.buy_price_eur, isAnonymized)}
                  </span>
                  {item.buy_date && ` • Compra: ${formatDay(item.buy_date)}`}
                </p>
                <p className="text-2xs text-zinc-500">
                  Eliminada {formatMoment(new Date(item.deleted_at))} • Se borra el{' '}
                  {formatDay(item.purge_at.slice(0, 10))}
                </p>
              </div>
              <div className="flex shrink-0 gap-2">
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => run(() => restorePurchase(item.id), 'no se pudo restaurar la compra.')}
                  aria-label={`Restaurar ${item.asset_name}`}
                  className="flex items-center gap-1.5 px-2 py-1.5 rounded-lg text-xs font-medium text-emerald-400 hover:bg-emerald-950/40 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <Undo2 className="w-3.5 h-3.5" />
                  Restaurar
                </button>
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => handlePurge(item)}
                  aria-label={`Eliminar definitivamente ${item.asset_name}`}
                  className="px-2 py-1.5 rounded-lg text-xs font-medium text-rose-400 hover:bg-rose-950/40 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Eliminar definitivamente
                </button>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
