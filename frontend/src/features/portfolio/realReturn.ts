import type { RealReturn } from '../../types/api';
import { formatMaskedPercentage } from '../../utils/formatters';

type PartKey = 'withdrawn' | 'value' | 'lost';

export interface SplitPart {
  key: PartKey;
  eur: number;
  /** Porcentaje de la barra que ocupa. */
  share: number;
}

const isNothing = (eur: number) => Math.abs(eur) < 0.005;

/**
 * En qué se ha convertido lo aportado. Con pérdidas la barra entera es lo aportado; con ganancias, lo retirado más lo
 * que vale hoy, y contributedAt es el punto (en %) hasta el que llega lo aportado.
 */
export function splitOf(real: RealReturn): { parts: SplitPart[]; contributedAt: number | null } {
  const amounts: [PartKey, number][] = [
    ['withdrawn', real.withdrawn_eur],
    ['value', real.value_eur],
    ['lost', Math.max(0, -real.result_eur)],
  ];
  const total = amounts.reduce((sum, [, eur]) => sum + eur, 0);
  return {
    parts: amounts
      .filter(([, eur]) => !isNothing(eur))
      .map(([key, eur]) => ({ key, eur, share: (eur / total) * 100 })),
    contributedAt:
      real.result_eur > 0 && !isNothing(real.result_eur) ? (real.contributed_eur / total) * 100 : null,
  };
}

export function verdictOf(resultEur: number): string {
  if (isNothing(resultEur)) return 'Ni ganas ni pierdes';
  return resultEur > 0 ? 'Has ganado' : 'Has perdido';
}

const MISSING = {
  undated: 'sin rentabilidad anual: falta la fecha de algún movimiento',
  short: 'sin rentabilidad anual hasta que pase un año',
  undefined: 'sin rentabilidad anual: estos movimientos no dan una única cifra',
};

/** Rentabilidad anual o, si no se puede calcular, por qué. */
export function annualText(real: RealReturn, isAnonymized: boolean): string {
  if (real.annual_pct !== null) return `${formatMaskedPercentage(real.annual_pct, isAnonymized)} al año`;
  return real.annual_missing ? MISSING[real.annual_missing] : '';
}
