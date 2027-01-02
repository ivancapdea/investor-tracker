import { Fragment, useState, type ReactNode } from 'react';
import { ChevronDown, ChevronRight, Layers, MapPin, Scale, Search, ShieldAlert, type LucideIcon } from 'lucide-react';
import type { Asset, Figures, Totals } from '../types/api';
import type { ValuationMode } from '../types/investments';
import { compareSortableValues, toggleSortState, type SortState } from '../utils/sorting';
import {
  formatMaskedAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  pnlColor,
  privacyClass,
} from '../utils/formatters';
import { InvestmentActionMenu } from './InvestmentActionMenu';
import { PnlCell } from './PnlCell';
import { SortableHeader } from './SortableHeader';
import { StalePriceMark } from './StalePriceMark';

/** Lo que la tabla necesita saber de cada posición guardada. */
interface AssetItem {
  id: string;
  asset_key: string;
  amount: number;
  total_invested_eur: number;
  gross: Figures;
  net: Figures;
  buy_date: string | null;
  price_stale: boolean;
  prices_updated_at: string | null;
}

/** Cómo se presenta una fila: una posición o, en la vista DCA, todas las compras de un activo. */
export interface AssetLabel<Item> {
  name: string;
  subtitle: ReactNode;
  avatar: ReactNode;
  items: Item[];
  /** El activo completo; null si la fila es una sola posición. */
  asset: Asset | null;
}

type AssetRow<Label> = Label & {
  amount: number;
  investedEur: number;
  figures: Figures;
  hasPrice: boolean;
};

export interface AssetColumn<Row> {
  id: string;
  label: string;
  sortValue: (row: Row) => string | number | null;
  render: (row: Row) => ReactNode;
}

interface AssetTableProps<Item extends AssetItem, Label extends AssetLabel<Item>> {
  accent: 'amber' | 'purple';
  icon: LucideIcon;
  title: string;
  items: Item[];
  /** Los mismos activos con todas sus compras juntas, para la vista DCA. */
  assets: Asset[];
  totals: Totals;
  describe: (items: Item[], asset: Asset | null) => Label;
  matches: (item: Item, term: string) => boolean;
  searchPlaceholder: string;
  /** Precio de compra y cotizaciones, lo único que cambia entre tipos de activo. */
  priceColumns: AssetColumn<Label>[];
  extraSummary?: ReactNode;
  /** Botones propios del tipo de activo, junto a la vista DCA. */
  actions?: ReactNode;
  /** Bloque propio del tipo de activo, entre el resumen y las posiciones. */
  banner?: ReactNode;
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  /** Abre la ficha del activo. */
  onOpen: (item: Item) => void;
  onEdit: (item: Item) => void;
  onSell: (item: Item) => void;
  onCreateAlert: (item: Item) => void;
  onDelete: (item: Item) => void;
  onMove?: (item: Item) => void;
  /** Los mismos activos repartidos por el sitio donde están, para la vista Por lugar. */
  places?: PlaceGroup<Item>[];
  /** Junto al selector de vistas. */
  viewAction?: ReactNode;
}

interface PlaceGroup<Item> {
  key: string;
  header: ReactNode;
  /** La parte de cada activo que hay allí. */
  items: Item[];
  /** La compra a la que corresponde cada parte; null si son varias. */
  purchaseOf: (item: Item) => Item | null;
}

type View = 'single' | 'dca' | 'place';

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

const VIEWS: { id: View; label: string; title: string; icon?: LucideIcon }[] = [
  { id: 'single', label: 'Individual', title: 'Cada compra por separado' },
  { id: 'dca', label: 'DCA', title: 'Las compras de cada activo juntas, con su precio medio', icon: Layers },
  { id: 'place', label: 'Por lugar', title: 'Lo que hay en cada exchange o monedero', icon: MapPin },
];

const CELL = 'px-2 xl:px-3 first:pl-4';
// Fija a la derecha: su fondo opaco debe coincidir siempre con el de la fila
const ACTION_CELL = 'w-12 px-1.5 text-center sticky right-0 z-10 transition-colors';

/** Ningún mercado da precio: su valor es el coste y no se muestra. */
const NO_PRICE = (
  <span className="text-zinc-500" title="Sin cotización">
    —
  </span>
);

/** Tabla común de posiciones: resumen, búsqueda, vista DCA, ordenación y menú de acciones. */
export function AssetTable<Item extends AssetItem, Label extends AssetLabel<Item>>({
  accent,
  icon: Icon,
  title,
  items,
  assets,
  totals,
  describe,
  matches,
  searchPlaceholder,
  priceColumns,
  extraSummary,
  actions,
  banner,
  isAnonymized,
  valuationMode,
  onOpen,
  onEdit,
  onSell,
  onCreateAlert,
  onDelete,
  onMove,
  places,
  viewAction,
}: AssetTableProps<Item, Label>) {
  type Row = AssetRow<Label>;
  const [searchTerm, setSearchTerm] = useState('');
  const [view, setView] = useState<View>('single');
  const isGrouped = view === 'dca';
  const isByPlace = view === 'place' && places !== undefined;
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
      render: (row) => (
        <span className={mask}>{formatMaskedAmount(row.amount, isAnonymized, 6)}</span>
      ),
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
      sortValue: (row) => (row.hasPrice ? row.figures.value_eur : 0),
      render: (row) =>
        row.hasPrice ? (
          <span className={`font-semibold text-zinc-100 ${mask}`}>
            {formatMaskedCurrency(row.figures.value_eur, isAnonymized)}
          </span>
        ) : (
          NO_PRICE
        ),
    },
    {
      id: 'pnl',
      label: 'PnL',
      sortValue: (row) => (row.hasPrice ? row.figures.pnl_eur : null),
      render: (row) =>
        row.hasPrice ? (
          <PnlCell
            eur={row.figures.pnl_eur}
            pct={row.figures.pnl_percentage}
            isAnonymized={isAnonymized}
          />
        ) : (
          NO_PRICE
        ),
    },
  ];

  const term = searchTerm.trim().toLowerCase();
  const visible = term ? items.filter((item) => matches(item, term)) : items;

  const buildRow = (lots: Item[], asset: Asset | null): Row => {
    const { amount, total_invested_eur: investedEur, ...source } = asset ?? lots[0];
    const figures = source[valuationMode];
    return { ...describe(lots, asset), amount, investedEur, figures, hasPrice: figures.price_eur > 0 };
  };

  const visibleKeys = new Set(visible.map((item) => item.asset_key));
  const rowOf = (item: Item) => ({ key: item.id, row: buildRow([item], null) });
  const rows = isGrouped
    ? assets
        .filter((asset) => visibleKeys.has(asset.asset_key))
        .map((asset) => {
          const lots = items.filter((item) => item.asset_key === asset.asset_key);
          return { key: asset.asset_key, row: buildRow(lots, asset) };
        })
    : visible.map(rowOf);
  // Al buscar, solo los lugares en los que hay algo de lo buscado
  const groups = (places ?? [])
    .map((place) => ({ ...place, rows: place.items.filter((item) => visibleKeys.has(item.asset_key)).map(rowOf) }))
    .filter((place) => place.rows.length > 0 || !term);

  if (sortState) {
    const sortValue =
      sortState.key === 'name'
        ? (row: Row) => row.name
        : columns.find((column) => column.id === sortState.key)?.sortValue;
    if (sortValue) {
      for (const list of [rows, ...groups.map((group) => group.rows)]) {
        list.sort((a, b) =>
          compareSortableValues(sortValue(a.row), sortValue(b.row), sortState.direction)
        );
      }
    }
  }

  const withoutPrice = items.filter((item) => item[valuationMode].price_eur <= 0).length;

  const handleSort = (key: string) => setSortState((prev) => toggleSortState(prev, key));
  const toggleExpanded = (key: string) =>
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }));

  /** purchase: la compra que se vende, edita o elimina; null si la fila junta varias. */
  const actionMenu = (item: Item, label: string, purchase: Item | null = item) => (
    <InvestmentActionMenu
      itemName={label}
      onSell={purchase ? () => onSell(purchase) : undefined}
      onEdit={purchase ? () => onEdit(purchase) : undefined}
      onCreateAlert={() => onCreateAlert(item)}
      onMove={onMove && (() => onMove(item))}
      onDelete={purchase ? () => onDelete(purchase) : undefined}
    />
  );

  const assetCell = (row: Row, badge?: ReactNode) => (
    <div className="flex items-center gap-2.5">
      <div
        className={`w-8 h-8 rounded-full bg-zinc-800 border border-zinc-700/60 flex items-center justify-center font-bold text-2xs shrink-0 ${colors.avatar}`}
      >
        {row.avatar}
      </div>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onOpen(row.items[0])}
            title={`${row.name}: ver su ficha`}
            className="font-bold text-zinc-100 text-left truncate max-w-[180px] xl:max-w-[220px] hover:underline underline-offset-4 decoration-zinc-500 cursor-pointer"
          >
            {row.name}
          </button>
          <StalePriceMark items={row.items} />
          {badge}
        </div>
        <div className="text-2xs text-zinc-500 whitespace-nowrap">{row.subtitle}</div>
      </div>
    </div>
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
            <p className="text-xs text-zinc-400 tabular-nums xl:whitespace-nowrap">
              {items.length} {items.length === 1 ? 'posición' : 'posiciones'}
              {isGrouped && ` (${rows.length} activos)`} • Inversión:{' '}
              <span className={`font-semibold text-zinc-200 ${mask}`}>
                {formatMaskedCurrency(totals.total_invested_eur, isAnonymized)}
              </span>{' '}
              • {isNet ? 'Valor neto' : 'Valor'}:{' '}
              <span className={`font-semibold text-zinc-200 ${mask}`}>
                {formatMaskedCurrency(totals.total_value_eur, isAnonymized)}
              </span>{' '}
              {extraSummary}• PnL:{' '}
              <span className={`font-semibold ${pnlColor(totals.pnl_eur)} ${mask}`}>
                {formatMaskedPercentage(totals.pnl_percentage, isAnonymized)} (
                {formatMaskedPnl(totals.pnl_eur, isAnonymized)})
              </span>
            </p>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 xl:min-w-0">
          {actions}
          <div className="flex items-center gap-1.5">
            <div
              role="group"
              aria-label="Cómo se agrupan"
              className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950 border border-zinc-800 text-xs font-medium"
            >
              {VIEWS.filter(({ id }) => id !== 'place' || places).map(({ id, label, title, icon: ViewIcon }) => (
                <button
                  key={id}
                  type="button"
                  title={title}
                  aria-pressed={view === id}
                  onClick={() => setView(id)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md whitespace-nowrap transition-colors cursor-pointer ${
                    view !== id
                      ? 'text-zinc-400 hover:text-zinc-200'
                      : id === 'single'
                        ? 'bg-zinc-800 text-zinc-100 font-semibold'
                        : colors.toggle
                  }`}
                >
                  {ViewIcon && <ViewIcon className="w-3.5 h-3.5" />}
                  {label}
                </button>
              ))}
            </div>
            {viewAction}
          </div>

          <div className="relative sm:min-w-[280px] xl:min-w-0 xl:w-[280px] xl:shrink">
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
            {(isByPlace ? groups : rows).length === 0 && (
              <tr>
                <td colSpan={columns.length + 2} className="py-12 text-center text-zinc-500 text-xs">
                  {term
                    ? `No hay resultados para "${searchTerm.trim()}".`
                    : 'Todavía no hay posiciones registradas.'}
                </td>
              </tr>
            )}

            {isByPlace &&
              groups.map((group) => (
                <Fragment key={group.key}>
                  <tr className="bg-surface-inset">
                    <th scope="rowgroup" colSpan={columns.length + 2} className="px-4 py-2.5 font-normal">
                      {group.header}
                    </th>
                  </tr>
                  {group.rows.map(({ key, row }) => (
                    <tr key={key} className="group hover:bg-surface-hover transition-colors">
                      <td className={`py-3 ${CELL}`}>{assetCell(row)}</td>
                      {columns.map((column) => (
                        <td key={column.id} className={`py-3 text-right whitespace-nowrap ${CELL}`}>
                          {column.render(row)}
                        </td>
                      ))}
                      <td className={`${ACTION_CELL} bg-surface group-hover:bg-surface-hover`}>
                        {actionMenu(row.items[0], row.name, group.purchaseOf(row.items[0]))}
                      </td>
                    </tr>
                  ))}
                </Fragment>
              ))}

            {!isByPlace && rows.map(({ key, row }) => {
              const isMulti = row.items.length > 1;
              const isExpanded = isMulti && !!expanded[key];
              const Chevron = isExpanded ? ChevronDown : ChevronRight;

              return (
                <Fragment key={key}>
                  <tr className="group hover:bg-surface-hover transition-colors">
                    <td className={`py-3 ${CELL}`}>
                      {assetCell(
                        row,
                        isMulti && (
                          <button
                            type="button"
                            aria-expanded={isExpanded}
                            onClick={() => toggleExpanded(key)}
                            className={`inline-flex items-center gap-1 px-1.5 rounded-md text-2xs font-semibold border whitespace-nowrap cursor-pointer ${colors.badge}`}
                          >
                            {row.items.length} lotes
                            <Chevron className="w-3 h-3" />
                          </button>
                        )
                      )}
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
                      const lot = buildRow([item], null);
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
