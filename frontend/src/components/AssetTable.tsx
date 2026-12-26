import { Fragment, useState, type ReactNode } from 'react';
import { ChevronDown, ChevronRight, Clock, Layers, Scale, Search, ShieldAlert, type LucideIcon } from 'lucide-react';
import type { ValuationMode } from '../types/investments';
import { compareSortableValues, toggleSortState, type SortState } from '../utils/sorting';
import {
  formatAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatMoment,
  oldestPriceDate,
  pnlColor,
  privacyClass,
  valueOrCost,
} from '../utils/formatters';
import { InvestmentActionMenu } from './InvestmentActionMenu';
import { PnlCell } from './PnlCell';
import { SortableHeader } from './SortableHeader';

/** Lo que la tabla necesita saber de cada posición guardada. */
interface AssetItem {
  id: number;
  buy_date: string | null;
  price_stale: boolean;
  prices_updated_at: string | null;
}

/** Junto al nombre, si el precio que se muestra es antiguo. */
function StalePriceMark({ items }: { items: AssetItem[] }) {
  const stale = items.filter((item) => item.price_stale);
  if (stale.length === 0) return null;
  const since = oldestPriceDate(stale);
  const label = since ? `Precio sin actualizar desde ${formatMoment(since)}` : 'Precio sin actualizar';
  return (
    <span role="img" aria-label={label} title={label} className="shrink-0 text-amber-400">
      <Clock className="w-3.5 h-3.5" />
    </span>
  );
}

/** Una fila: una posición o, en la vista DCA, varios lotes del mismo activo. */
export interface AssetRow<Item> {
  name: string;
  subtitle: ReactNode;
  avatar: ReactNode;
  items: Item[];
  amount: number;
  buyPriceEur: number;
  investedEur: number;
  valueEur: number;
}

export interface AssetColumn<Row> {
  id: string;
  label: string;
  sortValue: (row: Row) => string | number | null;
  render: (row: Row) => ReactNode;
}

interface AssetTableProps<Item extends AssetItem, Row extends AssetRow<Item>> {
  accent: 'amber' | 'purple';
  icon: LucideIcon;
  title: string;
  items: Item[];
  /** Construye la fila de una posición o la media ponderada de varios lotes. */
  buildRow: (items: Item[]) => Row;
  /** Las posiciones con la misma clave se agrupan en la vista DCA. */
  groupKey: (item: Item) => string;
  matches: (item: Item, term: string) => boolean;
  searchPlaceholder: string;
  /** Búsqueda con la que se abre la tabla. */
  initialSearch?: string;
  /** Precio de compra y cotizaciones, lo único que cambia entre tipos de activo. */
  priceColumns: AssetColumn<Row>[];
  extraSummary?: ReactNode;
  /** Botones propios del tipo de activo, junto a la vista DCA. */
  actions?: ReactNode;
  /** Bloque propio del tipo de activo, entre el resumen y las posiciones. */
  banner?: ReactNode;
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  onEdit: (item: Item) => void;
  onSell: (item: Item) => void;
  onCreateAlert: (item: Item) => void;
  onDelete: (item: Item) => void;
}

const ACCENTS = {
  amber: {
    icon: 'bg-amber-500/10 text-amber-400 border-amber-500/20',
    avatar: 'text-amber-400',
    badge: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    toggle: 'bg-amber-600/90 text-white font-semibold',
    lot: 'border-l-amber-500/40',
    focus: 'focus:border-amber-500/50',
  },
  purple: {
    icon: 'bg-purple-500/10 text-purple-400 border-purple-500/20',
    avatar: 'text-purple-400',
    badge: 'bg-purple-500/15 text-purple-300 border-purple-500/30',
    toggle: 'bg-purple-600/90 text-white font-semibold',
    lot: 'border-l-purple-500/40',
    focus: 'focus:border-purple-500/50',
  },
};

const CELL = 'px-2 xl:px-3 first:pl-4';
// Fija a la derecha: su fondo opaco debe coincidir siempre con el de la fila
const ACTION_CELL = 'w-12 px-1.5 text-center sticky right-0 z-10 transition-colors';

const pnlOf = (row: AssetRow<unknown>) => row.valueEur - row.investedEur;
const pnlPctOf = (row: AssetRow<unknown>) =>
  row.investedEur > 0 ? (pnlOf(row) / row.investedEur) * 100 : 0;

/** Un valor 0 significa que ningún mercado da precio: no se muestra como una pérdida del 100 %. */
const NO_PRICE = (
  <span className="text-zinc-500" title="Sin cotización">
    —
  </span>
);

/** Tabla común de posiciones: resumen, búsqueda, vista DCA, ordenación y menú de acciones. */
export function AssetTable<Item extends AssetItem, Row extends AssetRow<Item>>({
  accent,
  icon: Icon,
  title,
  items,
  buildRow,
  groupKey,
  matches,
  searchPlaceholder,
  initialSearch = '',
  priceColumns,
  extraSummary,
  actions,
  banner,
  isAnonymized,
  valuationMode,
  onEdit,
  onSell,
  onCreateAlert,
  onDelete,
}: AssetTableProps<Item, Row>) {
  const [searchTerm, setSearchTerm] = useState(initialSearch);
  const [isGrouped, setIsGrouped] = useState(false);
  const [sortState, setSortState] = useState<SortState<string> | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const colors = ACCENTS[accent];
  const mask = privacyClass(isAnonymized);
  const isNet = valuationMode === 'net';

  const columns: AssetColumn<Row>[] = [
    {
      id: 'amount',
      label: 'Cantidad',
      sortValue: (row) => row.amount,
      render: (row) => formatAmount(row.amount, 6),
    },
    ...priceColumns,
    {
      id: 'invested',
      label: 'Inversión',
      sortValue: (row) => row.investedEur,
      render: (row) => (
        <span className={mask}>{formatMaskedCurrency(row.investedEur, isAnonymized)}</span>
      ),
    },
    {
      id: 'value',
      label: isNet ? 'Valor neto' : 'Valor',
      sortValue: (row) => row.valueEur,
      render: (row) =>
        row.valueEur > 0 ? (
          <span className={`font-semibold text-zinc-100 ${mask}`}>
            {formatMaskedCurrency(row.valueEur, isAnonymized)}
          </span>
        ) : (
          NO_PRICE
        ),
    },
    {
      id: 'pnl',
      label: 'PnL',
      sortValue: (row) => (row.valueEur > 0 ? pnlOf(row) : null),
      render: (row) =>
        row.valueEur > 0 ? (
          <PnlCell eur={pnlOf(row)} pct={pnlPctOf(row)} isAnonymized={isAnonymized} />
        ) : (
          NO_PRICE
        ),
    },
  ];

  const term = searchTerm.trim().toLowerCase();
  const visible = term ? items.filter((item) => matches(item, term)) : items;

  const groups = new Map<string, Item[]>();
  for (const item of visible) {
    const key = isGrouped ? groupKey(item) : String(item.id);
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  const rows = [...groups].map(([key, lots]) => ({ key, row: buildRow(lots) }));

  if (sortState) {
    const sortValue =
      sortState.key === 'name'
        ? (row: Row) => row.name
        : columns.find((column) => column.id === sortState.key)?.sortValue;
    if (sortValue) {
      rows.sort((a, b) =>
        compareSortableValues(sortValue(a.row), sortValue(b.row), sortState.direction)
      );
    }
  }

  const all = items.map((item) => buildRow([item]));
  const totalInvested = all.reduce((sum, row) => sum + row.investedEur, 0);
  const totalValue = all.reduce((sum, row) => sum + valueOrCost(row.valueEur, row.investedEur), 0);
  const withoutPrice = all.filter((row) => row.valueEur <= 0).length;
  const totalPnl = totalValue - totalInvested;
  const totalPnlPct = totalInvested > 0 ? (totalPnl / totalInvested) * 100 : 0;

  const handleSort = (key: string) => setSortState((prev) => toggleSortState(prev, key));
  const toggleExpanded = (key: string) =>
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }));

  const actionMenu = (item: Item, label: string) => (
    <InvestmentActionMenu
      itemName={label}
      onSell={() => onSell(item)}
      onEdit={() => onEdit(item)}
      onCreateAlert={() => onCreateAlert(item)}
      onDelete={() => onDelete(item)}
    />
  );

  return (
    <div className="space-y-5">
      {/* Resumen, vista DCA y buscador */}
      <div className="flex flex-col xl:flex-row items-stretch xl:items-center justify-between gap-4 p-4 rounded-2xl bg-surface border border-zinc-800 shadow-lg">
        <div className="flex items-center gap-3">
          <div className={`p-2 rounded-lg border ${colors.icon}`}>
            <Icon className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-zinc-100">{title}</h2>
              {isNet && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60">
                  <Scale className="w-3 h-3" />
                  Valoración neta
                </span>
              )}
              {isGrouped && (
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold border ${colors.badge}`}
                >
                  <Layers className="w-3 h-3" />
                  Vista DCA
                </span>
              )}
            </div>
            <p className="text-xs text-zinc-400 tabular-nums">
              {items.length} {items.length === 1 ? 'posición' : 'posiciones'}
              {isGrouped && ` (${rows.length} activos)`} • Inversión:{' '}
              <span className={`font-semibold text-zinc-200 ${mask}`}>
                {formatMaskedCurrency(totalInvested, isAnonymized)}
              </span>{' '}
              • {isNet ? 'Valor neto' : 'Valor'}:{' '}
              <span className={`font-semibold text-zinc-200 ${mask}`}>
                {formatMaskedCurrency(totalValue, isAnonymized)}
              </span>{' '}
              {extraSummary}• PnL:{' '}
              <span className={`font-semibold ${pnlColor(totalPnl)} ${mask}`}>
                {formatMaskedPercentage(totalPnlPct, isAnonymized)} (
                {formatMaskedPnl(totalPnl, isAnonymized)})
              </span>
            </p>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
          {actions}
          <div
            className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950 border border-zinc-800 text-xs font-medium self-start sm:self-auto"
            title="Alterna entre posiciones sueltas o agrupadas por activo con su precio medio ponderado (DCA)"
          >
            <button
              type="button"
              aria-pressed={!isGrouped}
              onClick={() => setIsGrouped(false)}
              className={`px-2.5 py-1.5 rounded-md transition-colors cursor-pointer ${
                isGrouped
                  ? 'text-zinc-400 hover:text-zinc-200'
                  : 'bg-zinc-800 text-zinc-100 font-semibold'
              }`}
            >
              Individual
            </button>
            <button
              type="button"
              aria-pressed={isGrouped}
              onClick={() => setIsGrouped(true)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md whitespace-nowrap transition-colors cursor-pointer ${
                isGrouped ? colors.toggle : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              Agrupar DCA
            </button>
          </div>

          <div className="relative sm:min-w-[280px]">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
            <input
              type="search"
              aria-label={searchPlaceholder}
              placeholder={searchPlaceholder}
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className={`w-full pl-9 pr-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs sm:text-sm text-zinc-200 placeholder-zinc-500 focus:outline-none transition-colors ${colors.focus}`}
            />
          </div>
        </div>
      </div>

      {banner}

      {withoutPrice > 0 && (
        <div className="flex items-center gap-2 p-3 rounded-lg bg-amber-950/20 border border-amber-800/40 text-amber-300 text-xs">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>
            {withoutPrice === 1
              ? '1 posición no tiene cotización ahora mismo: se valora a su coste hasta que la haya.'
              : `${withoutPrice} posiciones no tienen cotización ahora mismo: se valoran a su coste hasta que la haya.`}
          </span>
        </div>
      )}

      {/* Posiciones */}
      <div className="overflow-x-auto rounded-2xl border border-zinc-800 bg-surface shadow-lg">
        <table className="w-full text-left text-xs sm:text-sm text-zinc-300 tabular-nums">
          <thead className="bg-surface-inset text-2xs font-semibold uppercase text-zinc-400 border-b border-zinc-800">
            <tr>
              <SortableHeader
                label="Activo"
                sortKey="name"
                currentSort={sortState}
                onSort={handleSort}
                className={CELL}
              />
              {columns.map((column) => (
                <SortableHeader
                  key={column.id}
                  label={column.label}
                  sortKey={column.id}
                  currentSort={sortState}
                  onSort={handleSort}
                  align="right"
                  className={CELL}
                />
              ))}
              <th className={`${ACTION_CELL} bg-surface-inset`}>
                <span className="sr-only">Acciones</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/60">
            {rows.length === 0 && (
              <tr>
                <td colSpan={columns.length + 2} className="py-12 text-center text-zinc-500 text-xs">
                  {term
                    ? `No hay resultados para "${searchTerm.trim()}".`
                    : 'Todavía no hay posiciones registradas.'}
                </td>
              </tr>
            )}

            {rows.map(({ key, row }) => {
              const isMulti = row.items.length > 1;
              const isExpanded = isMulti && !!expanded[key];
              const Chevron = isExpanded ? ChevronDown : ChevronRight;

              return (
                <Fragment key={key}>
                  <tr className="group hover:bg-surface-hover transition-colors">
                    <td className={`py-3 ${CELL}`}>
                      <div className="flex items-center gap-2.5">
                        <div
                          className={`w-8 h-8 rounded-full bg-zinc-800 border border-zinc-700/60 flex items-center justify-center font-bold text-2xs shrink-0 ${colors.avatar}`}
                        >
                          {row.avatar}
                        </div>
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span
                              className="font-bold text-zinc-100 truncate max-w-[180px] xl:max-w-[220px]"
                              title={row.name}
                            >
                              {row.name}
                            </span>
                            <StalePriceMark items={row.items} />
                            {isMulti && (
                              <button
                                type="button"
                                aria-expanded={isExpanded}
                                onClick={() => toggleExpanded(key)}
                                className={`inline-flex items-center gap-1 px-1.5 rounded-md text-2xs font-semibold border whitespace-nowrap cursor-pointer ${colors.badge}`}
                              >
                                {row.items.length} lotes
                                <Chevron className="w-3 h-3" />
                              </button>
                            )}
                          </div>
                          <div className="text-2xs text-zinc-500 whitespace-nowrap">{row.subtitle}</div>
                        </div>
                      </div>
                    </td>
                    {columns.map((column) => (
                      <td key={column.id} className={`py-3 text-right whitespace-nowrap ${CELL}`}>
                        {column.render(row)}
                      </td>
                    ))}
                    <td className={`${ACTION_CELL} bg-surface group-hover:bg-surface-hover`}>
                      {isMulti ? (
                        <button
                          type="button"
                          aria-label={`${isExpanded ? 'Contraer' : 'Desplegar'} lotes de ${row.name}`}
                          onClick={() => toggleExpanded(key)}
                          className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors cursor-pointer"
                        >
                          <Chevron className="w-4 h-4" />
                        </button>
                      ) : (
                        actionMenu(row.items[0], row.name)
                      )}
                    </td>
                  </tr>

                  {/* Lotes de un activo agrupado */}
                  {isExpanded &&
                    row.items.map((item, index) => {
                      const lot = buildRow([item]);
                      return (
                        <tr
                          key={item.id}
                          className={`group bg-surface-inset hover:bg-surface-hover transition-colors text-xs border-l-2 ${colors.lot}`}
                        >
                          <td className={`py-2.5 whitespace-nowrap ${CELL}`}>
                            <span className="ml-10 text-zinc-300 font-medium">Lote {index + 1}</span>
                            <span className="ml-2 text-2xs text-zinc-500">
                              {item.buy_date
                                ? item.buy_date.split('-').reverse().join('/')
                                : 'sin fecha'}
                            </span>
                          </td>
                          {columns.map((column) => (
                            <td
                              key={column.id}
                              className={`py-2.5 text-right whitespace-nowrap ${CELL}`}
                            >
                              {column.render(lot)}
                            </td>
                          ))}
                          <td
                            className={`${ACTION_CELL} bg-surface-inset group-hover:bg-surface-hover`}
                          >
                            {actionMenu(item, `${row.name} (lote ${index + 1})`)}
                          </td>
                        </tr>
                      );
                    })}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
