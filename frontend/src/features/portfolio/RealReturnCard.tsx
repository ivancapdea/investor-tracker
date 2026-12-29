import type { ReactNode } from 'react';
import { ArrowLeftRight, CircleHelp } from 'lucide-react';
import type { RealReturn, RealReturns, TrashedPurchase } from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import { formatMaskedCurrency, formatMaskedPercentage, formatMaskedPnl, pnlColor, privacyClass } from '../../utils/formatters';
import { TrashButton } from '../trash/TrashButton';
import { annualText, splitOf, verdictOf } from './realReturn';

const PARTS = {
  withdrawn: { label: 'Retirado', color: 'bg-[#338ced]' },
  value: { label: 'Vale hoy', color: 'bg-[#00a888]' },
  lost: { label: 'Perdido', color: 'bg-zinc-600' },
};

interface RealReturnCardProps {
  real: RealReturns;
  valuationMode: ValuationMode;
  /** Aportaciones y retiradas eliminadas. */
  trash: TrashedPurchase[];
  isAnonymized: boolean;
  onOpenContributions: () => void;
  onChanged: () => Promise<void>;
}

/** En qué se ha convertido el dinero puesto: lo que se retiró, lo que vale hoy y lo que se ha perdido. */
export function RealReturnCard({
  real,
  valuationMode,
  trash,
  isAnonymized,
  onOpenContributions,
  onChanged,
}: RealReturnCardProps) {
  const { total } = real;
  const known = total && total.contributed_eur > 0 ? total : null;

  return (
    <section
      aria-label="Resultado real"
      className="p-5 rounded-2xl bg-surface border border-zinc-800 shadow-lg tabular-nums"
    >
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        {known ? (
          <Verdict real={known} isAnonymized={isAnonymized} />
        ) : (
          <div>
            <h3 className="text-base font-bold text-zinc-100">¿Has ganado o perdido en total?</h3>
            <p className="mt-1 max-w-2xl text-xs text-zinc-400">
              Para saberlo falta el dinero que has metido en tus cuentas de criptomonedas. Apunta tus ingresos desde el
              banco o la tarjeta, y lo que hayas sacado.
            </p>
          </div>
        )}
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {trash.length > 0 && <TrashButton trash={trash} isAnonymized={isAnonymized} onChanged={onChanged} />}
          <button
            type="button"
            onClick={onOpenContributions}
            className="inline-flex items-center gap-1.5 px-2.5 py-2 rounded-lg border border-zinc-700 text-xs font-medium text-zinc-300 hover:border-zinc-500 hover:text-zinc-100 whitespace-nowrap transition-colors cursor-pointer"
          >
            <ArrowLeftRight className="w-3.5 h-3.5" />
            {known ? 'Ver aportaciones' : 'Apuntar aportaciones'}
          </button>
        </div>
      </div>

      {known && (
        <>
          <SplitBar real={known} valuationMode={valuationMode} isAnonymized={isAnonymized} />
          <div className="mt-4 pt-3 border-t border-zinc-800 flex flex-wrap gap-x-8 gap-y-1.5 text-xs text-zinc-400">
            {real.crypto && <Scope name="Cripto y estables" real={real.crypto} isAnonymized={isAnonymized} />}
            <Scope name="Skins" real={real.skins} isAnonymized={isAnonymized} />
          </div>
          {known.unknown_out_eur > 0 && (
            <p className="mt-3 flex items-start gap-2 text-xs text-amber-300">
              <CircleHelp className="w-4 h-4 shrink-0" />
              <span>
                Provisional: {formatMaskedCurrency(known.unknown_out_eur, isAnonymized)} salieron sin destino conocido y
                cuentan como retirados. Si se perdieron, el resultado es{' '}
                {formatMaskedPnl(known.worst_case_eur, isAnonymized)}.
              </span>
            </p>
          )}
        </>
      )}
    </section>
  );
}

function Verdict({ real, isAnonymized }: { real: RealReturn; isAnonymized: boolean }) {
  const mask = privacyClass(isAnonymized);
  const isEven = Math.abs(real.result_eur) < 0.005;
  return (
    <div>
      <h3 className="text-xs text-zinc-400">
        De los <span className={mask}>{formatMaskedCurrency(real.contributed_eur, isAnonymized)}</span> que has puesto
      </h3>
      <p className={`mt-0.5 text-xl sm:text-2xl font-extrabold tracking-tight ${pnlColor(real.result_eur)}`}>
        {verdictOf(real.result_eur)}
        {!isEven && (
          <span className={mask}> {formatMaskedCurrency(Math.abs(real.result_eur), isAnonymized)}</span>
        )}
      </p>
      <p className="mt-0.5 text-2xs text-zinc-400">
        <span className={mask}>{formatMaskedPercentage(real.result_percentage, isAnonymized)}</span> de lo puesto •{' '}
        {annualText(real, isAnonymized)}
      </p>
    </div>
  );
}

interface SplitBarProps {
  real: RealReturn;
  valuationMode: ValuationMode;
  isAnonymized: boolean;
}

function SplitBar({ real, valuationMode, isAnonymized }: SplitBarProps) {
  const { parts, contributedAt } = splitOf(real);
  const mask = privacyClass(isAnonymized);
  const nameOf = (key: keyof typeof PARTS) =>
    key === 'value' && valuationMode === 'net' ? 'Vale hoy, neto' : PARTS[key].label;
  const money = (eur: number) => formatMaskedCurrency(eur, isAnonymized);
  const description = parts.map((part) => `${nameOf(part.key)}: ${money(part.eur)}`).join('. ');

  return (
    <div className="mt-4">
      <div className="relative" role="img" aria-label={`Reparto de lo puesto. ${description}`}>
        {/* En modo privacidad, los tamaños dirían la proporción que se ha ganado o perdido */}
        {isAnonymized ? (
          <div className="h-4 rounded bg-zinc-800" />
        ) : (
          <div className="flex h-4 gap-0.5">
            {parts.map((part) => (
              <div
                key={part.key}
                title={`${nameOf(part.key)}: ${money(part.eur)}`}
                style={{ flexGrow: part.share }}
                className={`min-w-1 basis-0 first:rounded-l last:rounded-r ${PARTS[part.key].color}`}
              />
            ))}
          </div>
        )}
        {contributedAt !== null && !isAnonymized && (
          <div
            style={{ left: `${contributedAt}%` }}
            className="absolute -inset-y-1 w-0.5 -translate-x-1/2 rounded bg-zinc-100 ring-2 ring-surface"
          />
        )}
      </div>
      <ul className="mt-2.5 flex flex-wrap gap-x-6 gap-y-1.5 text-xs">
        {parts.map((part) => (
          <LegendItem key={part.key} mark={`h-2.5 w-2.5 rounded-sm ${PARTS[part.key].color}`} name={nameOf(part.key)}>
            <span className={mask}>{money(part.eur)}</span>
          </LegendItem>
        ))}
        {contributedAt !== null && (
          <LegendItem mark="h-3 w-0.5 bg-zinc-100" name="Lo que has puesto">
            <span className={mask}>{money(real.contributed_eur)}</span>
          </LegendItem>
        )}
      </ul>
    </div>
  );
}

function LegendItem({ mark, name, children }: { mark: string; name: string; children: ReactNode }) {
  return (
    <li className="inline-flex items-center gap-2 text-zinc-400">
      <span className={`shrink-0 ${mark}`} aria-hidden="true" />
      {name} <span className="font-semibold text-zinc-100">{children}</span>
    </li>
  );
}

function Scope({ name, real, isAnonymized }: { name: string; real: RealReturn; isAnonymized: boolean }) {
  if (real.contributed_eur === 0 && real.value_eur === 0) return null;
  return (
    <span>
      {name}{' '}
      <span className={`font-semibold ${pnlColor(real.result_eur)} ${privacyClass(isAnonymized)}`}>
        {formatMaskedPnl(real.result_eur, isAnonymized)}
      </span>
      {real.annual_pct !== null && ` (${annualText(real, isAnonymized)})`}
    </span>
  );
}
