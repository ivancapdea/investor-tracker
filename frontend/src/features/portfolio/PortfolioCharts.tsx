import React, { useState, useMemo, type ReactNode } from 'react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import { LineChart, PieChart as PieChartIcon, Info } from 'lucide-react';
import type {
  CryptoInvestment,
  PortfolioSnapshot,
  SkinInvestment,
  StablecoinBalance,
} from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import {
  formatAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatShare,
  getCryptoValue,
  getSkinValue,
  pnlColor,
  privacyClass,
} from '../../utils/formatters';

interface PortfolioChartsProps {
  snapshots: PortfolioSnapshot[];
  isSnapshotsLoading?: boolean;
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  stablecoins: StablecoinBalance[];
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  /** Tarjeta que completa la fila de los gráficos. */
  children: ReactNode;
}

type TimeRange = '7D' | '30D' | '90D' | 'ALL';
type MetricMode = 'total' | 'crypto' | 'skins';

interface EvolutionPoint {
  date: string;
  shortDate: string;
  fullDate: string;
  value: number;
  minValueEur: number | null;
  maxValueEur: number | null;
  invested: number;
  pnlEur: number;
  pnlPct: number;
}

interface AllocationSlice {
  name: string;
  value: number;
  percentage: number;
  color: string;
}

interface TooltipPayloadItem<T> {
  payload?: T;
}

interface CustomTooltipProps<T> {
  active?: boolean;
  payload?: TooltipPayloadItem<T>[];
}

const DONUT_COLORS = [
  '#10b981', // emerald-500
  '#f59e0b', // amber-500
  '#a855f7', // purple-500
  '#06b6d4', // cyan-500
  '#f43f5e', // rose-500
  '#6366f1', // indigo-500
];
const OTHERS_COLOR = '#71717a'; // zinc-500

function formatIsoDate(dateStr: string, mode: 'short' | 'full'): string {
  const parts = dateStr.split('-').map(Number);
  if (parts.length !== 3 || parts.some(isNaN)) return dateStr;
  const d = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  if (mode === 'short') {
    return d.toLocaleDateString('es-ES', {
      timeZone: 'UTC',
      day: '2-digit',
      month: 'short',
    });
  }
  return d.toLocaleDateString('es-ES', {
    timeZone: 'UTC',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

const EvolutionTooltip: React.FC<
  CustomTooltipProps<EvolutionPoint> & {
    metricMode: MetricMode;
    isAnonymized: boolean;
  }
> = ({ active, payload, metricMode, isAnonymized }) => {
  if (!active || !payload || payload.length === 0 || !payload[0]?.payload) {
    return null;
  }

  const point = payload[0].payload;
  const metricLabel =
    metricMode === 'total'
      ? 'Valor de la cartera'
      : metricMode === 'crypto'
      ? 'Valor Cripto'
      : 'Valor CS Skins';

  return (
    <div className="bg-zinc-900 border border-zinc-700 rounded-xl px-3.5 py-2.5 shadow-2xl text-xs space-y-1.5 min-w-[190px]">
      <div className="font-semibold text-zinc-200 border-b border-zinc-800 pb-1">
        {point.fullDate}
      </div>

      <div className="flex items-center justify-between gap-4">
        <span className="text-zinc-400 flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-emerald-500 inline-block" />
          {metricLabel}
        </span>
        <span className="tabular-nums font-semibold text-zinc-100">
          {formatMaskedCurrency(point.value, isAnonymized)}
        </span>
      </div>

      {metricMode === 'total' && (
        <>
          <div className="flex items-center justify-between gap-4">
            <span className="text-zinc-400 flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-zinc-500 inline-block" />
              Invertido
            </span>
            <span className="tabular-nums text-zinc-300">
              {formatMaskedCurrency(point.invested, isAnonymized)}
            </span>
          </div>

          {(point.minValueEur !== null || point.maxValueEur !== null) && (
            <div className="flex items-center justify-between gap-4 text-2xs">
              <span className="text-zinc-500">Mín / Máx día</span>
              <span className="tabular-nums text-zinc-300">
                {formatMaskedCurrency(point.minValueEur ?? point.value, isAnonymized)} /{' '}
                {formatMaskedCurrency(point.maxValueEur ?? point.value, isAnonymized)}
              </span>
            </div>
          )}

          <div className="flex items-center justify-between gap-4 pt-1 border-t border-zinc-800">
            <span className="text-zinc-400">PnL latente</span>
            <span className={`font-semibold ${pnlColor(point.pnlEur)}`}>
              {formatMaskedPnl(point.pnlEur, isAnonymized)} (
              {formatMaskedPercentage(point.pnlPct, isAnonymized)})
            </span>
          </div>
        </>
      )}
    </div>
  );
};

const AllocationTooltip: React.FC<
  CustomTooltipProps<AllocationSlice> & { isAnonymized: boolean }
> = ({ active, payload, isAnonymized }) => {
  if (!active || !payload || payload.length === 0 || !payload[0]?.payload) {
    return null;
  }

  const slice = payload[0].payload;

  return (
    <div className="bg-zinc-900 border border-zinc-700 rounded-xl px-3 py-2 shadow-2xl text-xs space-y-1">
      <div className="flex items-center gap-2 font-semibold text-zinc-100">
        <span
          className="w-2.5 h-2.5 rounded-full shrink-0"
          style={{ backgroundColor: slice.color }}
        />
        <span className="max-w-[180px] truncate">{slice.name}</span>
      </div>
      <div className="flex items-center justify-between gap-4 text-zinc-300 tabular-nums">
        <span>{formatMaskedCurrency(slice.value, isAnonymized)}</span>
        <span className="font-semibold">
          {formatShare(slice.percentage)}
        </span>
      </div>
    </div>
  );
};

export const PortfolioCharts: React.FC<PortfolioChartsProps> = ({
  snapshots,
  isSnapshotsLoading = false,
  cryptos,
  skins,
  stablecoins,
  isAnonymized,
  valuationMode,
  children,
}) => {
  const [timeRange, setTimeRange] = useState<TimeRange>('30D');
  const [metricMode, setMetricMode] = useState<MetricMode>('total');

  // Filtrado por rango temporal y mapeo según la métrica seleccionada
  const evolutionData: EvolutionPoint[] = useMemo(() => {
    if (!snapshots || snapshots.length === 0) return [];

    let filtered = snapshots;
    if (timeRange !== 'ALL') {
      const daysMap: Record<Exclude<TimeRange, 'ALL'>, number> = {
        '7D': 7,
        '30D': 30,
        '90D': 90,
      };
      const cutoff = new Date();
      cutoff.setUTCDate(cutoff.getUTCDate() - daysMap[timeRange]);
      const cutoffStr = cutoff.toISOString().slice(0, 10);
      const sliced = snapshots.filter((s) => s.date >= cutoffStr);
      // Si el rango seleccionado no tiene puntos previos, al menos conservar el último disponible si existe
      filtered = sliced.length > 0 ? sliced : snapshots.slice(-1);
    }

    return filtered.map((s) => {
      const value =
        metricMode === 'total'
          ? s.total_value_eur
          : metricMode === 'crypto'
          ? s.crypto_value_eur
          : s.skins_value_eur;
      const invested = s.total_invested_eur;
      const pnlEur = value - invested;
      const pnlPct = invested > 0 ? (pnlEur / invested) * 100 : 0;

      return {
        date: s.date,
        shortDate: formatIsoDate(s.date, 'short'),
        fullDate: formatIsoDate(s.date, 'full'),
        value,
        minValueEur: s.min_value_eur ?? null,
        maxValueEur: s.max_value_eur ?? null,
        invested,
        pnlEur,
        pnlPct,
      };
    });
  }, [snapshots, timeRange, metricMode]);

  // Cálculo de distribución por activo (Top 6 + "Otros"), respetando Bruto / Neto
  const { slices, totalPortfolioEur } = useMemo(() => {
    const grouped = new Map<string, number>();

    for (const c of cryptos) {
      const val = getCryptoValue(c, valuationMode);
      if (val > 0) {
        const label = c.symbol.trim().toUpperCase();
        grouped.set(label, (grouped.get(label) || 0) + val);
      }
    }

    for (const s of skins) {
      const val = getSkinValue(s, valuationMode);
      if (val > 0) {
        const label = s.wear ? `${s.market_hash_name} (${s.wear})` : s.market_hash_name;
        grouped.set(label, (grouped.get(label) || 0) + val);
      }
    }

    for (const { symbol, value_eur } of stablecoins) {
      grouped.set(symbol, (grouped.get(symbol) || 0) + value_eur);
    }

    const sorted = Array.from(grouped.entries())
      .map(([name, value]) => ({ name, value }))
      .sort((a, b) => b.value - a.value);

    const total = sorted.reduce((acc, item) => acc + item.value, 0);
    if (total <= 0) {
      return { slices: [] as AllocationSlice[], totalPortfolioEur: 0 };
    }

    const top6 = sorted.slice(0, 6).map((item, idx) => ({
      name: item.name,
      value: item.value,
      percentage: (item.value / total) * 100,
      color: DONUT_COLORS[idx % DONUT_COLORS.length],
    }));

    const rest = sorted.slice(6);
    if (rest.length > 0) {
      const othersValue = rest.reduce((acc, item) => acc + item.value, 0);
      if (othersValue > 0) {
        top6.push({
          name: 'Otros',
          value: othersValue,
          percentage: (othersValue / total) * 100,
          color: OTHERS_COLOR,
        });
      }
    }

    return { slices: top6, totalPortfolioEur: total };
  }, [cryptos, skins, stablecoins, valuationMode]);

  const isSingleSnapshot = evolutionData.length === 1;
  const maskClass = privacyClass(isAnonymized);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 xl:grid-cols-4 gap-6">
      {/* Tarjeta 1 (2/3 del ancho; la mitad en la fila de tres): Evolución Temporal del Patrimonio */}
      <div className="lg:col-span-2 bg-surface border border-zinc-800 rounded-2xl p-5 xl:p-4 shadow-lg flex flex-col">
        <div className="flex flex-col sm:flex-row sm:items-center xl:flex-wrap justify-between gap-3 mb-4">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <LineChart className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm sm:text-base font-bold text-zinc-100">
                Evolución de la cartera
              </h3>
              <p className="text-2xs text-zinc-400">
                Valor diario en euros, sin descontar comisiones
              </p>
            </div>
          </div>

          {/* Controles de Métrica y Rango Temporal */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950/80 border border-zinc-800 text-2xs font-medium">
              {(
                [
                  { id: 'total', label: 'Total' },
                  { id: 'crypto', label: 'Cripto' },
                  { id: 'skins', label: 'CS Skins' },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setMetricMode(m.id)}
                  className={`px-2 py-1 rounded-md transition-colors cursor-pointer ${
                    metricMode === m.id
                      ? 'bg-zinc-800 text-emerald-400 font-semibold'
                      : 'text-zinc-400 hover:text-zinc-200'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            <div className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950/80 border border-zinc-800 text-2xs font-medium">
              {(
                [
                  { id: '7D', label: '7D' },
                  { id: '30D', label: '30D' },
                  { id: '90D', label: '90D' },
                  { id: 'ALL', label: 'Todo' },
                ] as const
              ).map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setTimeRange(r.id)}
                  className={`px-2 py-1 rounded-md transition-colors cursor-pointer ${
                    timeRange === r.id
                      ? 'bg-emerald-600 text-white font-semibold'
                      : 'text-zinc-400 hover:text-zinc-200'
                  }`}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Gráfico AreaChart */}
        <div className="relative flex-1 min-h-64 sm:min-h-72 xl:min-h-56">
          <div className="absolute inset-0">
            {evolutionData.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center text-xs text-zinc-500 border border-dashed border-zinc-800 rounded-xl px-4">
                {isSnapshotsLoading
                  ? 'Cargando serie histórica...'
                  : 'Todavía no hay datos. El primer punto se guarda en cuanto haya cotizaciones.'}
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <AreaChart
                  data={evolutionData}
                  margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
                >
                  <defs>
                    <linearGradient id="portfolioEmeraldGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke="#27272a"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="shortDate"
                    stroke="#71717a"
                    tick={{ fill: '#a1a1aa', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    minTickGap={24}
                  />
                  <YAxis
                    stroke="#71717a"
                    width={72}
                    tick={{ fill: '#a1a1aa', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    domain={['auto', 'auto']}
                    tickFormatter={(val: number) =>
                      isAnonymized
                        ? '•••• €'
                        : `${formatAmount(val, 0)} €`
                    }
                  />
                  <Tooltip
                    content={
                      <EvolutionTooltip
                        metricMode={metricMode}
                        isAnonymized={isAnonymized}
                      />
                    }
                  />
                  {metricMode === 'total' && (
                    <Area
                      type="monotone"
                      dataKey="invested"
                      name="Capital invertido"
                      stroke="#71717a"
                      strokeWidth={2}
                      strokeDasharray="5 5"
                      fill="none"
                      fillOpacity={0}
                      dot={
                        isSingleSnapshot
                          ? { r: 4, fill: '#71717a', stroke: '#09090b', strokeWidth: 1.5 }
                          : false
                      }
                      activeDot={{ r: 4, fill: '#71717a', stroke: '#09090b', strokeWidth: 1.5 }}
                    />
                  )}
                  <Area
                    type="monotone"
                    dataKey="value"
                    name="Valor de la cartera"
                    stroke="#10b981"
                    strokeWidth={2.5}
                    fillOpacity={1}
                    fill="url(#portfolioEmeraldGrad)"
                    dot={
                      isSingleSnapshot
                        ? { r: 5, fill: '#10b981', stroke: '#09090b', strokeWidth: 2 }
                        : false
                    }
                    activeDot={{ r: 5, fill: '#10b981', stroke: '#09090b', strokeWidth: 2 }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        {/* Pie de tarjeta: leyenda / nota del primer día */}
        <div className="mt-3 pt-3 border-t border-zinc-800/70 flex flex-wrap items-center justify-between gap-2 text-2xs text-zinc-400">
          <div className="flex items-center gap-4">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-0.5 bg-emerald-500 inline-block rounded-full" />
              <span>
                {metricMode === 'total'
                  ? 'Valor de la cartera'
                  : metricMode === 'crypto'
                  ? 'Valor Cripto'
                  : 'Valor CS Skins'}
              </span>
            </span>
            {metricMode === 'total' && (
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 border-t-2 border-dashed border-zinc-500 inline-block" />
                <span>Capital invertido</span>
              </span>
            )}
          </div>

          {isSingleSnapshot && (
            <span className="inline-flex items-center gap-1.5 text-zinc-400">
              <Info className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span>
                Primer punto guardado. Se añadirá uno cada día que uses la app.
              </span>
            </span>
          )}
        </div>
      </div>

      {/* Tarjeta 2 (1/3 del ancho; un cuarto en la fila de tres): Distribución por Activo (Donut PieChart) */}
      <div className="lg:col-span-1 bg-surface border border-zinc-800 rounded-2xl p-5 xl:p-4 shadow-lg flex flex-col">
        <div className="flex items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-purple-500/10 text-purple-400 border border-purple-500/20">
              <PieChartIcon className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm sm:text-base font-bold text-zinc-100">
                Distribución por activo
              </h3>
              <p className="text-2xs text-zinc-400">
                Los 6 activos con más peso
              </p>
            </div>
          </div>
        </div>

        {slices.length === 0 ? (
          <div className="flex-1 min-h-[220px] flex items-center justify-center text-center text-xs text-zinc-500 border border-dashed border-zinc-800 rounded-xl px-4">
            No hay activos con valoración positiva para mostrar la distribución.
          </div>
        ) : (
          <div className="flex-1 flex flex-col justify-between">
            {/* Gráfico Donut */}
            <div className="h-48 xl:h-40 w-full min-w-0 relative">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <PieChart>
                  <Pie
                    data={slices}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={52}
                    outerRadius={78}
                    paddingAngle={2}
                    stroke="none"
                  >
                    {slices.map((entry) => (
                      <Cell key={entry.name} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip content={<AllocationTooltip isAnonymized={isAnonymized} />} />
                </PieChart>
              </ResponsiveContainer>

              {/* Centro del Donut */}
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-2xs uppercase tracking-wider text-zinc-500">
                  Total
                </span>
                <span className={`text-xs tabular-nums font-bold text-zinc-200 ${maskClass}`}>
                  {formatMaskedCurrency(totalPortfolioEur, isAnonymized)}
                </span>
              </div>
            </div>

            {/* Leyenda inferior */}
            <div className="mt-3 pt-3 xl:mt-2 xl:pt-2 border-t border-zinc-800/70 space-y-1.5 xl:space-y-1">
              {slices.map((entry) => (
                <div
                  key={entry.name}
                  className="flex items-center justify-between gap-2 text-xs"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="w-2.5 h-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: entry.color }}
                    />
                    <span
                      className="text-zinc-300 truncate"
                      title={entry.name}
                    >
                      {entry.name}
                    </span>
                  </div>
                  <span className="tabular-nums font-semibold text-zinc-200 shrink-0">
                    {formatShare(entry.percentage)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {children}
    </div>
  );
};
