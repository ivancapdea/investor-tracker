import { lazy, useMemo, useState } from 'react';
import {
  ArrowLeft,
  Bell,
  Box,
  CalendarDays,
  Crosshair,
  Loader2,
  Plus,
  type LucideIcon,
} from 'lucide-react';
import { ChartSlot } from '../../components/ChartSlot';
import { DivergingBar } from '../../components/DivergingBar';
import { InvestmentActionMenu } from '../../components/InvestmentActionMenu';
import { StalePriceMark } from '../../components/StalePriceMark';
import type {
  CryptoInvestment,
  PriceAlert,
  PriceHistorySource,
  SkinInvestment,
} from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import {
  formatDay,
  formatMaskedAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatMaskedPrice,
  pnlColor,
  privacyClass,
} from '../../utils/formatters';
import type { AssetRef } from '../../utils/navigation';
import { AlertList } from '../alerts/AlertList';
import type { AssetDetail } from './assetDetail';
import { usePriceHistory } from './usePriceHistory';

const PriceHistoryChart = lazy(async () => ({
  default: (await import('./PriceHistoryChart')).PriceHistoryChart,
}));

type AssetItem = CryptoInvestment | SkinInvestment;

interface AssetPageProps<Item extends AssetItem> {
  detail: AssetDetail<Item>;
  /** Pestaña a la que se vuelve. */
  backLabel: string;
  /** Con qué se compara la variación del último día: 'en 24 h', 'desde ayer'... */
  changeReference: string;
  alerts: PriceAlert[];
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  onBack: () => void;
  onAddPurchase: (item: Item) => void;
  onEdit: (item: Item) => void;
  onSell: (item: Item) => void;
  onCreateAlert: (item: Item) => void;
  onDelete: (item: Item) => void;
  onAlertsChanged: () => Promise<void>;
}

const CARD = 'rounded-2xl bg-surface border border-zinc-800 shadow-lg';
const HEADER_BUTTON =
  'inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs sm:text-sm font-medium whitespace-nowrap transition-colors cursor-pointer';

const SOURCE_NAMES: Record<PriceHistorySource, string> = {
  binance: 'Binance',
  kucoin: 'KuCoin',
  coingecko: 'CoinGecko',
  csfloat: 'CSFloat',
  app: 'esta aplicación',
};

function describeSources(sources: PriceHistorySource[], isNet: boolean): string {
  const names = sources.map((source) => SOURCE_NAMES[source]).join(' y ');
  let text = `Precio de cierre de cada día en ${names}`;
  if (sources[0] === 'csfloat') text = `Precio medio de las ventas de cada día en ${names}`;
  if (sources[0] === 'app') text = `Precios guardados por ${names}`;
  return isNet ? `${text}, sin la comisión de venta` : text;
}

interface StatProps {
  label: string;
  value: string;
  valueColor?: string;
  detail: string;
  isAnonymized: boolean;
}

function Stat({ label, value, valueColor = 'text-zinc-100', detail, isAnonymized }: StatProps) {
  return (
    <div className={`p-4 last:col-span-2 lg:last:col-span-1 ${CARD}`}>
      <div className="text-2xs font-medium uppercase tracking-wider text-zinc-400">{label}</div>
      <div
        className={`mt-1.5 text-lg sm:text-xl font-extrabold tracking-tight ${valueColor} ${privacyClass(isAnonymized)}`}
      >
        {value}
      </div>
      <div className="mt-1 text-2xs text-zinc-400">{detail}</div>
    </div>
  );
}

// En móvil, dos líneas por compra; en pantallas anchas, una con columnas
const LOT_ROW =
  'grid grid-cols-[minmax(0,1fr)_auto_2rem] lg:grid-cols-[7rem_7rem_7rem_7rem_7rem_minmax(0,1fr)_2rem] items-center gap-x-3';

/** Ficha de un activo: su precio desde antes de la primera compra, cada compra y sus alertas. */
export function AssetPage<Item extends AssetItem>({
  detail,
  backLabel,
  changeReference,
  alerts,
  isAnonymized,
  valuationMode,
  onBack,
  onAddPurchase,
  onEdit,
  onSell,
  onCreateAlert,
  onDelete,
  onAlertsChanged,
}: AssetPageProps<Item>) {
  const { asset, name, lots } = detail;
  const { amount, total_invested_eur: investedEur, average_cost_eur: averageCost } = asset;
  const {
    price_eur: priceEur,
    value_eur: valueEur,
    pnl_eur: pnlEur,
    pnl_percentage: totalPnlPct,
    break_even_percentage: breakEvenPct,
  } = asset[valuationMode];
  const change = (lots.find((lot) => lot.gross.price_eur > 0) ?? lots[0]).price_changes['1d'];
  const ref: AssetRef = { type: asset.asset_type, key: asset.asset_key };
  const isCrypto = ref.type === 'crypto';
  const isNet = valuationMode === 'net';
  const mask = privacyClass(isAnonymized);
  const hasPrice = priceEur > 0;
  const newest = lots[0];
  const isStale = lots.some((lot) => lot.price_stale);

  const buyDates = lots.flatMap((lot) => (lot.buy_date ? [lot.buy_date] : []));
  const { history, errorMessage, retry } = usePriceHistory(ref, buyDates.at(-1) ?? null);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  const livePrice = isCrypto && hasPrice && !isStale ? priceEur : null;
  // Precio bruto o neto, igual que los importes
  const points = useMemo(() => {
    const prices = new Map(history?.points.map(([day, gross, net]) => [day, isNet ? net : gross]));
    // El último punto es el precio actual. En skins no: es una oferta, y el histórico son ventas
    if (prices.size > 0 && livePrice !== null) {
      prices.set(new Date().toISOString().slice(0, 10), livePrice);
    }
    return [...prices];
  }, [history, livePrice, isNet]);

  const purchases = useMemo(
    () =>
      lots.flatMap(({ id, buy_date: day, amount, buy_price_eur: priceEur }) =>
        day ? [{ id, day, amount, priceEur }] : []
      ),
    [lots]
  );

  const pcts = hasPrice ? lots.map((lot) => lot[valuationMode].pnl_percentage) : [];
  const highest = Math.max(0, ...pcts);
  const lowest = Math.max(0, ...pcts.map((pct) => -pct));

  let Icon: LucideIcon | null = null;
  if (!isCrypto) Icon = detail.isContainer ? Box : Crosshair;
  const isLosing = breakEvenPct !== null && breakEvenPct > 0;

  const purchaseDate = (item: Item) =>
    item.buy_date ? (
      <span className="font-medium text-zinc-100 whitespace-nowrap">{formatDay(item.buy_date)}</span>
    ) : (
      <button
        type="button"
        onClick={() => onEdit(item)}
        title="Añade la fecha de compra para verla en el gráfico"
        className="inline-flex items-center gap-1.5 font-medium text-amber-300 hover:text-amber-200 whitespace-nowrap cursor-pointer"
      >
        <CalendarDays className="w-3.5 h-3.5" />
        Indicar fecha
      </button>
    );

  return (
    <div className="space-y-5 tabular-nums">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-zinc-400 hover:text-zinc-100 transition-colors cursor-pointer"
      >
        <ArrowLeft className="w-4 h-4" />
        {backLabel}
      </button>

      {/* Activo, precio y acciones */}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-4">
        <div className="flex items-center gap-3 min-w-0">
          <div
            className={`w-11 h-11 rounded-full bg-zinc-800 border border-zinc-700/60 flex items-center justify-center font-bold text-xs shrink-0 ${
              isCrypto ? 'text-amber-400' : 'text-purple-400'
            }`}
          >
            {Icon ? <Icon className="w-5 h-5" /> : name.slice(0, 3)}
          </div>
          <div className="min-w-0">
            <h2 className="text-lg sm:text-xl font-extrabold text-zinc-100 break-words">{name}</h2>
            <p className="text-xs text-zinc-400">
              {detail.subtitle} ·{' '}
              <span className={mask}>{formatMaskedAmount(amount, isAnonymized, 6)}</span>{' '}
              {!isAnonymized && amount === 1 ? 'unidad' : 'unidades'}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <div className="sm:text-right">
            <div className="flex items-center sm:justify-end gap-2 text-lg sm:text-xl font-extrabold text-zinc-100">
              <span className={mask}>
                {hasPrice ? formatMaskedPrice(priceEur, isAnonymized) : 'Sin cotización'}
              </span>
              <StalePriceMark items={lots} />
            </div>
            <div className="text-xs text-zinc-400">
              {change && (
                <>
                  <span className={`font-semibold ${pnlColor(change.pct)} ${mask}`}>
                    {formatMaskedPercentage(change.pct, isAnonymized)}
                  </span>{' '}
                  {changeReference}
                </>
              )}
              {isNet && hasPrice && `${change ? ' · ' : ''}precio neto`}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onCreateAlert(newest)}
              className={`${HEADER_BUTTON} border border-zinc-800 bg-surface text-zinc-300 hover:bg-surface-hover hover:text-zinc-100`}
            >
              <Bell className="w-4 h-4 text-amber-400" />
              Alerta
            </button>
            <button
              type="button"
              onClick={() => onAddPurchase(newest)}
              className={`${HEADER_BUTTON} bg-emerald-600 hover:bg-emerald-500 text-white font-semibold`}
            >
              <Plus className="w-4 h-4" />
              Añadir compra
            </button>
          </div>
        </div>
      </div>

      {/* Precio */}
      <section className={`p-4 sm:p-5 ${CARD}`}>
        {points.length > 1 ? (
          <ChartSlot className="h-80">
            <PriceHistoryChart
              points={points}
              averageCost={averageCost}
              purchases={purchases}
              undatedCount={lots.length - purchases.length}
              highlightedId={highlightedId}
              sourceNote={describeSources(history!.sources, isNet)}
              isAnonymized={isAnonymized}
            />
          </ChartSlot>
        ) : (
          <div
            role="status"
            className="h-80 flex flex-col items-center justify-center gap-3 text-center text-sm text-zinc-400"
          >
            {errorMessage || history ? (
              <>
                <span>
                  {errorMessage ?? 'No se ha encontrado el histórico de precios de este activo.'}
                </span>
                <button type="button" onClick={retry} className="btn-secondary">
                  Reintentar
                </button>
              </>
            ) : (
              <>
                <Loader2 className="w-5 h-5 animate-spin text-emerald-400" />
                Descargando el histórico de precios
              </>
            )}
          </div>
        )}
      </section>

      {/* Tu posición */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <Stat
          label={isNet ? 'Valor neto' : 'Valor'}
          value={hasPrice ? formatMaskedCurrency(valueEur, isAnonymized) : '—'}
          detail={hasPrice ? 'al precio actual' : 'sin cotización ahora mismo'}
          isAnonymized={isAnonymized}
        />
        <Stat
          label="Invertido"
          value={formatMaskedCurrency(investedEur, isAnonymized)}
          detail={lots.length === 1 ? 'en 1 compra' : `en ${lots.length} compras`}
          isAnonymized={isAnonymized}
        />
        <Stat
          label="PnL"
          value={hasPrice ? formatMaskedPnl(pnlEur, isAnonymized) : '—'}
          valueColor={hasPrice ? pnlColor(pnlEur) : undefined}
          detail={
            hasPrice && investedEur > 0
              ? `${formatMaskedPercentage(totalPnlPct, isAnonymized)} sobre lo invertido`
              : 'sin vender'
          }
          isAnonymized={isAnonymized}
        />
        <Stat
          label="Coste medio"
          value={formatMaskedPrice(averageCost, isAnonymized)}
          detail="por unidad, con comisiones"
          isAnonymized={isAnonymized}
        />
        <Stat
          label={isLosing ? 'Para recuperar' : 'Margen'}
          value={breakEvenPct === null ? '—' : formatMaskedPercentage(breakEvenPct, isAnonymized)}
          detail={
            isLosing ? 'tiene que subir el precio' : 'puede bajar el precio hasta tu coste'
          }
          isAnonymized={isAnonymized}
        />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_22rem] items-start gap-5">
        {/* Compras */}
        <section className={`p-4 sm:p-5 ${CARD}`}>
          <h3 className="mb-3 text-sm sm:text-base font-bold text-zinc-100">
            {lots.length === 1 ? 'Tu compra' : `Tus ${lots.length} compras`}
          </h3>
          <div
            aria-hidden="true"
            className={`hidden lg:grid pb-2 border-b border-zinc-800 text-2xs font-semibold uppercase text-zinc-400 ${LOT_ROW.replace('grid ', '')}`}
          >
            <span>Fecha</span>
            <span className="text-right">Cantidad</span>
            <span className="text-right">P. compra</span>
            <span className="text-right">{isNet ? 'Valor neto' : 'Valor hoy'}</span>
            <span className="text-right">PnL</span>
            <span className="pl-3">Rentabilidad</span>
          </div>
          <ul className="divide-y divide-zinc-800/60">
            {lots.map((item, index) => {
              const { value_eur: lotValue, pnl_eur: lotPnl, pnl_percentage: pnlPct } = item[valuationMode];
              const hadCost = item.total_invested_eur > 0;
              const units = (
                <span className={mask}>{formatMaskedAmount(item.amount, isAnonymized, 6)} u.</span>
              );
              const price = (
                <span className={mask}>{formatMaskedPrice(item.buy_price_eur, isAnonymized)}</span>
              );
              const value = (
                <span className={`font-semibold text-zinc-100 ${mask}`}>
                  {hasPrice ? formatMaskedCurrency(lotValue, isAnonymized) : '—'}
                </span>
              );
              const pnl = hasPrice && (
                <span className={`${pnlColor(lotPnl)} ${mask}`}>
                  {formatMaskedPnl(lotPnl, isAnonymized)}
                </span>
              );
              return (
                <li
                  key={item.id}
                  onMouseEnter={() => setHighlightedId(item.id)}
                  onMouseLeave={() => setHighlightedId(null)}
                  onFocus={() => setHighlightedId(item.id)}
                  onBlur={() => setHighlightedId(null)}
                  className={`${LOT_ROW} gap-y-2 -mx-2 px-2 py-2.5 lg:py-0 lg:h-11 rounded-lg text-xs sm:text-sm text-zinc-300 hover:bg-surface-hover transition-colors`}
                >
                  <div className="min-w-0">
                    {purchaseDate(item)}
                    <div className="text-xs text-zinc-400 lg:hidden">
                      {units} a {price}
                    </div>
                  </div>
                  <span className="hidden lg:block text-right">{units}</span>
                  <span className="hidden lg:block text-right">{price}</span>
                  <div className="text-right">
                    {value}
                    <div className="text-xs lg:hidden">{pnl}</div>
                  </div>
                  <span className="hidden lg:block text-right">{pnl}</span>
                  <div className="order-last lg:order-none col-span-3 lg:col-span-1 lg:pl-3">
                    {hasPrice && hadCost && (
                      <DivergingBar
                        pct={pnlPct}
                        lowest={lowest}
                        highest={highest}
                        zeroLineClass="-inset-y-1 lg:-inset-y-[15.5px]"
                        isAnonymized={isAnonymized}
                      />
                    )}
                    {!hadCost && <span className="text-xs text-zinc-500">Sin coste</span>}
                  </div>
                  <div className="text-right">
                    <InvestmentActionMenu
                      itemName={lots.length > 1 ? `${name} (compra ${index + 1})` : name}
                      onSell={() => onSell(item)}
                      onEdit={() => onEdit(item)}
                      onCreateAlert={() => onCreateAlert(item)}
                      onDelete={() => onDelete(item)}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </section>

        {/* Alertas */}
        <section className={`p-4 sm:p-5 ${CARD}`}>
          <div className="flex items-center justify-between gap-3 mb-3">
            <h3 className="text-sm sm:text-base font-bold text-zinc-100">Alertas de precio</h3>
            <button
              type="button"
              onClick={() => onCreateAlert(newest)}
              className="text-xs font-medium text-amber-300 hover:text-amber-200 cursor-pointer"
            >
              Crear alerta
            </button>
          </div>
          {alerts.length === 0 && (
            <p className="text-xs text-zinc-400">
              Sin alertas. Crea una y te avisará cuando el precio llegue a donde quieras.
            </p>
          )}
          <AlertList
            alerts={alerts}
            showNames={false}
            isAnonymized={isAnonymized}
            onChanged={onAlertsChanged}
          />
        </section>
      </div>
    </div>
  );
}
