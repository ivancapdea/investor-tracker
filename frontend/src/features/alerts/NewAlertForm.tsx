import React, { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { createAlert, getErrorMessage } from '../../services/api';
import type { AlertAsset } from '../../types/api';
import {
  explainNumber,
  formatMaskedPrice,
  formatWholePercentage,
  parseNumber,
  privacyClass,
} from '../../utils/formatters';

interface NewAlertFormProps {
  assets: AlertAsset[];
  /** Clave del activo elegido al abrir el formulario. */
  initialAssetKey: string | null;
  isAnonymized: boolean;
  onCreated: () => Promise<void>;
}

const GROUPS = [
  { type: 'crypto', label: 'Criptomonedas' },
  { type: 'skin', label: 'CS Skins' },
] as const;

/** Crea una alerta de precio. El sentido, subir o bajar, sale del precio actual. */
export const NewAlertForm: React.FC<NewAlertFormProps> = ({
  assets,
  initialAssetKey,
  isAnonymized,
  onCreated,
}) => {
  const [assetKey, setAssetKey] = useState(initialAssetKey ?? '');
  const [target, setTarget] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const asset = assets.find((a) => a.asset_key === assetKey);
  const targetEur = parseNumber(target);
  const isValid = asset !== undefined && Number.isFinite(targetEur) && targetEur > 0;
  const targetProblem = explainNumber(target);
  const distancePct = isValid ? (targetEur / asset.price_eur - 1) * 100 : 0;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isValid) return;
    setErrorMessage(null);
    setIsSubmitting(true);
    try {
      await createAlert({
        asset_type: asset.asset_type,
        asset_key: asset.asset_key,
        target_eur: targetEur,
      });
      await onCreated();
      setTarget('');
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo crear la alerta.'));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <form onSubmit={handleSubmit}>
      <div className="grid grid-cols-[minmax(0,1fr)_6.5rem] sm:grid-cols-[minmax(0,1fr)_7rem_auto] items-end gap-3">
        <div>
          <label htmlFor="alert-asset" className="field-label">
            Activo
          </label>
          <select
            id="alert-asset"
            value={asset ? assetKey : ''}
            onChange={(e) => setAssetKey(e.target.value)}
            className="field"
          >
            <option value="" disabled>
              Elige un activo
            </option>
            {GROUPS.map(({ type, label }) => (
              <optgroup key={type} label={label}>
                {assets
                  .filter((a) => a.asset_type === type)
                  .map((a) => (
                    <option key={a.asset_key} value={a.asset_key}>
                      {a.asset_name}
                    </option>
                  ))}
              </optgroup>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="alert-target" className="field-label">
            Precio (€)
          </label>
          <input
            id="alert-target"
            type="text"
            inputMode="decimal"
            data-autofocus={initialAssetKey !== null || undefined}
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            placeholder="0,00"
            className="field"
          />
        </div>
        <button
          type="submit"
          disabled={!isValid || isSubmitting}
          className="btn-primary justify-center col-span-2 sm:col-span-1"
        >
          {isSubmitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
          Crear
        </button>
      </div>

      {asset && (
        <p className="mt-2 text-xs text-zinc-400 tabular-nums">
          Ahora:{' '}
          <span className={privacyClass(isAnonymized)}>
            {formatMaskedPrice(asset.price_eur, isAnonymized)}
          </span>
          {distancePct !== 0 &&
            `. Te avisará si ${distancePct > 0 ? 'sube' : 'baja'} hasta tu precio (${formatWholePercentage(distancePct)})`}
        </p>
      )}
      {(targetProblem ?? errorMessage) && (
        <p role="alert" className="mt-2 text-xs text-rose-300">
          {targetProblem ?? errorMessage}
        </p>
      )}
    </form>
  );
};
