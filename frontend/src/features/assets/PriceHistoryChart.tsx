import React, { useMemo, useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  formatMaskedAmount,
  formatDay,
  formatMaskedPercentage,
  formatMaskedPrice,
  formatShortDay,
  pnlColor,
} from '../../utils/formatters';

const DAY_MS = 86400000;
const PERIODS = [
  { id: '3m', label: '3M', days: 90 },
  { id: '1y', label: '1A', days: 365 },
  { id: 'all', label: 'Todo', days: Infinity },
] as const;
type PeriodId = (typeof PERIODS)[number]['id'];

// Alturas fijas: el degradado se corta a la altura en píxeles del coste medio
const HEIGHT = 320;
const MARGIN = { top: 16, right: 12, bottom: 0, left: 0 };
const X_AXIS_HEIGHT = 28;
// Un coste muy lejano aplastaría la línea del precio: a partir de aquí queda fuera del gráfico
const MAX_STRETCH = 4;

const ABOVE = '#10b981'; // emerald-500
const BELOW = '#f43f5e'; // rose-500

export interface ChartPurchase {
  id: string;
  day: string;
  amount: number;
  priceEur: number;
}

interface ChartPoint {
  time: number;
  day: string;
  price: number;
}

interface PriceHistoryChartProps {
  points: [day: string, priceEur: number][];
  /** 0 si las compras no costaron nada. */
  averageCost: number;
  purchases: ChartPurchase[];
  /** Compras sin fecha: no se pueden marcar. */
  undatedCount: number;
  highlightedId: string | null;
  sourceNote: string;
  isAnonymized: boolean;
}

const toTime = (day: string) => Date.parse(`${day}T00:00:00Z`);

/** Límites del eje: los precios y, si no queda demasiado lejos, el coste medio. */
function getDomain(prices: number[], averageCost: number): [number, number] {
  let min = Math.min(...prices);
  let max = Math.max(...prices);
  const range = max - min || max * 0.1;
  const [minWithCost, maxWithCost] = [Math.min(min, averageCost), Math.max(max, averageCost)];
  if (averageCost > 0 && maxWithCost - minWithCost <= range * MAX_STRETCH) {
    [min, max] = [minWithCost, maxWithCost];
  }
  const padding = Math.max((max - min) * 0.06, max * 0.001); // también con un precio constante
  return [Math.max(0, min - padding), max + padding];
}

/** Marcas en números redondos y los decimales que necesitan. */
function getPriceTicks([min, max]: [number, number]): { ticks: number[]; decimals: number } {
  const rough = (max - min) / 6;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * magnitude >= rough)! * magnitude;
  const ticks = [];
  for (let i = Math.ceil(min / step); i * step <= max; i += 1) ticks.push(i * step);
  let decimals = 0;
  const isWhole = (n: number) => Math.abs(n - Math.round(n)) <= n * 1e-6;
  while (decimals < 12 && !isWhole(step * 10 ** decimals)) decimals += 1;
  return { ticks, decimals };
}

/** Dónde poner la etiqueta del coste para que la línea del precio no la cruce. */
function getCostLabelPosition(data: ChartPoint[], averageCost: number, split: number) {
  const size = Math.ceil(data.length * 0.15);
  const edges = [
    { side: 'Left' as const, prices: data.slice(0, size) },
    { side: 'Right' as const, prices: data.slice(-size) },
  ].map(({ side, prices }) => {
    const gaps = prices.map((p) => p.price - averageCost);
    return { side, above: Math.max(0, ...gaps), below: Math.max(0, ...gaps.map((gap) => -gap)) };
  });
  // El hueco más limpio: aquel por el que el precio menos asoma
  const [best] = edges
    .flatMap(({ side, above, below }) => [
      { position: `insideBottom${side}` as const, overlap: above, room: split },
      { position: `insideTop${side}` as const, overlap: below, room: 1 - split },
    ])
    .filter(({ room }) => room > 0.1)
    .toSorted((a, b) => a.overlap - b.overlap);
  return best.position;
}

/** Primeros de mes repartidos por el período, o sus extremos si dura menos de dos meses. */
function getTimeTicks(start: number, end: number): { ticks: number[]; format: (t: number) => string } {
  const months = (end - start) / (30.44 * DAY_MS);
  const step = [1, 2, 3, 6, 12].find((s) => months / s <= 7) ?? 24;
  const first = new Date(start - 1);
  const ticks = [];
  let month = first.getUTCFullYear() * 12 + first.getUTCMonth() + 1;
  for (month = Math.ceil(month / step) * step; ; month += step) {
    const time = Date.UTC(Math.floor(month / 12), month % 12);
    if (time > end) break;
    ticks.push(time);
  }
  if (ticks.length < 2) {
    return {
      ticks: [start, end],
      format: (t) => formatShortDay(new Date(t).toISOString().slice(0, 10)),
    };
  }
  return {
    ticks,
    format: (t) =>
      new Date(t).toLocaleDateString('es-ES', { timeZone: 'UTC', month: 'short', year: '2-digit' }),
  };
}

interface PriceTooltipProps {
  active?: boolean;
  payload?: { payload?: ChartPoint }[];
  averageCost: number;
  purchases: ChartPurchase[];
  /** Las compras a esta distancia del cursor también se muestran. */
  reachMs: number;
  isAnonymized: boolean;
}

const PriceTooltip: React.FC<PriceTooltipProps> = ({
  active,
  payload,
  averageCost,
  purchases,
  reachMs,
  isAnonymized,
}) => {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  const pct = averageCost > 0 ? (point.price / averageCost - 1) * 100 : null;
  const near = purchases.filter((p) => Math.abs(toTime(p.day) - point.time) <= reachMs);

  return (
    <div className="bg-zinc-900 border border-zinc-700 rounded-xl px-3.5 py-2.5 shadow-2xl text-xs space-y-1.5 min-w-[170px] tabular-nums">
      <div className="font-semibold text-zinc-200 border-b border-zinc-800 pb-1">
        {formatDay(point.day)}
      </div>
      <div className="flex items-center justify-between gap-4">
        <span className="text-zinc-400">Precio</span>
        <span className="font-semibold text-zinc-100">
          {formatMaskedPrice(point.price, isAnonymized)}
        </span>
      </div>
      {pct !== null && (
        <div className="flex items-center justify-between gap-4">
          <span className="text-zinc-400">Sobre tu coste</span>
          <span className={`font-semibold ${pnlColor(pct)}`}>
            {formatMaskedPercentage(pct, isAnonymized)}
          </span>
        </div>
      )}
      {near.length > 0 && (
        <div className="pt-1.5 border-t border-zinc-800 space-y-1">
          {near.slice(0, 4).map((p) => (
            <div key={p.id} className="flex items-center gap-1.5 text-zinc-300">
              <span className="w-2 h-2 rounded-full bg-zinc-100 shrink-0" />
              <span>
                {formatShortDay(p.day)}: compra de {formatMaskedAmount(p.amount, isAnonymized, 6)} a{' '}
                {formatMaskedPrice(p.priceEur, isAnonymized)}
              </span>
            </div>
          ))}
          {near.length > 4 && <div className="text-zinc-500">y {near.length - 4} más</div>}
        </div>
      )}
    </div>
  );
};

/** Precio de un activo respecto a tu coste medio, con tus compras marcadas. */
export const PriceHistoryChart: React.FC<PriceHistoryChartProps> = ({
  points,
  averageCost,
  purchases,
  undatedCount,
  highlightedId,
  sourceNote,
  isAnonymized,
}) => {
  const [period, setPeriod] = useState<PeriodId>('all');
  const { days } = PERIODS.find((p) => p.id === period)!;

  const chart = useMemo(() => {
    const all: ChartPoint[] = points.map(([day, price]) => ({ time: toTime(day), day, price }));
    const last = all[all.length - 1];
    const data = all.filter((p) => p.time >= last.time - days * DAY_MS);
    const start = data[0].time;
    const visible = purchases.filter((p) => toTime(p.day) >= start);
    // Una compra puede ser posterior al último precio
    const end = Math.max(last.time, ...visible.map((p) => toTime(p.day)));
    const domain = getDomain(
      [...data.map((p) => p.price), ...visible.map((p) => p.priceEur)],
      averageCost
    );
    return {
      data,
      visible,
      domain,
      priceAxis: getPriceTicks(domain),
      timeDomain: [start, end],
      timeAxis: getTimeTicks(start, end),
      reachMs: Math.max(DAY_MS / 2, (end - start) * 0.008),
    };
  }, [points, purchases, averageCost, days]);

  // Una skin que casi no se vende puede no tener ni dos precios en un período corto
  const secondLast = toTime(points[points.length - 2][0]);
  const daysToSecondLast = (toTime(points[points.length - 1][0]) - secondLast) / DAY_MS;

  const { data, visible, domain, priceAxis, timeAxis } = chart;
  const [min, max] = domain;
  const split = Math.min(1, Math.max(0, (max - averageCost) / (max - min)));
  const isCostVisible = averageCost > min && averageCost < max;
  const hidden = purchases.length - visible.length;
  const costText = `Coste medio ${formatMaskedPrice(averageCost, isAnonymized)}`;

  const gradient = (id: string, edgeOpacity: number, costOpacity: number) => (
    <linearGradient
      id={id}
      gradientUnits="userSpaceOnUse"
      x1="0"
      x2="0"
      y1={MARGIN.top}
      y2={HEIGHT - MARGIN.bottom - X_AXIS_HEIGHT}
    >
      <stop offset={0} stopColor={ABOVE} stopOpacity={edgeOpacity} />
      <stop offset={split} stopColor={ABOVE} stopOpacity={costOpacity} />
      <stop offset={split} stopColor={BELOW} stopOpacity={costOpacity} />
      <stop offset={1} stopColor={BELOW} stopOpacity={edgeOpacity} />
    </linearGradient>
  );

  // La destacada se dibuja la última para que quede encima
  const dots = visible.toSorted((a, b) => Number(a.id === highlightedId) - Number(b.id === highlightedId));
  const isHighlighting = visible.some((p) => p.id === highlightedId);

  return (
    <div className="tabular-nums">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <h3 className="text-sm sm:text-base font-bold text-zinc-100">Precio y tus compras</h3>
        <div className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950/80 border border-zinc-800 text-2xs font-medium">
          {PERIODS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={period === p.id}
              disabled={daysToSecondLast > p.days}
              onClick={() => setPeriod(p.id)}
              className={`px-2.5 py-1 rounded-md transition-colors cursor-pointer disabled:opacity-40 disabled:pointer-events-none ${
                period === p.id
                  ? 'bg-emerald-600 text-white font-semibold'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      <ResponsiveContainer width="100%" height={HEIGHT} minWidth={0}>
        <AreaChart data={data} margin={MARGIN}>
          <defs>
            {gradient('assetPriceStroke', 1, 1)}
            {gradient('assetPriceFill', 0.35, 0.04)}
          </defs>
          <CartesianGrid
            strokeDasharray="3 3"
            stroke="#27272a"
            vertical={false}
            horizontalValues={priceAxis.ticks}
          />
          <XAxis
            dataKey="time"
            type="number"
            scale="time"
            domain={chart.timeDomain}
            height={X_AXIS_HEIGHT}
            ticks={timeAxis.ticks}
            tickFormatter={timeAxis.format}
            interval="equidistantPreserveStart"
            tick={{ fill: '#a1a1aa', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            minTickGap={16}
          />
          <YAxis
            type="number"
            domain={domain}
            ticks={priceAxis.ticks}
            width="auto"
            tick={{ fill: '#a1a1aa', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(value: number) =>
              isAnonymized
                ? '•••• €'
                : `${value.toLocaleString('es-ES', {
                    minimumFractionDigits: priceAxis.decimals,
                    maximumFractionDigits: priceAxis.decimals,
                  })} €`
            }
          />
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: '#52525b' }}
            content={
              <PriceTooltip
                averageCost={averageCost}
                purchases={visible}
                reachMs={chart.reachMs}
                isAnonymized={isAnonymized}
              />
            }
          />
          <Area
            type="linear"
            dataKey="price"
            baseValue={Math.min(max, Math.max(min, averageCost))}
            stroke="url(#assetPriceStroke)"
            strokeWidth={2}
            fill="url(#assetPriceFill)"
            fillOpacity={1}
            isAnimationActive={false}
            activeDot={{ r: 4, fill: '#a1a1aa', stroke: '#141417', strokeWidth: 2 }}
          />
          {isCostVisible && (
            <ReferenceLine
              y={averageCost}
              stroke="#d4d4d8"
              strokeDasharray="5 4"
              label={{
                value: costText,
                position: getCostLabelPosition(data, averageCost, split),
                fill: '#e4e4e7',
                fontSize: 11,
                style: { paintOrder: 'stroke', stroke: '#141417', strokeWidth: 4 },
              }}
            />
          )}
          {dots.map((p) => {
            const isHighlighted = p.id === highlightedId;
            return (
              <ReferenceDot
                key={p.id}
                x={toTime(p.day)}
                y={p.priceEur}
                r={isHighlighted ? 8 : 5}
                fill="#fafafa"
                fillOpacity={isHighlighting && !isHighlighted ? 0.35 : 1}
                stroke="#141417"
                strokeWidth={2}
                style={{ pointerEvents: 'none' }}
              />
            );
          })}
        </AreaChart>
      </ResponsiveContainer>

      <div className="mt-3 pt-3 border-t border-zinc-800/70 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-2xs text-zinc-400">
        {averageCost > 0 && (
          <>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-0.5 rounded-full bg-emerald-500" />
              Por encima de tu coste
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-0.5 rounded-full bg-rose-500" />
              Por debajo
            </span>
            {!isCostVisible && (
              <span>
                {costText}, {averageCost >= max ? 'más arriba' : 'más abajo'} de lo que se ve
              </span>
            )}
          </>
        )}
        {visible.length > 0 && (
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-zinc-100" />
            Tus compras
          </span>
        )}
        {hidden > 0 && (
          <span>
            {hidden === 1 ? '1 compra es anterior' : `${hidden} compras son anteriores`} a lo que se ve
          </span>
        )}
        {undatedCount > 0 && (
          <span className="text-amber-300">
            {undatedCount === 1 ? '1 compra sin marcar' : `${undatedCount} compras sin marcar`}: falta su
            fecha
          </span>
        )}
        <span className="sm:ml-auto text-zinc-500">{sourceNote}</span>
      </div>
    </div>
  );
};
