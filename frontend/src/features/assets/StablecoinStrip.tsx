import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import type { StablecoinBalance } from '../../types/investments';
import { formatAmount, formatMaskedCurrency, privacyClass } from '../../utils/formatters';
import { StablecoinModal } from './StablecoinModal';

interface StablecoinStripProps {
  stablecoins: StablecoinBalance[];
  isAnonymized: boolean;
  onRefresh: () => Promise<void>;
}

/** Saldos de monedas estables en una línea. Al pulsar uno se edita. */
export const StablecoinStrip: React.FC<StablecoinStripProps> = ({
  stablecoins,
  isAnonymized,
  onRefresh,
}) => {
  // null = formulario cerrado; 'new' = saldo nuevo
  const [editing, setEditing] = useState<StablecoinBalance | 'new' | null>(null);
  const total = stablecoins.reduce((sum, coin) => sum + coin.value_eur, 0);
  const mask = privacyClass(isAnonymized);

  return (
    <section
      aria-label="Monedas estables"
      className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-2xl bg-surface border border-zinc-800 shadow-lg text-xs tabular-nums"
    >
      <div className="flex flex-wrap items-center gap-2.5 min-w-0">
        <h3
          className="mr-1 text-zinc-400"
          title="Valoradas a 1 $ por moneda (1 € las del euro). Suman lo mismo al valor y a lo invertido: no cuentan como ganancia ni pérdida."
        >
          Estables{' '}
          {stablecoins.length > 0 && (
            <span className={`text-sm font-semibold text-zinc-100 ${mask}`}>
              {formatMaskedCurrency(total, isAnonymized)}
            </span>
          )}
        </h3>
        {stablecoins.map((coin) => (
          <button
            key={coin.id}
            type="button"
            onClick={() => setEditing(coin)}
            title={`Editar el saldo de ${coin.symbol}`}
            className="inline-flex flex-wrap items-center gap-x-1.5 px-2.5 py-1.5 rounded-lg border border-cyan-500/30 bg-cyan-500/10 text-left text-cyan-200 hover:bg-cyan-500/20 transition-colors cursor-pointer"
          >
            <span className="font-semibold">{coin.symbol}</span>
            {/* La cantidad equivale al importe: también se oculta en modo privacidad */}
            <span className={mask}>{isAnonymized ? '••••' : formatAmount(coin.amount, 2)}</span>
            <span className="text-zinc-400">
              ·{' '}
              <span className={mask}>{formatMaskedCurrency(coin.value_eur, isAnonymized)}</span>
              {coin.location && ` · ${coin.location}`}
            </span>
          </button>
        ))}
      </div>

      <button
        type="button"
        onClick={() => setEditing('new')}
        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-dashed border-zinc-700 font-medium text-zinc-300 hover:border-zinc-500 hover:text-zinc-100 whitespace-nowrap transition-colors cursor-pointer"
      >
        <Plus className="w-3.5 h-3.5" />
        Añadir estable
      </button>

      {editing && (
        <StablecoinModal
          balance={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={onRefresh}
        />
      )}
    </section>
  );
};
