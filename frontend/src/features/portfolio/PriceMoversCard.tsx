import React, { useMemo, useState } from 'react';
import {
  ArrowUpDown,
  ChartBar,
  List,
  TrendingDown,
  TrendingUp,
  TriangleAlert,
} from 'lucide-react';
import type {
  ChangePeriod,
  CryptoInvestment,
  SkinInvestment,
  ValuationMode,
} from '../../types/investments';
import {
  formatMaskedPercentage,
  formatMaskedPnl,
  formatMaskedPrice,
  formatPrice,
  formatShortDay,
  formatSince,
  formatWholePercentage,
  privacyClass,
} from '../../utils/formatters';
import {
  getCryptoMovers,
  getSkinMovers,
  MIN_SKIN_CHANGE_EUR,
  type AssetKind,
  type PriceMover,
  type PriceMovers,
} from '../../utils/priceMovers';

const PERIODS = [
  { id: '1d', label: '24 h', days: 1 },
  { id: '7d', label: '7D', days: 7 },
  { id: '30d', label: '30D', days: 30 },
] as const satisfies readonly { id: ChangePeriod; label: string; days: number }[];

type MoversView = 'list' | 'bars';
const VIEW_STORAGE_KEY = 'investor_app_movers_view';

const DOTS: Record<AssetKind, string> = { crypto: 'bg-amber-500', skins: 'bg-purple-500' };

/** Movimientos de un tipo de activo y con qué se comparan. */
interface MoversGroup {
  kind: AssetKind;
  title: string;
  movers: PriceMovers;
  /** Referencia de la comparación o, si no hay datos, el motivo. */
  note: string;
}

interface ViewProps {
  groups: MoversGroup[];
  onSelect: (mover: PriceMover) => void;
  isAnonymized: boolean;
}

const Dot: React.FC<{ kind: AssetKind }> = ({ kind }) => (
  <span className={`w-2 h-2 rounded-full shrink-0 ${DOTS[kind]}`} />
);

/** Lo que no cabe en la fila: precio y rentabilidad desde la compra. */
function moverTitle(mover: PriceMover, isAnonymized: boolean): string {
  return [
    mover.name,
    `Precio: ${formatMaskedPrice(mover.price, isAnonymized)}`,
    `Tu PnL desde la compra: ${formatMaskedPnl(mover.pnlEur, isAnonymized)} (${formatMaskedPercentage(mover.pnlPct, isAnonymized)})`,
    'Pulsa para verlo en la tabla',
  ].join('\n');
}

const unconfirmedText = (steamPct: number) => `Sin confirmar: Steam ${formatWholePercentage(steamPct)}`;
const UNCONFIRMED_HELP =
  'En Steam el precio se ha movido en sentido contrario. El precio usado es el de la oferta más barata, que puede saltar con una sola venta.';

const LIST_ROW = 'grid grid-cols-[0.5rem_minmax(0,1fr)_auto_4.75rem] items-center gap-2.5';

/** Dos listas, una línea por activo: a la izquierda lo que sube y a la derecha lo que baja. */
const MoversList: React.FC<ViewProps> = ({ groups, onSelect, isAnonymized }) => {
  const mask = privacyClass(isAnonymized);
  const columns = [
    {
      label: 'Suben',
      icon: TrendingUp,
      color: 'text-emerald-400',
      empty: 'Ninguna subida',
      rows: groups.flatMap((g) => g.movers.up).sort((a, b) => b.pct - a.pct),
    },
    {
      label: 'Bajan',
      icon: TrendingDown,
      color: 'text-rose-400',
      empty: 'Ninguna bajada',
      rows: groups.flatMap((g) => g.movers.down).sort((a, b) => a.pct - b.pct),
    },
  ];

  return (
    <>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-x-10 gap-y-6">
        {columns.map(({ label, icon: Icon, color, empty, rows }) => (
          <div key={label} className="min-w-0">
            <div className={`${LIST_ROW} pb-2 text-2xs text-zinc-500`}>
              <h4 className={`col-span-2 flex items-center gap-1.5 text-xs font-semibold ${color}`}>
                <Icon className="w-4 h-4" />
                {label}
              </h4>
              <span title="Lo que supone el cambio para las unidades que tienes ahora">Para ti</span>
              <span className="text-right">Precio</span>
            </div>
            <ul className="divide-y divide-zinc-800/60 border-t border-zinc-800/60">
              {rows.length === 0 && <li className="py-3 text-xs text-zinc-500">{empty}</li>}
              {rows.map((mover) => (
                <li key={`${mover.kind}-${mover.name}`}>
                  <button
                    type="button"
                    onClick={() => onSelect(mover)}
                    title={moverTitle(mover, isAnonymized)}
                    className={`${LIST_ROW} w-full py-2 text-left hover:bg-surface-hover transition-colors cursor-pointer`}
                  >
                    <Dot kind={mover.kind} />
                    <span className="min-w-0">
                      <span className="block font-medium text-zinc-100 line-clamp-2">{mover.name}</span>
                      {mover.opposingSteamPct !== null && (
                        <span className="block text-2xs text-amber-400" title={UNCONFIRMED_HELP}>
                          {unconfirmedText(mover.opposingSteamPct)}
                        </span>
                      )}
                    </span>
                    <span className={`text-xs text-zinc-400 whitespace-nowrap ${mask}`}>
                      {formatMaskedPnl(mover.changeEur, isAnonymized)}
                    </span>
                    <span className={`text-right font-semibold whitespace-nowrap ${color} ${mask}`}>
                      {formatMaskedPercentage(mover.pct, isAnonymized)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap gap-x-5 gap-y-1 mt-4 text-2xs text-zinc-400">
        {groups.map((g) => (
          <span key={g.kind} className="inline-flex items-center gap-1.5">
            <Dot kind={g.kind} />
            {g.title}: {g.note}
          </span>
        ))}
      </div>
    </>
  );
};

// Hueco a cada lado de las barras para que quepa su porcentaje
const BAR_LABEL_PX = 66;

/** Barras a ambos lados del cero, con la misma escala en cripto y skins para poder compararlas. */
const MoversBars: React.FC<ViewProps> = ({ groups, onSelect, isAnonymized }) => {
  const all = groups.flatMap((g) => [...g.movers.up, ...g.movers.down]);
  const highest = Math.max(0, ...all.map((m) => m.pct));
  const lowest = Math.max(0, ...all.map((m) => -m.pct));
  const range = highest + lowest;
  const zero = range > 0 ? (lowest / range) * 100 : 0;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-x-10 gap-y-6">
      {groups.map(({ kind, title, movers, note }) => {
        const rows = [...movers.up, ...movers.down.toReversed()];
        return (
          <div key={kind} className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-2 mb-2">
              <Dot kind={kind} />
              <h4 className="text-xs font-semibold text-zinc-200">{title}</h4>
              <span className="text-2xs text-zinc-400">{note}</span>
            </div>
            {rows.length === 0 && movers.hasData && (
              <p className="py-3 text-xs text-zinc-500">Ningún cambio</p>
            )}
            {rows.map((mover) => {
              const isUp = mover.pct > 0;
              const width = `max(2px, ${(Math.abs(mover.pct) / range) * 100}%)`;
              const side = isUp ? 'left' : 'right';
              const start = isUp ? zero : 100 - zero;
              return (
                <button
                  key={mover.name}
                  type="button"
                  onClick={() => onSelect(mover)}
                  title={moverTitle(mover, isAnonymized)}
                  className="w-full h-8 grid grid-cols-[6.5rem_minmax(0,1fr)] sm:grid-cols-[11rem_minmax(0,1fr)] items-center gap-3 text-left hover:bg-surface-hover transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-1.5 min-w-0">
                    <span className="truncate font-medium text-zinc-100">{mover.name}</span>
                    {mover.opposingSteamPct !== null && (
                      <span
                        role="img"
                        aria-label={unconfirmedText(mover.opposingSteamPct)}
                        title={`${unconfirmedText(mover.opposingSteamPct)}. ${UNCONFIRMED_HELP}`}
                        className="shrink-0 text-amber-400"
                      >
                        <TriangleAlert className="w-3.5 h-3.5" />
                      </span>
                    )}
                  </span>
                  <span
                    className="relative block h-3.5"
                    style={{
                      marginLeft: lowest > 0 ? BAR_LABEL_PX : 0,
                      marginRight: highest > 0 ? BAR_LABEL_PX : 0,
                    }}
                  >
                    {/* Línea del cero, continua entre filas */}
                    <span className="absolute -inset-y-[9px] w-px bg-zinc-700" style={{ left: `${zero}%` }} />
                    <span
                      className={`absolute inset-y-0 ${isUp ? 'bg-emerald-500 rounded-r' : 'bg-rose-500 rounded-l'}`}
                      style={{ [side]: `${start}%`, width }}
                    />
                    <span
                      className={`absolute top-1/2 -translate-y-1/2 px-1.5 text-xs text-zinc-300 whitespace-nowrap ${privacyClass(isAnonymized)}`}
                      style={{ [side]: `calc(${start}% + ${width})` }}
                    >
                      {formatMaskedPercentage(mover.pct, isAnonymized)}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        );
      })}
    </div>
  );
};

/** Por qué no hay variación de skins: no tienen una API que la dé, sale del histórico propio. */
function skinsWithoutData(historySince: string | null, days: number): string {
  if (!historySince) return 'disponible a partir de mañana';
  const available = new Date(`${historySince}T00:00:00Z`);
  available.setUTCDate(available.getUTCDate() + days);
  return available > new Date()
    ? `disponible a partir del ${formatShortDay(available.toISOString().slice(0, 10))}`
    : `sin precios guardados de hace ${days} días`;
}

function readSavedView(): MoversView {
  try {
    return localStorage.getItem(VIEW_STORAGE_KEY) === 'bars' ? 'bars' : 'list';
  } catch {
    return 'list';
  }
}

interface PriceMoversCardProps {
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  /** Día con el que se comparan las skins en la vista de 24 h. */
  previousDay: string | null;
  /** Primer día con precios de skins guardados. */
  historySince: string | null;
  onSelectAsset: (tab: AssetKind, name: string) => void;
  isAnonymized: boolean;
  valuationMode: ValuationMode;
}

/** Activos de la cartera cuyo precio más ha subido y bajado, en lista o en barras. */
export const PriceMoversCard: React.FC<PriceMoversCardProps> = ({
  cryptos,
  skins,
  previousDay,
  historySince,
  onSelectAsset,
  isAnonymized,
  valuationMode,
}) => {
  const [period, setPeriod] = useState<ChangePeriod>('1d');
  const [view, setView] = useState<MoversView>(readSavedView);
  const { days } = PERIODS.find((p) => p.id === period)!;

  const groups = useMemo(() => {
    const cryptoMovers = getCryptoMovers(cryptos, period, valuationMode);
    const skinMovers = getSkinMovers(skins, period, valuationMode);
    const skinsReference = days > 1 || !previousDay ? `en ${days} días` : formatSince(previousDay);
    const all: MoversGroup[] = [
      {
        kind: 'crypto',
        title: 'Cripto',
        movers: cryptoMovers,
        note: !cryptoMovers.hasData
          ? 'sin datos de CoinGecko por ahora'
          : days === 1
          ? 'en las últimas 24 h'
          : `en ${days} días`,
      },
      {
        kind: 'skins',
        title: 'CS Skins',
        movers: skinMovers,
        note: skinMovers.hasData
          ? `${skinsReference}, cambios de ${formatPrice(MIN_SKIN_CHANGE_EUR)} o más`
          : skinsWithoutData(historySince, days),
      },
    ];
    return all.filter((g) => (g.kind === 'crypto' ? cryptos : skins).length > 0);
  }, [cryptos, skins, period, days, previousDay, historySince, valuationMode]);

  const nextView: MoversView = view === 'list' ? 'bars' : 'list';
  const NextIcon = nextView === 'bars' ? ChartBar : List;
  const nextLabel = nextView === 'bars' ? 'Ver en barras' : 'Ver en lista';

  const toggleView = () => {
    setView(nextView);
    try {
      localStorage.setItem(VIEW_STORAGE_KEY, nextView);
    } catch {
      // Almacenamiento bloqueado: la vista no se recordará
    }
  };

  const viewProps: ViewProps = {
    groups,
    onSelect: (mover) => onSelectAsset(mover.kind, mover.name),
    isAnonymized,
  };

  if (groups.length === 0) return null;

  return (
    <section className="p-5 rounded-2xl bg-surface border border-zinc-800 shadow-lg text-xs sm:text-sm tabular-nums">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
            <ArrowUpDown className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm sm:text-base font-bold text-zinc-100">Movimientos de precio</h3>
            <p className="text-2xs text-zinc-400">
              Los activos de tu cartera que más han subido y bajado
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950/80 border border-zinc-800 text-2xs font-medium">
            {PERIODS.map((p) => (
              <button
                key={p.id}
                type="button"
                aria-pressed={period === p.id}
                onClick={() => setPeriod(p.id)}
                className={`px-2 py-1 rounded-md transition-colors cursor-pointer ${
                  period === p.id
                    ? 'bg-emerald-600 text-white font-semibold'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={toggleView}
            title={nextLabel}
            aria-label={nextLabel}
            className="p-1.5 rounded-lg bg-zinc-950/80 border border-zinc-800 text-zinc-400 hover:text-zinc-200 hover:border-zinc-700 transition-colors cursor-pointer"
          >
            <NextIcon className="w-4 h-4" />
          </button>
        </div>
      </div>

      {view === 'list' ? <MoversList {...viewProps} /> : <MoversBars {...viewProps} />}
    </section>
  );
};
