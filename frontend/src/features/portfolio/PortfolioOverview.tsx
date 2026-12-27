import React, { useState, useEffect, type ReactNode } from 'react';
import {
  TrendingUp,
  TrendingDown,
  Wallet,
  PiggyBank,
  Coins,
  Crosshair,
  CalendarClock,
  Receipt,
  ChevronDown,
  ChevronUp,
  Trash2,
  Undo2,
  Scale,
  type LucideIcon,
} from 'lucide-react';
import type {
  AssetTypeSummary,
  CryptoInvestment,
  SkinInvestment,
  StablecoinBalance,
  PortfolioSummary,
  RealizedTrade,
  ValuationMode,
  PortfolioSnapshot,
} from '../../types/investments';
import { getSnapshots } from '../../services/api';
import { PnlCell } from '../../components/PnlCell';
import { PortfolioCharts } from './PortfolioCharts';
import { PriceMoversCard } from './PriceMoversCard';
import {
  formatAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatMaskedPrice,
  formatShare,
  getCryptoValuationPrice,
  getSkinSteamValue,
  getSkinValuationPrice,
  pnlColor,
  privacyClass,
} from '../../utils/formatters';
import type { AssetRef } from '../../utils/useRoute';

const SALE_DAY = { day: '2-digit', month: '2-digit', year: 'numeric' } as const;

/** ' del 02/12/2026', el mismo día que muestra su fila; vacío si no consta. */
const saleDay = (t: RealizedTrade) =>
  t.sold_at ? ` del ${new Date(t.sold_at).toLocaleDateString('es-ES', SALE_DAY)}` : '';

interface PortfolioOverviewProps {
  summary: PortfolioSummary;
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  stablecoins: StablecoinBalance[];
  realizedTrades?: RealizedTrade[];
  previousDay: string | null;
  historySince: string | null;
  /** Tarjeta que acompaña a los gráficos. */
  highlights: ReactNode;
  onSelectTab: (tab: 'crypto' | 'skins') => void;
  onOpenAsset: (asset: AssetRef) => void;
  isAnonymized: boolean;
  valuationMode?: ValuationMode;
  onUndoTrade: (trade: RealizedTrade) => void;
  onDeleteTrade: (trade: RealizedTrade) => void;
  isTradeBusy: boolean;
}

interface KpiCardProps {
  label: string;
  icon: LucideIcon;
  iconColor: string;
  value: string;
  valueColor?: string;
  detail: ReactNode;
  title?: string;
  isAnonymized: boolean;
}

/** Indicador principal de la cartera. */
const KpiCard: React.FC<KpiCardProps> = ({
  label,
  icon: Icon,
  iconColor,
  value,
  valueColor = 'text-zinc-100',
  detail,
  title,
  isAnonymized,
}) => (
  <div title={title} className="p-4 rounded-2xl bg-surface border border-zinc-800 shadow-lg">
    <div className="flex items-center justify-between gap-2 text-zinc-400 mb-2">
      <span className="text-2xs font-medium uppercase tracking-wider">{label}</span>
      <div className={`p-1.5 rounded-lg bg-zinc-800 ${iconColor}`}>
        <Icon className="w-4 h-4" />
      </div>
    </div>
    <div
      className={`text-xl sm:text-2xl font-extrabold tracking-tight tabular-nums ${valueColor} ${privacyClass(isAnonymized)}`}
    >
      {value}
    </div>
    <div className="mt-1.5 text-2xs text-zinc-400 tabular-nums">{detail}</div>
  </div>
);

interface CategoryCardProps {
  title: string;
  icon: LucideIcon;
  accent: 'amber' | 'purple';
  data: AssetTypeSummary;
  valueNote?: string;
  onClick: () => void;
  isAnonymized: boolean;
}

/** Totales de un tipo de activo; abre su tabla al pulsarla. */
const CategoryCard: React.FC<CategoryCardProps> = ({
  title,
  icon: Icon,
  accent,
  data,
  valueNote,
  onClick,
  isAnonymized,
}) => {
  const mask = privacyClass(isAnonymized);
  const colors =
    accent === 'amber'
      ? { icon: 'bg-amber-500/10 text-amber-400 border-amber-500/20', title: 'group-hover:text-amber-400' }
      : { icon: 'bg-purple-500/10 text-purple-400 border-purple-500/20', title: 'group-hover:text-purple-400' };

  return (
    <button
      type="button"
      onClick={onClick}
      className="w-full p-5 rounded-2xl bg-surface border border-zinc-800 hover:border-zinc-700 transition-colors cursor-pointer shadow-lg group text-left"
    >
      <span className="flex items-center justify-between gap-3 mb-4">
        <span className="flex items-center gap-3">
          <span className={`p-2 rounded-lg border ${colors.icon}`}>
            <Icon className="w-5 h-5" />
          </span>
          <span>
            <span className={`block text-base font-bold text-zinc-100 transition-colors ${colors.title}`}>
              {title}
            </span>
            <span className="block text-xs text-zinc-400">
              {data.count} {data.count === 1 ? 'posición' : 'posiciones'}
            </span>
          </span>
        </span>
        <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-zinc-800 text-zinc-300 border border-zinc-700/60 tabular-nums whitespace-nowrap">
          {formatShare(data.allocation_percentage)} de la cartera
        </span>
      </span>

      <span className="grid grid-cols-3 gap-4 pt-3 border-t border-zinc-800 tabular-nums">
        <span>
          <span className="text-xs text-zinc-400 block">Valor</span>
          <span className={`text-lg font-bold text-zinc-100 block ${mask}`}>
            {formatMaskedCurrency(data.total_value_eur, isAnonymized)}
          </span>
          {valueNote && <span className={`text-2xs text-zinc-500 block ${mask}`}>{valueNote}</span>}
        </span>
        <span>
          <span className="text-xs text-zinc-400 block">Inversión</span>
          <span className={`text-lg font-bold text-zinc-100 block ${mask}`}>
            {formatMaskedCurrency(data.total_invested_eur, isAnonymized)}
          </span>
        </span>
        <span>
          <span className="text-xs text-zinc-400 block">PnL</span>
          <span className={`text-lg font-bold block ${pnlColor(data.pnl_eur)} ${mask}`}>
            {formatMaskedPnl(data.pnl_eur, isAnonymized)}
          </span>
          <span className={`text-2xs block ${pnlColor(data.pnl_eur)} ${mask}`}>
            {formatMaskedPercentage(data.pnl_percentage, isAnonymized)}
          </span>
        </span>
      </span>
    </button>
  );
};

interface RankedAsset {
  name: string;
  type: string;
  value: number;
  pnlEur: number;
  pnlPct: number;
}

/** Posición con la rentabilidad más alta o más baja. */
const HighlightCard: React.FC<{ label: string; asset: RankedAsset; isAnonymized: boolean }> = ({
  label,
  asset,
  isAnonymized,
}) => (
  <div className="p-4 rounded-2xl bg-surface border border-zinc-800 shadow-lg flex items-center justify-between gap-4">
    <div className="min-w-0">
      <span className="text-2xs font-medium text-zinc-400 uppercase tracking-wider block">{label}</span>
      <span className="text-sm font-bold text-zinc-100 block truncate" title={asset.name}>
        {asset.name}
      </span>
      <span className="text-xs text-zinc-500 block tabular-nums">
        {asset.type} • Valor:{' '}
        <span className={privacyClass(isAnonymized)}>
          {formatMaskedCurrency(asset.value, isAnonymized)}
        </span>
      </span>
    </div>
    <div className="text-right text-sm tabular-nums shrink-0">
      <PnlCell eur={asset.pnlEur} pct={asset.pnlPct} isAnonymized={isAnonymized} />
    </div>
  </div>
);

export const PortfolioOverview: React.FC<PortfolioOverviewProps> = ({
  summary,
  cryptos,
  skins,
  stablecoins,
  realizedTrades = [],
  previousDay,
  historySince,
  highlights,
  onSelectTab,
  onOpenAsset,
  isAnonymized,
  valuationMode = 'gross',
  onUndoTrade,
  onDeleteTrade,
  isTradeBusy,
}) => {
  const [isTradesExpanded, setIsTradesExpanded] = useState(true);
  const [snapshots, setSnapshots] = useState<PortfolioSnapshot[]>([]);
  const [isSnapshotsLoading, setIsSnapshotsLoading] = useState<boolean>(false);

  useEffect(() => {
    let ignore = false;
    async function loadSnapshots() {
      setIsSnapshotsLoading(true);
      try {
        const res = await getSnapshots(365);
        if (!ignore) {
          setSnapshots(res);
        }
      } catch (err) {
        console.error('Error al cargar snapshots históricos:', err);
      } finally {
        if (!ignore) {
          setIsSnapshotsLoading(false);
        }
      }
    }
    loadSnapshots();
    return () => {
      ignore = true;
    };
  }, [cryptos, skins, summary.total_value_eur]);

  const realizedPnL = summary.total_realized_pnl_eur ?? 0;
  const dayChange = summary.day_change;
  const skinsSteamTotalValue = skins.reduce((acc, s) => acc + getSkinSteamValue(s, valuationMode), 0);

  const stableTotalValue = stablecoins.reduce((acc, s) => acc + s.value_eur, 0);

  // Encontrar el mejor y peor activo por rentabilidad según el modo de valoración activo
  const allAssets: RankedAsset[] = [
    ...cryptos.map((c) => {
      const valEurUnit = getCryptoValuationPrice(c.current_price_eur, valuationMode);
      const valTotal = valEurUnit * c.amount;
      const pnl = valTotal - c.total_invested_eur;
      const pct = c.total_invested_eur > 0 ? (pnl / c.total_invested_eur) * 100 : 0;
      return {
        name: c.symbol.toUpperCase(),
        type: 'Cripto',
        pnlPct: pct,
        pnlEur: pnl,
        value: valTotal,
      };
    }),
    ...skins.map((s) => {
      const valEurUnit = getSkinValuationPrice(s, valuationMode);
      const effVal = valEurUnit * s.amount;
      const inv = s.total_invested_eur || s.buy_price_eur * s.amount;
      const pnl = effVal - inv;
      const pct = inv > 0 ? (pnl / inv) * 100 : 0;
      return {
        name: s.market_hash_name,
        type: 'CS Skin',
        pnlPct: pct,
        pnlEur: pnl,
        value: effVal,
      };
    }),
  ];

  // Sin cotización no hay rentabilidad que comparar
  const sortedByPnL = allAssets
    .filter((asset) => asset.value > 0)
    .sort((a, b) => b.pnlPct - a.pnlPct);
  const topGainer = sortedByPnL.length > 0 ? sortedByPnL[0] : null;
  const topLoser = sortedByPnL.length > 0 ? sortedByPnL[sortedByPnL.length - 1] : null;

  const maskClass = privacyClass(isAnonymized);

  const handleUndoTrade = (t: RealizedTrade) => {
    if (!t.can_undo) {
      alert(
        'Esta venta se registró antes de que la app pudiera deshacerlas. Si fue un error, añade las unidades a mano y borra la venta del historial.'
      );
      return;
    }
    if (
      window.confirm(
        `¿Deshacer la venta de "${t.asset_name}"${saleDay(t)} (${formatAmount(t.amount_sold)} u.)? Las unidades volverán a la cartera y la ganancia o pérdida de esta venta dejará de contar. Si ya lo corregiste a mano (añadiste la compra otra vez o aumentaste la cantidad), quita antes esas unidades: si no, contarán dos veces.`
      )
    ) {
      onUndoTrade(t);
    }
  };

  const handleDeleteTrade = (t: RealizedTrade) => {
    if (
      window.confirm(
        `¿Borrar del historial la venta de "${t.asset_name}"${saleDay(t)} (${formatAmount(t.amount_sold)} u.)? Las unidades no volverán a la cartera y su ganancia o pérdida dejará de contar.${t.can_undo ? ' Después no podrás deshacerla.' : ''}`
      )
    ) {
      onDeleteTrade(t);
    }
  };

  return (
    <div className="space-y-6 sm:space-y-8 xl:space-y-6">
      {/* Gráficos de Evolución Temporal y Distribución por Activo (Recharts) */}
      <PortfolioCharts
        snapshots={snapshots}
        isSnapshotsLoading={isSnapshotsLoading}
        cryptos={cryptos}
        skins={skins}
        stablecoins={stablecoins}
        isAnonymized={isAnonymized}
        valuationMode={valuationMode}
      >
        {highlights}
      </PortfolioCharts>

      {/* Indicadores principales */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          label={valuationMode === 'net' ? 'Valor actual neto' : 'Valor actual'}
          icon={Wallet}
          iconColor="text-emerald-400"
          value={formatMaskedCurrency(summary.total_value_eur, isAnonymized)}
          detail="Suma a precio de mercado"
          isAnonymized={isAnonymized}
        />
        <KpiCard
          label="Variación de hoy"
          icon={CalendarClock}
          iconColor={dayChange ? pnlColor(dayChange.eur) : 'text-zinc-400'}
          value={dayChange ? formatMaskedPnl(dayChange.eur, isAnonymized) : '—'}
          valueColor={dayChange ? pnlColor(dayChange.eur) : 'text-zinc-500'}
          detail={
            dayChange ? (
              <>
                <span className={maskClass}>
                  {formatMaskedPercentage(dayChange.pct, isAnonymized)}
                </span>{' '}
                {dayChange.reference}
                {dayChange.missing > 0 && ` • ${dayChange.missing} sin referencia`}
              </>
            ) : (
              'Disponible a partir de mañana'
            )
          }
          title="Cambio de precio de tus posiciones actuales: las criptomonedas en las últimas 24 h y las skins desde el último precio del día anterior. Las compradas después cuentan desde su precio de compra."
          isAnonymized={isAnonymized}
        />
        <KpiCard
          label="Capital invertido"
          icon={PiggyBank}
          iconColor="text-cyan-400"
          value={formatMaskedCurrency(summary.total_invested_eur, isAnonymized)}
          detail="Coste de las posiciones abiertas"
          isAnonymized={isAnonymized}
        />
        <KpiCard
          label="PnL latente"
          icon={summary.total_pnl_eur >= 0 ? TrendingUp : TrendingDown}
          iconColor={pnlColor(summary.total_pnl_eur)}
          value={formatMaskedPnl(summary.total_pnl_eur, isAnonymized)}
          valueColor={pnlColor(summary.total_pnl_eur)}
          detail={
            <>
              <span className={maskClass}>
                {formatMaskedPercentage(summary.total_pnl_percentage, isAnonymized)}
              </span>{' '}
              sobre lo invertido
            </>
          }
          isAnonymized={isAnonymized}
        />
        <KpiCard
          label="PnL realizado"
          icon={Receipt}
          iconColor={pnlColor(realizedPnL)}
          value={formatMaskedPnl(realizedPnL, isAnonymized)}
          valueColor={pnlColor(realizedPnL)}
          detail={`${realizedTrades.length} ${realizedTrades.length === 1 ? 'venta cerrada' : 'ventas cerradas'}`}
          isAnonymized={isAnonymized}
        />
      </div>

      {/* Banner Informativo si Valoración Neta está activa */}
      {valuationMode === 'net' && (
        <div className="flex items-center gap-2.5 p-3 rounded-xl bg-emerald-950/30 border border-emerald-800/40 text-emerald-300 text-xs shadow-sm">
          <Scale className="w-4 h-4 shrink-0 text-emerald-400" />
          <span>
            <strong>Valoración neta activa:</strong> los valores y rentabilidades descuentan la comisión de venta de cada mercado (CSFloat 2 %, Steam 13,04 %, otros mercados de skins 5 %, criptomonedas 0,2 %).
          </span>
        </div>
      )}

      <PriceMoversCard
        cryptos={cryptos}
        skins={skins}
        previousDay={previousDay}
        historySince={historySince}
        onOpenAsset={onOpenAsset}
        isAnonymized={isAnonymized}
        valuationMode={valuationMode}
      />

      {/* Desglose por tipo de activo */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <CategoryCard
          title="Criptomonedas"
          icon={Coins}
          accent="amber"
          data={summary.crypto}
          valueNote={
            stableTotalValue > 0
              ? `Estables: ${formatMaskedCurrency(stableTotalValue, isAnonymized)}`
              : undefined
          }
          onClick={() => onSelectTab('crypto')}
          isAnonymized={isAnonymized}
        />
        <CategoryCard
          title="CS Skins"
          icon={Crosshair}
          accent="purple"
          data={summary.skins}
          valueNote={`Ref. Steam: ${formatMaskedCurrency(skinsSteamTotalValue, isAnonymized)}`}
          onClick={() => onSelectTab('skins')}
          isAnonymized={isAnonymized}
        />
      </div>

      {/* Mejor y peor posición */}
      {topGainer && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <HighlightCard label="Mejor rendimiento" asset={topGainer} isAnonymized={isAnonymized} />
          {topLoser && topLoser !== topGainer && (
            <HighlightCard label="Peor rendimiento" asset={topLoser} isAnonymized={isAnonymized} />
          )}
        </div>
      )}

      {/* Sección de Operaciones Cerradas (Realized Trades) */}
      <div className="rounded-2xl bg-surface border border-zinc-800 shadow-lg overflow-hidden tabular-nums">
        <button
          type="button"
          aria-expanded={isTradesExpanded}
          onClick={() => setIsTradesExpanded(!isTradesExpanded)}
          className="w-full flex items-center justify-between p-5 text-left hover:bg-surface-hover transition-colors cursor-pointer"
        >
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <Receipt className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-zinc-100 flex items-center gap-2">
                <span>Operaciones cerradas</span>
                <span className="text-xs font-normal px-2 py-0.5 rounded-full bg-zinc-800 text-zinc-400">
                  {realizedTrades.length} {realizedTrades.length === 1 ? 'venta' : 'ventas'}
                </span>
              </h3>
              <p className="text-xs text-zinc-400">
                Historial de ventas y su resultado
              </p>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="text-right hidden sm:block">
              <span className="text-xs text-zinc-400 block">PnL realizado</span>
              <span
                className={`text-sm font-bold ${maskClass} ${pnlColor(realizedPnL)}`}
              >
                {formatMaskedPnl(realizedPnL, isAnonymized)}
              </span>
            </div>
            <div className="p-1 rounded-lg text-zinc-400 hover:text-zinc-200">
              {isTradesExpanded ? (
                <ChevronUp className="w-5 h-5" />
              ) : (
                <ChevronDown className="w-5 h-5" />
              )}
            </div>
          </div>
        </button>

        {isTradesExpanded && (
          <div className="border-t border-zinc-800 overflow-x-auto">
            {realizedTrades.length === 0 ? (
              <div className="py-12 px-4 text-center text-zinc-500 text-xs">
                Todavía no hay ventas. Regístralas desde el menú de cada posición, en Criptomonedas o CS Skins.
              </div>
            ) : (
              <table className="w-full text-left text-xs sm:text-sm text-zinc-300">
                <thead className="bg-surface-inset text-2xs font-semibold uppercase tracking-wide text-zinc-400 border-b border-zinc-800">
                  <tr>
                    <th className="py-3 px-4">Fecha</th>
                    <th className="py-3 px-4">Activo</th>
                    <th className="py-3 px-4">Tipo</th>
                    <th className="py-3 px-4 text-right">Cantidad</th>
                    <th className="py-3 px-4 text-right">P. compra</th>
                    <th className="py-3 px-4 text-right">P. venta</th>
                    <th className="py-3 px-4 text-right">Total percibido</th>
                    <th className="py-3 px-4 text-right">PnL</th>
                    <th className="relative py-3 px-3"><span className="sr-only">Acciones</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/60">
                  {realizedTrades.map((t) => {
                    const dateFormatted = t.sold_at
                      ? new Date(t.sold_at).toLocaleString('es-ES', {
                          ...SALE_DAY,
                          hour: '2-digit',
                          minute: '2-digit',
                        })
                      : '—';
                    const totalReceived = t.sell_price_eur * t.amount_sold;

                    return (
                      <tr key={t.id} className="hover:bg-surface-hover transition-colors">
                        <td className="py-3 px-4 text-xs text-zinc-400 whitespace-nowrap">
                          {dateFormatted}
                        </td>
                        <td className="py-3 px-4 font-medium text-zinc-100">
                          <div className="flex items-center gap-2">
                            <span className="font-bold">{t.asset_name}</span>
                            {t.detail && (
                              <span className="px-1.5 py-0.5 text-2xs font-normal bg-zinc-800 text-zinc-400 rounded">
                                {t.detail}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-3 px-4 text-xs">
                          <span
                            className={`px-2 py-0.5 rounded-md text-2xs font-semibold ${
                              t.asset_type === 'crypto'
                                ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                                : 'bg-purple-500/10 text-purple-400 border border-purple-500/20'
                            }`}
                          >
                            {t.asset_type === 'crypto' ? 'Cripto' : 'Skin'}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right text-zinc-200">
                          {formatAmount(t.amount_sold, 6)}
                        </td>
                        <td className={`py-3 px-4 text-right text-zinc-400 ${maskClass}`}>
                          {formatMaskedPrice(t.buy_price_eur, isAnonymized)}
                        </td>
                        <td className={`py-3 px-4 text-right text-zinc-200 ${maskClass}`}>
                          {formatMaskedPrice(t.sell_price_eur, isAnonymized)}
                        </td>
                        <td className={`py-3 px-4 text-right font-semibold text-zinc-100 ${maskClass}`}>
                          {formatMaskedCurrency(totalReceived, isAnonymized)}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <PnlCell
                            eur={t.pnl_eur}
                            pct={t.pnl_percentage}
                            isAnonymized={isAnonymized}
                          />
                          {t.fees_eur > 0 && (
                            <div className={`text-2xs text-zinc-500 ${maskClass}`}>
                              Comisiones: {formatMaskedCurrency(t.fees_eur, isAnonymized)}
                            </div>
                          )}
                        </td>

                        <td className="py-3 px-3">
                          <div className="flex justify-end gap-2">
                            {/* Sin datos para deshacerla sigue activo: al pulsarlo explica por qué */}
                            <button
                              type="button"
                              onClick={() => handleUndoTrade(t)}
                              disabled={isTradeBusy}
                              className={`flex items-center gap-1.5 px-2 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${
                                t.can_undo
                                  ? 'text-zinc-300 hover:text-emerald-400 hover:bg-emerald-950/40'
                                  : 'text-zinc-500 hover:text-zinc-300 hover:bg-zinc-800'
                              }`}
                              aria-label={`Deshacer la venta de ${t.asset_name}${saleDay(t)}${t.can_undo ? '' : ': ver por qué no se puede'}`}
                            >
                              <Undo2 className="w-3.5 h-3.5" />
                              <span>Deshacer</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteTrade(t)}
                              disabled={isTradeBusy}
                              className="p-1.5 rounded-lg text-zinc-500 hover:text-rose-400 hover:bg-rose-950/40 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                              title="Borrar del historial"
                              aria-label={`Borrar del historial la venta de ${t.asset_name}${saleDay(t)}`}
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>

    </div>
  );
};
