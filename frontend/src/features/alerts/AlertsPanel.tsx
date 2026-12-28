import React, { useEffect, useState } from 'react';
import { Bell } from 'lucide-react';
import { Modal } from '../../components/Modal';
import { markAlertEventsRead } from '../../services/api';
import type { AlertEvent, AlertsResponse } from '../../types/api';
import {
  formatMaskedPercentage,
  formatMaskedPrice,
  formatShortDay,
  privacyClass,
} from '../../utils/formatters';
import type { AssetRef } from '../../utils/navigation';
import { AlertList, DirectionIcon } from './AlertList';
import { AlertSettingsForm } from './AlertSettingsForm';
import { NewAlertForm } from './NewAlertForm';

interface AlertsPanelProps {
  data: AlertsResponse;
  /** Activo para el que se abre el formulario; null al abrir el panel desde su botón. */
  initialAssetKey: string | null;
  isAnonymized: boolean;
  onClose: () => void;
  onChanged: () => Promise<void>;
  onOpenAsset: (asset: AssetRef) => void;
}

const COLLAPSED_EVENTS = 4;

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
  onOpenAsset,
}) => {
  const [showAllEvents, setShowAllEvents] = useState(false);
  // Los que estaban sin leer al abrir siguen destacados hasta cerrar el panel
  const [newEvents] = useState(
    () => new Set(data.events.filter((e) => !e.is_read).map((e) => e.id))
  );

  useEffect(() => {
    if (data.unread === 0) return;
    markAlertEventsRead()
      .then(onChanged)
      .catch(() => undefined); // seguirán sin leer
  }, [data.unread, onChanged]);

  const events = showAllEvents ? data.events : data.events.slice(0, COLLAPSED_EVENTS);
  const heading = 'mb-3 text-2xs font-semibold uppercase tracking-wider text-zinc-400';

  return (
    <Modal
      title="Alertas de precio"
      subtitle="Cripto cada 15 min y skins cada 4 h, con la aplicación iniciada"
      icon={Bell}
      tone="amber"
      size="xl"
      onClose={onClose}
    >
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
                  onClick={() => onOpenAsset({ type: event.asset_type, key: event.asset_key })}
                  title="Ver su ficha"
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

          <div className="mt-4">
            <AlertList alerts={data.alerts} isAnonymized={isAnonymized} onChanged={onChanged} />
          </div>
        </section>

        <section className="px-6 py-5">
          <h3 className={heading}>Avisos automáticos</h3>
          <AlertSettingsForm settings={data.settings} onSaved={onChanged} />
        </section>
      </div>
    </Modal>
  );
};
