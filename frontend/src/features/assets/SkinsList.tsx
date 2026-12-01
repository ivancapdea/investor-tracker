import React, { useState, useMemo } from 'react';
import { Search, TrendingUp, TrendingDown, Crosshair, ShieldAlert, Scale } from 'lucide-react';
import type { SkinInvestment, ValuationMode } from '../../types/investments';
import { MarketplacesPopover } from '../../components/MarketplacesPopover';
import { InvestmentActionMenu } from '../../components/InvestmentActionMenu';
import {
  formatCurrency,
  formatMaskedCurrency,
  formatMaskedPercentage,
  getEffectiveSkinPrice,
  getSkinValuationPrice,
} from '../../utils/formatters';

interface SkinsListProps {
  skins: SkinInvestment[];
  isAnonymized: boolean;
  valuationMode?: ValuationMode;
  onEdit?: (skin: SkinInvestment) => void;
  onSell?: (skin: SkinInvestment) => void;
  onDelete?: (skin: SkinInvestment) => void;
}

export const SkinsList: React.FC<SkinsListProps> = ({
  skins,
  isAnonymized,
  valuationMode = 'gross',
  onEdit,
  onSell,
  onDelete,
}) => {
  const [searchTerm, setSearchTerm] = useState('');

  const filteredSkins = useMemo(() => {
    if (!searchTerm.trim()) return skins;
    const term = searchTerm.toLowerCase();
    return skins.filter(
      (s) =>
        s.market_hash_name.toLowerCase().includes(term) ||
        (s.wear && s.wear.toLowerCase().includes(term))
    );
  }, [skins, searchTerm]);

  // Cálculos de totales ponderados utilizando el modo de valoración activo
  const totalInvested = useMemo(
    () => skins.reduce((acc, s) => acc + (s.total_invested_eur || s.buy_price_eur * s.amount), 0),
    [skins]
  );

  const totalValue = useMemo(
    () => skins.reduce((acc, s) => acc + getSkinValuationPrice(s, valuationMode) * s.amount, 0),
    [skins, valuationMode]
  );

  const totalPnL = totalValue - totalInvested;
  const totalPnLPct = totalInvested > 0 ? (totalPnL / totalInvested) * 100 : 0;

  const maskClass = isAnonymized ? 'blur-xs select-none tracking-wider' : '';

  return (
    <div className="space-y-5">
      {/* Barra de cabecera con métricas y buscador */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-4 p-4 rounded-xl bg-zinc-900/80 border border-zinc-800">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-purple-500/10 text-purple-400 border border-purple-500/20">
            <Crosshair className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold text-zinc-100">Cartera Counter-Strike Skins</h2>
              {valuationMode === 'net' && (
                <span
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60"
                  title="Modo Neto: descuenta comisión (-2% CSFloat, -13.04% Steam Market [precio / 1.15], -5% otros mercados)"
                >
                  <Scale className="w-3 h-3 text-emerald-400" />
                  <span>Valoración Neta</span>
                </span>
              )}
            </div>
            <p className="text-xs text-zinc-400">
              {skins.length} items • Inversión:{' '}
              <span className={`font-semibold text-zinc-200 ${maskClass}`}>
                {formatMaskedCurrency(totalInvested, isAnonymized)}
              </span>{' '}
              • {valuationMode === 'net' ? 'Valor Neto Real' : 'Valor Real (CSFloat / Steam)'}:{' '}
              <span className={`font-semibold text-zinc-200 ${maskClass}`}>
                {formatMaskedCurrency(totalValue, isAnonymized)}
              </span>{' '}
              • PnL:{' '}
              <span
                className={`font-semibold ${maskClass} ${
                  totalPnL >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {formatMaskedPercentage(totalPnLPct, isAnonymized)} (
                {totalPnL >= 0 && !isAnonymized ? '+' : ''}
                {formatMaskedCurrency(totalPnL, isAnonymized)})
              </span>
            </p>
          </div>
        </div>

        {/* Buscador */}
        <div className="relative min-w-[240px]">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
          <input
            type="text"
            placeholder="Buscar por nombre o desgaste..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-9 pr-4 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs sm:text-sm text-zinc-200 placeholder-zinc-500 focus:outline-none focus:border-purple-500/50 transition-colors"
          />
        </div>
      </div>

      {/* Tabla de CS Skins con CSFloat y Steam Market */}
      <div className="overflow-x-auto rounded-xl border border-zinc-800 bg-zinc-900/60 shadow-lg">
        <table className="w-full text-left text-xs sm:text-sm text-zinc-300">
          <thead className="bg-zinc-950/80 text-[11px] font-semibold uppercase tracking-wider text-zinc-400 border-b border-zinc-800">
            <tr>
              <th className="py-3 px-4">Item CS</th>
              <th className="py-3 px-4">Desgaste / Float</th>
              <th className="py-3 px-4 text-right">Cantidad</th>
              <th className="py-3 px-4 text-right">P. Compra (€)</th>
              <th className="py-3 px-4 text-right text-purple-300 bg-purple-950/20">P. CSFloat (€)</th>
              <th className="py-3 px-4 text-right text-sky-300 bg-sky-950/20">P. Steam (€)</th>
              <th className="py-3 px-4 text-center">Otros Mercados</th>
              <th className="py-3 px-4 text-right">Inversión (€)</th>
              <th className="py-3 px-4 text-right font-bold text-zinc-100">
                {valuationMode === 'net' ? 'Valor Neto Real (€)' : 'Valor Real (€)'}
              </th>
              <th className="py-3 px-4 text-right">Rentabilidad</th>
              <th className="py-3 px-3 text-center w-10"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/60 font-mono">
            {filteredSkins.length === 0 ? (
              <tr>
                <td colSpan={11} className="py-12 text-center text-zinc-500 font-sans text-xs">
                  {searchTerm
                    ? `No se encontraron skins para "${searchTerm}".`
                    : 'No hay CS Skins registradas en la cartera.'}
                </td>
              </tr>
            ) : (
              filteredSkins.map((item) => {
                // Cálculo de valor real o neto con prioridad: CSFloat > Steam > Skinport
                const effectivePrice = getSkinValuationPrice(item, valuationMode);
                const itemTotalValue = effectivePrice * item.amount;
                const itemTotalInvested = item.buy_price_eur * item.amount;
                const itemPnL = itemTotalValue - itemTotalInvested;
                const itemPnLPct = itemTotalInvested > 0 ? (itemPnL / itemTotalInvested) * 100 : 0;
                const isPositive = itemPnL >= 0;

                const pSteam = item.precio_steam ?? (item.price_steam_eur > 0 ? item.price_steam_eur : null);

                return (
                  <tr
                    key={item.id}
                    className="hover:bg-zinc-800/40 transition-colors font-sans"
                  >
                    {/* Item Nombre */}
                    <td className="py-3.5 px-4 font-sans font-medium text-zinc-100 max-w-xs">
                      <div className="truncate" title={item.market_hash_name}>
                        {item.market_hash_name}
                      </div>
                    </td>

                    {/* Desgaste / Float */}
                    <td className="py-3.5 px-4 text-xs font-sans">
                      {item.wear || item.float_value !== null ? (
                        <div className="space-y-0.5">
                          {item.wear && (
                            <span className="text-zinc-200 font-medium block">
                              {item.wear}
                            </span>
                          )}
                          {item.float_value !== null && (
                            <span className="text-zinc-400 font-mono text-[11px] block">
                              Float: {item.float_value.toFixed(4)}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-zinc-600">—</span>
                      )}
                    </td>

                    {/* Cantidad */}
                    <td className="py-3.5 px-4 text-right font-mono text-zinc-200">
                      {item.amount}
                    </td>

                    {/* Precio de Compra (€) */}
                    <td className={`py-3.5 px-4 text-right font-mono text-zinc-300 ${maskClass}`}>
                      {formatMaskedCurrency(item.buy_price_eur, isAnonymized, 'EUR')}
                    </td>

                    {/* Nueva Columna: P. CSFloat (€) */}
                    <td className={`py-3.5 px-4 text-right font-mono bg-purple-950/10 ${maskClass}`}>
                      {isAnonymized ? (
                        formatMaskedCurrency(item.precio_csfloat, true, 'EUR')
                      ) : item.precio_csfloat !== undefined && item.precio_csfloat !== null && item.precio_csfloat > 0 ? (
                        <span className="text-purple-300 font-medium">
                          {formatCurrency(item.precio_csfloat, 'EUR')}
                        </span>
                      ) : (
                        <span className="text-zinc-500 italic text-xs">N/A</span>
                      )}
                    </td>

                    {/* Nueva Columna: P. Steam (€) */}
                    <td className={`py-3.5 px-4 text-right font-mono bg-sky-950/10 ${maskClass}`}>
                      {isAnonymized ? (
                        formatMaskedCurrency(pSteam, true, 'EUR')
                      ) : pSteam !== null && pSteam > 0 ? (
                        <span className="text-sky-300">
                          {formatCurrency(pSteam, 'EUR')}
                        </span>
                      ) : (
                        <span className="text-zinc-500 italic text-xs">N/A</span>
                      )}
                    </td>

                    {/* Otros Mercados (Popover interactivo con Radix UI) */}
                    <td className="py-3.5 px-4 text-center font-sans">
                      <MarketplacesPopover
                        externalPrices={item.external_prices}
                        csfloatPrice={item.precio_csfloat}
                        isAnonymized={isAnonymized}
                      />
                    </td>

                    {/* Inversión Total (€) */}
                    <td className={`py-3.5 px-4 text-right font-mono text-zinc-300 ${maskClass}`}>
                      {formatMaskedCurrency(itemTotalInvested, isAnonymized, 'EUR')}
                    </td>

                    {/* Valor Real Total (€) - Prioridad CSFloat */}
                    <td className={`py-3.5 px-4 text-right font-mono font-semibold text-zinc-100 ${maskClass}`}>
                      {formatMaskedCurrency(itemTotalValue, isAnonymized, 'EUR')}
                    </td>

                    {/* Rentabilidad */}
                    <td className="py-3.5 px-4 text-right font-sans">
                      <div
                        className={`inline-flex items-center gap-1 font-semibold text-xs ${maskClass} ${
                          isPositive ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {isPositive ? (
                          <TrendingUp className="w-3.5 h-3.5" />
                        ) : (
                          <TrendingDown className="w-3.5 h-3.5" />
                        )}
                        <span>{formatMaskedPercentage(itemPnLPct, isAnonymized)}</span>
                      </div>
                      <div
                        className={`text-[11px] font-mono ${maskClass} ${
                          isPositive ? 'text-emerald-500/80' : 'text-rose-500/80'
                        }`}
                      >
                        {isPositive && !isAnonymized ? '+' : ''}
                        {formatMaskedCurrency(itemPnL, isAnonymized, 'EUR')}
                      </div>
                    </td>

                    {/* Menú de Acciones */}
                    <td className="py-3.5 px-3 text-center font-sans">
                      <InvestmentActionMenu
                        itemName={item.market_hash_name}
                        onSell={() => onSell?.(item)}
                        onEdit={() => onEdit?.(item)}
                        onDelete={() => onDelete?.(item)}
                      />
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {skins.some((s) => getEffectiveSkinPrice(s) === 0) && (
        <div className="flex items-center gap-2 p-3 rounded-lg bg-amber-950/20 border border-amber-800/40 text-amber-300 text-xs">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>
            Nota: Algunos items no disponen de cotización activa en CSFloat, Steam o Skinport en este momento; se valoran provisionalmente a 0,00 € hasta la próxima sincronización del mercado.
          </span>
        </div>
      )}
    </div>
  );
};
