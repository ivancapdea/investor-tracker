import React from 'react';
import { Clock } from 'lucide-react';
import { formatMoment, oldestPriceDate } from '../utils/formatters';

interface StalePriceMarkProps {
  items: { price_stale: boolean; prices_updated_at: string | null }[];
}

/** Junto al nombre, si el precio que se muestra es antiguo. */
export const StalePriceMark: React.FC<StalePriceMarkProps> = ({ items }) => {
  const stale = items.filter((item) => item.price_stale);
  if (stale.length === 0) return null;
  const since = oldestPriceDate(stale);
  const label = since ? `Precio sin actualizar desde ${formatMoment(since)}` : 'Precio sin actualizar';
  return (
    <span role="img" aria-label={label} title={label} className="shrink-0 text-amber-400">
      <Clock className="w-3.5 h-3.5" />
    </span>
  );
};
