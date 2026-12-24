import React from 'react';
import { TrendingDown, TrendingUp } from 'lucide-react';
import {
  formatMaskedPercentage,
  formatMaskedPnl,
  pnlColor,
  privacyClass,
} from '../utils/formatters';

interface PnlCellProps {
  eur: number;
  pct: number;
  isAnonymized: boolean;
}

/** Rentabilidad en porcentaje y euros, igual en todas las tablas. */
export const PnlCell: React.FC<PnlCellProps> = ({ eur, pct, isAnonymized }) => {
  const Icon = eur >= 0 ? TrendingUp : TrendingDown;
  return (
    <div className={`${pnlColor(eur)} ${privacyClass(isAnonymized)}`}>
      <div className="inline-flex items-center gap-1 font-semibold">
        <Icon className="w-3.5 h-3.5" />
        {formatMaskedPercentage(pct, isAnonymized)}
      </div>
      <div className="text-2xs opacity-80">{formatMaskedPnl(eur, isAnonymized)}</div>
    </div>
  );
};
