import React, { useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, Bell, Trash2, X } from 'lucide-react';
import { deleteAlert, getErrorMessage, markAlertEventsRead } from '../../services/api';
import type { AlertasResponse, AlertEvent, PriceAlert } from '../../types/investments';
import {
  formatMaskedPercentage,
  formatMaskedPrice,
  formatShortDay,
  formatWholePercentage,
  privacyClass,
} from '../../utils/formatters';
import { AlertSettingsForm } from './AlertSettingsForm';
import { NewAlertForm } from './NewAlertForm';

interface AlertsPanelProps {
  data: AlertasResponse;
  /** Activo para el que se abre el formulario; null al abrir el panel desde su botón. */
  initialAssetKey: string | null;
  isAnonymized: boolean;
  onClose: () => void;
  onChanged: () => Promise<void>;
  onSelectAsset: (type: PriceAlert['asset_type'], name: string) => void;
}

const COLLAPSED_EVENTS = 4;

const DirectionIcon: React.FC<{ direction: PriceAlert['direction'] }> = ({ direction }) =>
  direction === 'up' ? (
    <ArrowUp aria-label="Al subir" className="w-4 h-4 shrink-0 text-emerald-400" />
  ) : (
    <ArrowDown aria-label="Al bajar" className="w-4 h-4 shrink-0 text-rose-400" />
  );

/** '21:53' si es de hoy; '24 dic, 21:53' si no. */
function formatMoment(iso: string): string {
  const moment = new Date(iso);
  const isToday = moment.toDateString() === new Date().toDateString();
  return moment.toLocaleString('es-ES', {
    ...(isToday ? {} : { day: 'numeric', month: 'short' }),
    hour: '2-digit',
    minute: '2-digit',
  });
}

const EventText: React.FC<{ event: AlertEvent; isAnonymized: boolean }> = ({
  event,
  isAnonymized,
}) => {
  const mask = privacyClass(isAnonymized);
  const price = <span className={mask}>{formatMaskedPrice(event.price_eur, isAnonymized)}</span>;
  if (event.kind === 'target') {
    return (
      <>
        Ha {event.direction === 'up' ? 'subido' : 'bajado'} hasta {price}. Tu alerta:{' '}
        <span className={mask}>{formatMaskedPrice(event.target_eur, isAnonymized)}</span>
      </>
    );
  }
  return (
    <>
      <span className={mask}>{formatMaskedPercentage(event.change_pct, isAnonymized)}</span>{' '}
      {event.since ? `desde el ${formatShortDay(event.since)}` : 'en 24 h'}. Precio: {price}
    </>
  );
};

/** Avisos recibidos, alertas de precio activas y ajustes de los avisos automáticos. */
export const AlertsPanel: React.FC<AlertsPanelProps> = ({
  data,
  initialAssetKey,
  isAnonymized,
  onClose,
  onChanged,
  onSelectAsset,
}) => {
  const [showAllEvents, setShowAllEvents] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // Los que estaban sin leer al abrir siguen destacados hasta cerrar el panel
  const [newEvents] = useState(
    () => new Set(data.events.filter((e) => !e.is_read).map((e) => e.id))
  );
  const mask = privacyClass(isAnonymized);

  useEffect(() => {
    if (data.unread === 0) return;
    markAlertEventsRead()
      .then(onChanged)
      .catch(() => undefined); // seguirán sin leer
  }, [data.unread, onChanged]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  const handleDelete = async (alert: PriceAlert) => {
    setErrorMessage(null);
    try {
      await deleteAlert(alert.id);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo eliminar la alerta.'));
    }
    await onChanged().catch(() => undefined);
  };

  const events = showAllEvents ? data.events : data.events.slice(0, COLLAPSED_EVENTS);
  const heading = 'mb-3 text-2xs font-semibold uppercase tracking-wider text-zinc-400';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="alerts-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-in fade-in duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="relative w-full max-w-xl rounded-2xl bg-zinc-900 border border-zinc-800 shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="flex items-center justify-between gap-3 px-6 py-4 border-b border-zinc-800 bg-zinc-950/60">
          <div className="flex items-center gap-2.5">
            <div className="flex items-center justify-center w-8 h-8 shrink-0 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20">
              <Bell className="w-4 h-4" />
            </div>
            <div>
              <h2 id="alerts-title" className="text-base font-bold text-zinc-100">
                Alertas de precio
              </h2>
              <p className="text-xs text-zinc-400">
                Cripto cada 15 min y skins cada 4 h, con la aplicación iniciada
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Cerrar"
            className="p-1.5 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 rounded-lg transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-zinc-800 tabular-nums">
          <section className="px-6 py-5">
            <h3 className={heading}>Avisos recientes</h3>
            {data.events.length === 0 && (
              <p className="text-sm text-zinc-500">Todavía no hay avisos.</p>
            )}
            <ul className="-mx-2.5 space-y-1">
              {events.map((event) => (
                <li key={event.id}>
                  <button
                    type="button"
                    onClick={() => onSelectAsset(event.asset_type, event.asset_name)}
                    title="Ver en la tabla"
                    className={`w-full flex items-start gap-2.5 px-2.5 py-2 rounded-lg text-left transition-colors cursor-pointer ${
                      newEvents.has(event.id)
                        ? 'bg-amber-500/10 hover:bg-amber-500/15'
                        : 'hover:bg-zinc-800/60'
                    }`}
                  >
                    <DirectionIcon direction={event.direction} />
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium text-zinc-100">
                        {event.asset_name}
                      </span>
                      <span className="block text-xs text-zinc-400">
                        <EventText event={event} isAnonymized={isAnonymized} />
                      </span>
                    </span>
                    <span className="text-2xs text-zinc-500 whitespace-nowrap">
                      {formatMoment(event.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {data.events.length > COLLAPSED_EVENTS && (
              <button
                type="button"
                onClick={() => setShowAllEvents((prev) => !prev)}
                className="mt-2 text-xs font-medium text-zinc-400 hover:text-zinc-200 cursor-pointer"
              >
                {showAllEvents ? 'Ver menos' : `Ver los ${data.events.length} avisos`}
              </button>
            )}
          </section>

          <section className="px-6 py-5">
            <h3 className={heading}>Nueva alerta</h3>
            <NewAlertForm
              assets={data.assets}
              initialAssetKey={initialAssetKey}
              isAnonymized={isAnonymized}
              onCreated={onChanged}
            />

            {data.alerts.length > 0 && (
              <ul className="mt-4 divide-y divide-zinc-800/60 border-t border-zinc-800/60">
                {data.alerts.map((alert) => (
                  <li key={alert.id} className="flex items-center gap-2.5 py-2">
                    <DirectionIcon direction={alert.direction} />
                    <span className="min-w-0 flex-1 text-sm text-zinc-200">
                      {alert.asset_name}
                    </span>
                    <span className="text-right">
                      <span className={`block text-sm font-semibold text-zinc-100 ${mask}`}>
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
          </section>

          <section className="px-6 py-5">
            <h3 className={heading}>Avisos automáticos</h3>
            <AlertSettingsForm settings={data.settings} onSaved={onChanged} />
          </section>
        </div>
      </div>
    </div>
  );
};
