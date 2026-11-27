import React, { useMemo } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { ChevronDown, Store, Sparkles } from 'lucide-react';
import { formatMaskedCurrency } from '../utils/formatters';

interface MarketplacesPopoverProps {
  externalPrices?: Record<string, number>;
  csfloatPrice?: number | null;
  isAnonymized: boolean;
}

export const MarketplacesPopover: React.FC<MarketplacesPopoverProps> = ({
  externalPrices,
  csfloatPrice,
  isAnonymized,
}) => {
  // Ordenar los mercados externos de mayor a menor precio
  const sortedMarkets = useMemo(() => {
    if (!externalPrices || typeof externalPrices !== 'object') return [];
    return Object.entries(externalPrices)
      .filter(([, price]) => typeof price === 'number' && price > 0)
      .sort(([, a], [, b]) => b - a);
  }, [externalPrices]);

  const count = sortedMarkets.length;

  // Si no hay mercados externos registrados, mostrar guión atenuado
  if (count === 0) {
    return <span className="text-zinc-600 font-mono text-xs select-none">—</span>;
  }

  // Detectar si algún mercado externo supera en al menos un +15% el precio de CSFloat
  const hasArbitrageOpportunity = useMemo(() => {
    if (!csfloatPrice || csfloatPrice <= 0) return false;
    return sortedMarkets.some(([, price]) => price >= csfloatPrice * 1.15);
  }, [sortedMarkets, csfloatPrice]);

  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          type="button"
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-medium whitespace-nowrap transition-all bg-zinc-800/90 hover:bg-zinc-700/90 text-zinc-300 border border-zinc-700/60 hover:border-zinc-500 shadow-sm cursor-pointer focus:outline-none focus:ring-2 focus:ring-purple-500/40"
          title={
            hasArbitrageOpportunity
              ? 'Oportunidad: mercado externo con precio ≥ +15% vs CSFloat'
              : 'Ver comparativa de marketplaces externos'
          }
        >
          {hasArbitrageOpportunity && (
            <span
              className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shadow-sm shadow-emerald-400/50 shrink-0"
              aria-label="Oportunidad +15%"
            />
          )}
          <span className="whitespace-nowrap">
            +{count} {count === 1 ? 'mercado' : 'mercados'}
          </span>
          <ChevronDown className="w-3 h-3 text-zinc-400 shrink-0" />
        </button>
      </Popover.Trigger>

      <Popover.Portal>
        <Popover.Content
          sideOffset={6}
          collisionPadding={12}
          className="bg-zinc-900 border border-zinc-800 rounded-xl shadow-2xl p-3 w-68 z-50 text-xs text-zinc-200 animate-in fade-in-0 zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0"
        >
          {/* Cabecera del Popover */}
          <div className="flex items-center justify-between pb-2 mb-2 border-b border-zinc-800/80">
            <div className="flex items-center gap-1.5 font-sans font-semibold text-zinc-100">
              <Store className="w-3.5 h-3.5 text-purple-400" />
              <span>Otros Mercados</span>
            </div>
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded-md bg-zinc-800 text-zinc-400 border border-zinc-700/50">
              {count} {count === 1 ? 'sitio' : 'sitios'}
            </span>
          </div>

          {/* Listado ordenado de mayor a menor precio */}
          <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
            {sortedMarkets.map(([market, price], index) => {
              const isBest = index === 0;
              const diffPct =
                csfloatPrice && csfloatPrice > 0
                  ? ((price - csfloatPrice) / csfloatPrice) * 100
                  : null;

              return (
                <div
                  key={market}
                  className={`flex items-center justify-between p-1.5 rounded-lg transition-colors ${
                    isBest
                      ? 'bg-purple-950/25 border border-purple-500/25 text-zinc-100'
                      : 'hover:bg-zinc-800/50 text-zinc-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    {isBest ? (
                      <Sparkles className="w-3 h-3 text-amber-400 shrink-0" />
                    ) : (
                      <span className="w-1.5 h-1.5 rounded-full bg-zinc-600 shrink-0" />
                    )}
                    <span
                      className="font-sans font-medium truncate text-[11px]"
                      title={market}
                    >
                      {market}
                    </span>
                    {isBest && (
                      <span className="text-[9px] font-sans px-1 py-0.2 rounded bg-amber-400/10 text-amber-300 border border-amber-400/20 font-semibold">
                        Top
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5 font-mono text-right shrink-0">
                    {diffPct !== null && (
                      <span
                        className={`text-[10px] font-medium ${
                          diffPct >= 15
                            ? 'text-emerald-400'
                            : diffPct > 0
                            ? 'text-emerald-300/80'
                            : 'text-zinc-500'
                        }`}
                      >
                        {diffPct > 0 ? `+${diffPct.toFixed(0)}%` : `${diffPct.toFixed(0)}%`}
                      </span>
                    )}
                    <span
                      className={`text-xs font-semibold ${
                        isBest ? 'text-purple-200' : 'text-zinc-200'
                      } ${isAnonymized ? 'blur-xs select-none' : ''}`}
                    >
                      {formatMaskedCurrency(price, isAnonymized, 'EUR')}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Pie informativo con referencia a CSFloat */}
          {csfloatPrice && csfloatPrice > 0 && (
            <div className="mt-2 pt-2 border-t border-zinc-800/60 flex items-center justify-between text-[10px] text-zinc-400 font-sans">
              <span>Ref. CSFloat:</span>
              <span
                className={`font-mono text-purple-300 font-medium ${
                  isAnonymized ? 'blur-xs select-none' : ''
                }`}
              >
                {formatMaskedCurrency(csfloatPrice, isAnonymized, 'EUR')}
              </span>
            </div>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
