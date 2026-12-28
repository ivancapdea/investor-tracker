import React, { useState } from 'react';
import { getErrorMessage, saveAlertSettings, sendTestNotification } from '../../services/api';
import type { AlertSettings } from '../../types/investments';
import { explainNumber, parseNumber, toInputValue } from '../../utils/formatters';

interface AlertSettingsFormProps {
  settings: AlertSettings;
  onSaved: () => Promise<void>;
}

/** Avisos automáticos por movimientos bruscos y notificación de Windows. */
export const AlertSettingsForm: React.FC<AlertSettingsFormProps> = ({ settings, onSaved }) => {
  const [movesEnabled, setMovesEnabled] = useState(settings.moves_enabled);
  const [windowsEnabled, setWindowsEnabled] = useState(settings.windows_enabled);
  const [cryptoPct, setCryptoPct] = useState(toInputValue(settings.crypto_pct));
  const [skinPct, setSkinPct] = useState(toInputValue(settings.skin_pct));
  const [isBusy, setIsBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; isError: boolean } | null>(null);

  const next: AlertSettings = {
    moves_enabled: movesEnabled,
    windows_enabled: windowsEnabled,
    crypto_pct: parseNumber(cryptoPct),
    skin_pct: parseNumber(skinPct),
  };
  const hasChanges = (Object.keys(next) as (keyof AlertSettings)[]).some(
    (key) => next[key] !== settings[key]
  );

  const run = async (action: () => Promise<void>, success: string, fallback: string) => {
    setMessage(null);
    setIsBusy(true);
    try {
      await action();
      setMessage({ text: success, isError: false });
    } catch (err: unknown) {
      setMessage({ text: getErrorMessage(err, fallback), isError: true });
    } finally {
      setIsBusy(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (![next.crypto_pct, next.skin_pct].every((pct) => pct >= 1 && pct <= 1000)) {
      const reason = explainNumber(cryptoPct) ?? explainNumber(skinPct);
      setMessage({ text: reason ?? 'Los porcentajes deben estar entre 1 y 1000.', isError: true });
      return;
    }
    run(
      async () => {
        await saveAlertSettings(next);
        await onSaved();
      },
      'Ajustes guardados.',
      'no se pudieron guardar los ajustes.'
    );
  };

  const percentages = [
    { id: 'alert-crypto-pct', label: 'Cripto', value: cryptoPct, onChange: setCryptoPct },
    { id: 'alert-skin-pct', label: 'Skins', value: skinPct, onChange: setSkinPct },
  ];

  return (
    <form onSubmit={handleSubmit} className="space-y-3 text-sm text-zinc-300">
      <label className="flex items-start gap-2.5 cursor-pointer">
        <input
          type="checkbox"
          checked={movesEnabled}
          onChange={(e) => setMovesEnabled(e.target.checked)}
          className="mt-0.5 w-4 h-4 shrink-0 accent-emerald-500"
        />
        <span>
          Avisar si un activo sube o baja mucho en un día
          <span className="block text-xs text-zinc-500">
            Solo si cambia tu cartera en 1 € o más. Las skins, además, deben moverse 0,10 € por
            unidad y sin que Steam vaya en sentido contrario.
          </span>
        </span>
      </label>

      <div className="flex flex-wrap gap-x-6 gap-y-2 pl-6.5">
        {percentages.map(({ id, label, value, onChange }) => (
          <div key={id} className="flex items-center gap-2 text-xs text-zinc-400">
            <label htmlFor={id}>{label}, a partir de</label>
            <input
              id={id}
              type="text"
              inputMode="decimal"
              value={value}
              disabled={!movesEnabled}
              onChange={(e) => onChange(e.target.value)}
              className="field w-16 text-right disabled:opacity-50"
            />
            %
          </div>
        ))}
      </div>

      <label className="flex items-start gap-2.5 cursor-pointer">
        <input
          type="checkbox"
          checked={windowsEnabled}
          onChange={(e) => setWindowsEnabled(e.target.checked)}
          className="mt-0.5 w-4 h-4 shrink-0 accent-emerald-500"
        />
        <span>
          Mostrar también una notificación de Windows
          <span className="block text-xs text-zinc-500">
            En el ordenador donde está iniciada la aplicación, aunque no tengas la página abierta.
          </span>
        </span>
      </label>

      <div className="flex flex-wrap items-center gap-2 pl-6.5">
        <button
          type="submit"
          disabled={isBusy || !hasChanges}
          className="btn-primary py-1.5 text-xs"
        >
          Guardar ajustes
        </button>
        <button
          type="button"
          disabled={isBusy}
          onClick={() =>
            run(sendTestNotification, 'Notificación enviada.', 'no se pudo enviar la notificación.')
          }
          className="btn-secondary px-3 py-1.5 text-xs"
        >
          Probar notificación
        </button>
        {message && (
          <span
            role="status"
            className={`text-xs ${message.isError ? 'text-rose-300' : 'text-emerald-300'}`}
          >
            {message.text}
          </span>
        )}
      </div>
    </form>
  );
};
