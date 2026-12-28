import React, { lazy, useState, useMemo, type ReactNode } from 'react';
import { LineChart, PieChart as PieChartIcon, Info } from 'lucide-react';
import { ChartSlot } from '../../components/ChartSlot';
import type { Overview, PortfolioSnapshot } from '../../types/api';
import { formatShare } from '../../utils/formatters';
import type { EvolutionPoint, MetricMode, Slice } from './PortfolioGraphs';

// Se piden ya, para que lleguen antes que los datos de la cartera
const graphs = import('./PortfolioGraphs');
const EvolutionChart = lazy(() => graphs.then((m) => ({ default: m.EvolutionChart })));
const AllocationDonut = lazy(() => graphs.then((m) => ({ default: m.AllocationDonut })));

interface PortfolioChartsProps {
  snapshots: PortfolioSnapshot[];
  isSnapshotsLoading?: boolean;
  /** Cifras según el modo de valoración. */
  overview: Overview;
  isAnonymized: boolean;
  /** Tarjeta que completa la fila de los gráficos. */
  children: ReactNode;
}

type TimeRange = '7D' | '30D' | '90D' | 'ALL';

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

export const PortfolioCharts: React.FC<PortfolioChartsProps> = ({
  snapshots,
  isSnapshotsLoading = false,
  overview,
  isAnonymized,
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

      return {
        date: s.date,
        shortDate: formatIsoDate(s.date, 'short'),
        fullDate: formatIsoDate(s.date, 'full'),
        value,
        minValueEur: s.min_value_eur,
        maxValueEur: s.max_value_eur,
        invested: s.total_invested_eur,
        pnlEur: s.pnl_eur,
        pnlPct: s.pnl_percentage,
      };
    });
  }, [snapshots, timeRange, metricMode]);

  const slices: Slice[] = overview.allocation.map((slice, index) => ({
    ...slice,
    name: slice.name ?? 'Otros',
    color: slice.name === null ? OTHERS_COLOR : DONUT_COLORS[index % DONUT_COLORS.length],
  }));

  const isSingleSnapshot = evolutionData.length === 1;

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
              <ChartSlot>
                <EvolutionChart
                  data={evolutionData}
                  metricMode={metricMode}
                  isAnonymized={isAnonymized}
                />
              </ChartSlot>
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
              <ChartSlot>
                <AllocationDonut
                  slices={slices}
                  totalEur={overview.total.total_value_eur}
                  isAnonymized={isAnonymized}
                />
              </ChartSlot>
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
