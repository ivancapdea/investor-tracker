import { useState } from 'react';
import { Trash2, Undo2 } from 'lucide-react';
import { FormMessage } from '../../components/FormMessage';
import { Modal } from '../../components/Modal';
import { getErrorMessage, purgePurchase, restorePurchase } from '../../services/api';
import type { TrashedPurchase } from '../../types/api';
import {
  formatDay,
  formatMaskedAmount,
  formatMaskedPrice,
  formatMoment,
  privacyClass,
} from '../../utils/formatters';

interface TrashButtonProps {
  /** Compras, o aportaciones y retiradas, eliminadas; sin ninguna no se muestra este botón. */
  trash: TrashedPurchase[];
  isAnonymized: boolean;
  /** Recarga la cartera. */
  onChanged: () => Promise<void>;
}

/** Abre la papelera: lo eliminado se puede restaurar o eliminar definitivamente. */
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
    const name = item.asset_type === 'cash' ? `"${item.asset_name}"` : `la compra de "${item.asset_name}"`;
    const question = `¿Eliminar definitivamente ${name} (${formatMaskedAmount(item.amount, isAnonymized)} u.)? No podrás restaurarla. Las copias de seguridad ya hechas la conservan.`;
    if (window.confirm(question)) {
      run(() => purgePurchase(item.id), 'no se pudo eliminar definitivamente.');
    }
  };

  return (
    <Modal
      title="Papelera"
      subtitle="No cuentan en la cartera. Se eliminan solas a los 30 días"
      icon={Trash2}
      tone="zinc"
      isBusy={isBusy}
      onClose={onClose}
    >
      {errorMessage && (
        <FormMessage kind="error" className="mx-6 mt-4">
          {errorMessage}
        </FormMessage>
      )}

      <ul className="flex-1 overflow-y-auto px-6 py-2 divide-y divide-zinc-800/60 tabular-nums">
        {trash.map((item) => (
          <li key={item.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 py-3">
            <div className="min-w-0">
              <p className="text-sm font-medium text-zinc-200 break-words">{item.asset_name}</p>
              <p className="text-xs text-zinc-400">
                <span className={privacyClass(isAnonymized)}>
                  {formatMaskedAmount(item.amount, isAnonymized, 6)} u. a{' '}
                  {formatMaskedPrice(item.buy_price_eur, isAnonymized)}
                </span>
                {item.buy_date && ` • ${item.asset_type === 'cash' ? 'Fecha' : 'Compra'}: ${formatDay(item.buy_date)}`}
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
                onClick={() => run(() => restorePurchase(item.id), 'no se pudo restaurar.')}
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
    </Modal>
  );
}
