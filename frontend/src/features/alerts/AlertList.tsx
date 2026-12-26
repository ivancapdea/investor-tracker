import React, { useState } from 'react';
import { ArrowDown, ArrowUp, Trash2 } from 'lucide-react';
import { deleteAlert, getErrorMessage } from '../../services/api';
import type { PriceAlert } from '../../types/investments';
import { formatMaskedPrice, formatWholePercentage, privacyClass } from '../../utils/formatters';

export const DirectionIcon: React.FC<{ direction: PriceAlert['direction'] }> = ({ direction }) =>
  direction === 'up' ? (
    <ArrowUp aria-label="Al subir" className="w-4 h-4 shrink-0 text-emerald-400" />
  ) : (
    <ArrowDown aria-label="Al bajar" className="w-4 h-4 shrink-0 text-rose-400" />
  );

interface AlertListProps {
  alerts: PriceAlert[];
  /** False en la ficha de un activo, donde todas son suyas. */
  showNames?: boolean;
  isAnonymized: boolean;
  onChanged: () => Promise<void>;
}

/** Alertas de precio activas, con el botón para eliminarlas. */
export const AlertList: React.FC<AlertListProps> = ({
  alerts,
  showNames = true,
  isAnonymized,
  onChanged,
}) => {
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleDelete = async (alert: PriceAlert) => {
    setErrorMessage(null);
    try {
      await deleteAlert(alert.id);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo eliminar la alerta.'));
    }
    await onChanged().catch(() => undefined);
  };

  return (
    <>
      {alerts.length > 0 && (
        <ul className="divide-y divide-zinc-800/60 border-t border-zinc-800/60">
          {alerts.map((alert) => (
            <li key={alert.id} className="flex items-center gap-2.5 py-2">
              <DirectionIcon direction={alert.direction} />
              <span className="min-w-0 flex-1 text-sm text-zinc-200">
                {showNames
                  ? alert.asset_name
                  : `Cuando ${alert.direction === 'up' ? 'suba' : 'baje'} hasta`}
              </span>
              <span className="text-right">
                <span
                  className={`block text-sm font-semibold text-zinc-100 ${privacyClass(isAnonymized)}`}
                >
                  {formatMaskedPrice(alert.target_eur, isAnonymized)}
                </span>
                <span className="block text-2xs text-zinc-500">
                  {alert.price_eur === null
                    ? 'Ya no está en tu cartera'
                    : `${formatWholePercentage((alert.target_eur / alert.price_eur - 1) * 100)} respecto a ahora`}
                </span>
              </span>
              <button
                type="button"
                onClick={() => handleDelete(alert)}
                aria-label={`Eliminar la alerta de ${alert.asset_name}`}
                className="p-1.5 rounded-lg text-zinc-500 hover:text-rose-300 hover:bg-rose-950/40 transition-colors cursor-pointer"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {errorMessage && (
        <p role="alert" className="mt-2 text-xs text-rose-300">
          {errorMessage}
        </p>
      )}
    </>
  );
};
