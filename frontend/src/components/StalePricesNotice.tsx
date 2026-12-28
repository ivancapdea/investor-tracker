import React from 'react';
import { Clock } from 'lucide-react';
import { formatMoment, oldestPriceDate } from '../utils/formatters';

/** Lo que el aviso necesita saber de cada posición. */
interface PricedItem {
  asset_key: string;
  price_stale: boolean;
  prices_updated_at: string | null;
}

interface StalePricesNoticeProps {
  cryptos: PricedItem[];
  skins: PricedItem[];
  /** Cambio USD/EUR fijo que se está usando porque no se conoce el real. */
  approximateRate?: number;
  onRetry: () => void;
}

function describe(items: PricedItem[], one: string, many: string): string | null {
  const stale = items.filter((item) => item.price_stale);
  if (stale.length === 0) return null;
  // Varias compras del mismo activo comparten precio: cuentan como una
  const count = new Set(stale.map((item) => item.asset_key)).size;
  const since = oldestPriceDate(stale);
  return `${count} ${count === 1 ? one : many}${since ? ` (desde ${formatMoment(since)})` : ''}`;
}

/** Avisa de que se están mostrando precios antiguos, y de cuándo son, o importes con un cambio aproximado. */
export const StalePricesNotice: React.FC<StalePricesNoticeProps> = ({ cryptos, skins, approximateRate, onRetry }) => {
  const parts = [
    describe(cryptos, 'criptomoneda', 'criptomonedas'),
    describe(skins, 'skin', 'skins'),
  ].filter((part) => part !== null);
  if (parts.length === 0 && approximateRate === undefined) return null;

  return (
    <div
      role="status"
      className="p-3 rounded-lg bg-amber-950/20 border border-amber-800/40 text-amber-300 text-xs flex items-center justify-between gap-3"
    >
      <div className="flex items-center gap-2">
        <Clock className="w-4 h-4 shrink-0" />
        <span>
          {parts.length > 0 && `Precios sin actualizar: ${parts.join(' y ')}. Se usan los últimos conocidos. `}
          {approximateRate !== undefined &&
            `No se ha podido consultar el cambio USD/EUR: los importes en dólares se convierten a ${approximateRate.toLocaleString('es-ES')}, un valor aproximado.`}
        </span>
      </div>
      <button
        type="button"
        onClick={onRetry}
        className="px-2.5 py-1 rounded bg-amber-900/40 hover:bg-amber-900/70 text-amber-200 font-medium transition-colors cursor-pointer"
      >
        Reintentar
      </button>
    </div>
  );
};
