import React from 'react';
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
import type { AllocationSlice } from '../../types/api';
import {
  formatAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatShare,
  pnlColor,
  privacyClass,
} from '../../utils/formatters';

export type MetricMode = 'total' | 'crypto' | 'skins';

export interface EvolutionPoint {
  date: string;
  shortDate: string;
  fullDate: string;
  value: number;
  minValueEur: number;
  maxValueEur: number;
  invested: number;
  pnlEur: number;
  pnlPct: number;
}

export interface Slice extends AllocationSlice {
  name: string;
  color: string;
}

interface TooltipPayloadItem<T> {
  payload?: T;
}

interface CustomTooltipProps<T> {
  active?: boolean;
  payload?: TooltipPayloadItem<T>[];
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

          <div className="flex items-center justify-between gap-4 text-2xs">
            <span className="text-zinc-500">Mín / Máx día</span>
            <span className="tabular-nums text-zinc-300">
              {formatMaskedCurrency(point.minValueEur, isAnonymized)} /{' '}
              {formatMaskedCurrency(point.maxValueEur, isAnonymized)}
            </span>
          </div>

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
  CustomTooltipProps<Slice> & { isAnonymized: boolean }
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
        <span>{formatMaskedCurrency(slice.value_eur, isAnonymized)}</span>
        <span className="font-semibold">
          {formatShare(slice.percentage)}
        </span>
      </div>
    </div>
  );
};

interface EvolutionChartProps {
  data: EvolutionPoint[];
  metricMode: MetricMode;
  isAnonymized: boolean;
}

/** Valor de la cartera día a día; con las dos partes sumadas, también lo invertido. */
export const EvolutionChart: React.FC<EvolutionChartProps> = ({
  data,
  metricMode,
  isAnonymized,
}) => {
  const isSingleSnapshot = data.length === 1;
  return (
    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
      <AreaChart
        data={data}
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
  );
};

interface AllocationDonutProps {
  slices: Slice[];
  totalEur: number;
  isAnonymized: boolean;
}

/** Reparto del valor entre activos, con el total en el centro. */
export const AllocationDonut: React.FC<AllocationDonutProps> = ({
  slices,
  totalEur,
  isAnonymized,
}) => (
  <>
    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
      <PieChart>
        <Pie
          data={slices}
          dataKey="value_eur"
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
      <span className={`text-xs tabular-nums font-bold text-zinc-200 ${privacyClass(isAnonymized)}`}>
        {formatMaskedCurrency(totalEur, isAnonymized)}
      </span>
    </div>
  </>
);
