import { useEffect, useState } from 'react';
import { History, Loader2, Undo2 } from 'lucide-react';
import { FormMessage } from '../../components/FormMessage';
import { Modal } from '../../components/Modal';
import { getErrorMessage, getTransfers, undoTransfer } from '../../services/api';
import type { Transfer } from '../../types/api';
import { formatDay, formatMaskedAmount, formatMaskedCurrency, privacyClass } from '../../utils/formatters';
import { placeName } from './places';

interface TransfersModalProps {
  isAnonymized: boolean;
  onClose: () => void;
  onChanged: () => Promise<void>;
}

/** Lo que se ha movido entre cuentas propias, con la comisión de cada traspaso. */
export function TransfersModal({ isAnonymized, onClose, onChanged }: TransfersModalProps) {
  const [transfers, setTransfers] = useState<Transfer[] | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const load = async () => {
    try {
      setTransfers(await getTransfers());
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudieron consultar los traspasos.'));
    }
  };
  useEffect(() => {
    const timer = setTimeout(load);
    return () => clearTimeout(timer);
  }, []);

  const handleUndo = async (transfer: Transfer) => {
    const route = `${placeName(transfer.origin)} → ${transfer.destination}`;
    if (!window.confirm(`¿Deshacer el traspaso de ${transfer.symbol}, ${route}? Todo vuelve adonde estaba.`)) return;
    setIsBusy(true);
    setErrorMessage(null);
    try {
      await undoTransfer(transfer.id);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo deshacer.'));
    }
    await Promise.all([load(), onChanged()]); // también si falla: la lista puede ser antigua
    setIsBusy(false);
  };

  return (
    <Modal
      title="Traspasos"
      subtitle="Entre tus cuentas, del más reciente al más antiguo"
      icon={History}
      size="xl"
      isBusy={isBusy}
      onClose={onClose}
    >
      <div className="px-6 py-4 space-y-3 overflow-y-auto">
        {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}
        {!transfers && !errorMessage && (
          <p role="status" className="flex items-center gap-2 text-sm text-zinc-400">
            <Loader2 className="w-4 h-4 animate-spin" /> Cargando…
          </p>
        )}
        {transfers?.length === 0 && (
          <p className="text-xs text-zinc-400">
            Todavía no has movido nada. En la vista «Por lugar» puedes indicar dónde está cada moneda y apuntar cada vez
            que la lleves a otra cuenta.
          </p>
        )}
        {transfers && transfers.length > 0 && (
          <ul className="divide-y divide-zinc-800/60 text-xs tabular-nums">
            {transfers.map((transfer) => (
              <TransferRow
                key={transfer.id}
                transfer={transfer}
                isAnonymized={isAnonymized}
                isBusy={isBusy}
                onUndo={() => void handleUndo(transfer)}
              />
            ))}
          </ul>
        )}
      </div>
    </Modal>
  );
}

interface TransferRowProps {
  transfer: Transfer;
  isAnonymized: boolean;
  isBusy: boolean;
  onUndo: () => void;
}

export function TransferRow({ transfer, isAnonymized, isBusy, onUndo }: TransferRowProps) {
  const { symbol, day, sent, fee, fee_eur: feeEur, origin, destination } = transfer;
  const mask = privacyClass(isAnonymized);
  const route = `${placeName(origin)} → ${destination}`;
  return (
    <li className="flex items-center gap-3 py-2.5">
      <div className="min-w-0 flex-1">
        <p className="text-sm text-zinc-200">
          <span className={`font-semibold text-zinc-100 ${mask}`}>{formatMaskedAmount(sent, isAnonymized)}</span>{' '}
          <span className="font-semibold text-zinc-100">{symbol}</span> <span className="break-words">{route}</span>
        </p>
        <p className="text-zinc-400">
          {formatDay(day)} •{' '}
          {fee > 0 ? (
            <span className={mask}>
              Comisión: {formatMaskedAmount(fee, isAnonymized)} {symbol}
              {feeEur !== null && ` (${formatMaskedCurrency(feeEur, isAnonymized)})`}
            </span>
          ) : origin === null ? (
            'Lugar indicado'
          ) : (
            'Sin comisión'
          )}
        </p>
      </div>
      <button
        type="button"
        disabled={isBusy}
        onClick={onUndo}
        aria-label={`Deshacer el traspaso de ${symbol} del ${formatDay(day)}, ${route}`}
        title="Deshacer"
        className="p-2 shrink-0 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
      >
        <Undo2 className="w-3.5 h-3.5" />
      </button>
    </li>
  );
}
