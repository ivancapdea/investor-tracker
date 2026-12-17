import React, { useState, useMemo } from 'react';
import {
  Search,
  TrendingUp,
  TrendingDown,
  Crosshair,
  ShieldAlert,
  Scale,
  Layers,
  ChevronDown,
  ChevronRight,
} from 'lucide-react';
import type { SkinInvestment, ValuationMode } from '../../types/investments';
import { MarketplacesPopover } from '../../components/MarketplacesPopover';
import { InvestmentActionMenu } from '../../components/InvestmentActionMenu';
import {
  SortableHeader,
  toggleSortState,
  compareSortableValues,
  type SortState,
} from '../../components/SortableHeader';
import {
  formatCurrency,
  formatMaskedCurrency,
  formatMaskedPercentage,
  getEffectiveSkinPrice,
  getSkinValuationPrice,
  getSkinSteamValuationPrice,
  getFullSkinName,
} from '../../utils/formatters';

interface SkinsListProps {
  skins: SkinInvestment[];
  isAnonymized: boolean;
  valuationMode?: ValuationMode;
  onEdit?: (skin: SkinInvestment) => void;
  onSell?: (skin: SkinInvestment) => void;
  onDelete?: (skin: SkinInvestment) => void;
}

type SkinSortKey =
  | 'name'
  | 'amount'
  | 'buyPrice'
  | 'csfloat'
  | 'steam'
  | 'totalValue'
  | 'pnl';

interface SkinRowModel {
  rowKey: string;
  marketHashName: string;
  wear: string | null;
  floatValue: number | null;
  avgFloatValue: number | null;
  amount: number;
  buyPriceEur: number;
  precioCsfloat: number | null | undefined;
  precioSteam: number | null;
  externalPrices: Record<string, number> | undefined;
  totalInvestedEur: number;
  effectivePrice: number;
  totalValueEur: number;
  pnlEur: number;
  pnlPct: number;
  items: SkinInvestment[];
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
  const [isDcaGrouped, setIsDcaGrouped] = useState(false);
  const [sortState, setSortState] = useState<SortState<SkinSortKey> | null>(null);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});

  const filteredSkins = useMemo(() => {
    if (!searchTerm.trim()) return skins;
    const term = searchTerm.toLowerCase();
    return skins.filter(
      (s) =>
        s.market_hash_name.toLowerCase().includes(term) ||
        (s.wear && s.wear.toLowerCase().includes(term))
    );
  }, [skins, searchTerm]);

  const rows: SkinRowModel[] = useMemo(() => {
    const buildSingleRow = (item: SkinInvestment): SkinRowModel => {
      const effectivePrice = getSkinValuationPrice(item, valuationMode);
      const totalValueEur = effectivePrice * item.amount;
      const totalInvestedEur = item.total_invested_eur || item.buy_price_eur * item.amount;
      const pnlEur = totalValueEur - totalInvestedEur;
      const pnlPct = totalInvestedEur > 0 ? (pnlEur / totalInvestedEur) * 100 : 0;
      const pSteam =
        item.precio_steam ?? (item.price_steam_eur > 0 ? item.price_steam_eur : null);

      return {
        rowKey: `single-${item.id}`,
        marketHashName: item.market_hash_name,
        wear: item.wear,
        floatValue: item.float_value,
        avgFloatValue: item.float_value,
        amount: item.amount,
        buyPriceEur: item.buy_price_eur,
        precioCsfloat: item.precio_csfloat,
        precioSteam: pSteam,
        externalPrices: item.external_prices,
        totalInvestedEur,
        effectivePrice,
        totalValueEur,
        pnlEur,
        pnlPct,
        items: [item],
      };
    };

    let baseRows: SkinRowModel[];

    if (!isDcaGrouped) {
      baseRows = filteredSkins.map(buildSingleRow);
    } else {
      const groupedMap = new Map<string, SkinInvestment[]>();
      for (const item of filteredSkins) {
        const key = getFullSkinName(item);
        const existing = groupedMap.get(key);
        if (existing) {
          existing.push(item);
        } else {
          groupedMap.set(key, [item]);
        }
      }

      baseRows = Array.from(groupedMap.entries()).map(([fullName, items]) => {
        if (items.length === 1) {
          return buildSingleRow(items[0]);
        }

        const totalAmount = items.reduce((acc, i) => acc + i.amount, 0);
        const totalInvestedEur = items.reduce(
          (acc, i) => acc + (i.total_invested_eur || i.buy_price_eur * i.amount),
          0
        );
        const weightedBuyEur =
          totalAmount > 0
            ? items.reduce((acc, i) => acc + i.amount * i.buy_price_eur, 0) / totalAmount
            : 0;

        const refItem =
          items.find((i) => getEffectiveSkinPrice(i) > 0) || items[0];
        const effectivePrice = getSkinValuationPrice(refItem, valuationMode);
        const totalValueEur = effectivePrice * totalAmount;
        const pnlEur = totalValueEur - totalInvestedEur;
        const pnlPct = totalInvestedEur > 0 ? (pnlEur / totalInvestedEur) * 100 : 0;

        const csfloatRef =
          items.find((i) => i.precio_csfloat !== null && i.precio_csfloat !== undefined && i.precio_csfloat > 0)
            ?.precio_csfloat ?? refItem.precio_csfloat;
        const steamCandidate = items.find(
          (i) =>
            (i.precio_steam !== null && i.precio_steam !== undefined && i.precio_steam > 0) ||
            i.price_steam_eur > 0
        );
        const pSteam = steamCandidate
          ? steamCandidate.precio_steam ??
            (steamCandidate.price_steam_eur > 0 ? steamCandidate.price_steam_eur : null)
          : refItem.precio_steam ?? (refItem.price_steam_eur > 0 ? refItem.price_steam_eur : null);

        const floatItems = items.filter((i) => i.float_value !== null && i.float_value !== undefined);
        const avgFloatValue =
          floatItems.length > 0
            ? floatItems.reduce((acc, i) => acc + (i.float_value || 0), 0) / floatItems.length
            : null;

        return {
          rowKey: `dca-${fullName}`,
          marketHashName: refItem.market_hash_name,
          wear: refItem.wear,
          floatValue: null,
          avgFloatValue,
          amount: totalAmount,
          buyPriceEur: weightedBuyEur,
          precioCsfloat: csfloatRef,
          precioSteam: pSteam,
          externalPrices: refItem.external_prices,
          totalInvestedEur,
          effectivePrice,
          totalValueEur,
          pnlEur,
          pnlPct,
          items,
        };
      });
    }

    if (!sortState) return baseRows;

    const getSortValue = (row: SkinRowModel, key: SkinSortKey): string | number | null => {
      switch (key) {
        case 'name':
          return row.marketHashName;
        case 'amount':
          return row.amount;
        case 'buyPrice':
          return row.buyPriceEur;
        case 'csfloat':
          return row.precioCsfloat && row.precioCsfloat > 0 ? row.precioCsfloat : null;
        case 'steam':
          return row.precioSteam && row.precioSteam > 0 ? row.precioSteam : null;
        case 'totalValue':
          return row.totalValueEur;
        case 'pnl':
          return row.pnlEur;
      }
    };

    return [...baseRows].sort((a, b) =>
      compareSortableValues(
        getSortValue(a, sortState.key),
        getSortValue(b, sortState.key),
        sortState.direction
      )
    );
  }, [filteredSkins, isDcaGrouped, valuationMode, sortState]);

  // Cálculos de totales ponderados utilizando el modo de valoración activo
  const totalInvested = useMemo(
    () => skins.reduce((acc, s) => acc + (s.total_invested_eur || s.buy_price_eur * s.amount), 0),
    [skins]
  );

  const totalValue = useMemo(
    () => skins.reduce((acc, s) => acc + getSkinValuationPrice(s, valuationMode) * s.amount, 0),
    [skins, valuationMode]
  );

  const totalSteamValue = useMemo(
    () => skins.reduce((acc, s) => acc + getSkinSteamValuationPrice(s, valuationMode) * s.amount, 0),
    [skins, valuationMode]
  );

  const totalPnL = totalValue - totalInvested;
  const totalPnLPct = totalInvested > 0 ? (totalPnL / totalInvested) * 100 : 0;

  const maskClass = isAnonymized ? 'blur-xs select-none tracking-wider' : '';

  const handleSort = (key: SkinSortKey) => {
    setSortState((prev) => toggleSortState(prev, key));
  };

  const toggleGroupExpand = (rowKey: string) => {
    setExpandedGroups((prev) => ({
      ...prev,
      [rowKey]: !prev[rowKey],
    }));
  };

  return (
    <div className="space-y-5">
      {/* Barra de cabecera con métricas, modo DCA y buscador */}
      <div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-4 p-4 rounded-xl bg-zinc-900/80 border border-zinc-800">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-purple-500/10 text-purple-400 border border-purple-500/20">
            <Crosshair className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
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
              {isDcaGrouped && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-purple-950/70 text-purple-300 border border-purple-800/50">
                  <Layers className="w-3 h-3" />
                  <span>Vista DCA</span>
                </span>
              )}
            </div>
            <p className="text-xs text-zinc-400">
              {skins.length} {skins.length === 1 ? 'ítem' : 'ítems'}
              {isDcaGrouped ? ` (${rows.length} grupos)` : ''} • Inversión:{' '}
              <span className={`font-semibold text-zinc-200 ${maskClass}`}>
                {formatMaskedCurrency(totalInvested, isAnonymized)}
              </span>{' '}
              • {valuationMode === 'net' ? 'Valor Neto Real (CSFloat)' : 'Valor Real (CSFloat)'}:{' '}
              <span className={`font-semibold text-zinc-200 ${maskClass}`}>
                {formatMaskedCurrency(totalValue, isAnonymized)}
              </span>{' '}
              <span className="text-[11px] text-zinc-400">
                • Ref. Steam:{' '}
                <span className={`font-medium text-sky-300/90 ${maskClass}`}>
                  {formatMaskedCurrency(totalSteamValue, isAnonymized)}
                </span>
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

        {/* Controles: Interruptor Individual | Agrupar DCA + Buscador */}
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
          <div
            className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950/90 border border-zinc-800 text-xs font-medium self-start sm:self-auto"
            title="Alterna entre registros individuales o agrupación por ítem y desgaste con precio medio ponderado (DCA)"
          >
            <button
              type="button"
              onClick={() => setIsDcaGrouped(false)}
              className={`px-2.5 py-1.5 rounded-md transition-colors cursor-pointer ${
                !isDcaGrouped
                  ? 'bg-zinc-800 text-zinc-100 font-semibold shadow-sm'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              Individual
            </button>
            <button
              type="button"
              onClick={() => setIsDcaGrouped(true)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md transition-colors cursor-pointer ${
                isDcaGrouped
                  ? 'bg-purple-600/90 text-white font-semibold shadow-sm'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>Agrupar DCA</span>
            </button>
          </div>

          <div className="relative min-w-[230px]">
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
      </div>

      {/* Tabla de CS Skins con CSFloat y Steam Market */}
      <div className="overflow-x-auto rounded-xl border border-zinc-800 bg-zinc-900/60 shadow-lg">
        <table className="w-full text-left text-xs sm:text-sm text-zinc-300">
          <thead className="bg-zinc-950/80 text-[11px] font-semibold uppercase tracking-normal text-zinc-400 border-b border-zinc-800">
            <tr>
              <SortableHeader
                label="Ítem"
                sortKey="name"
                currentSort={sortState}
                onSort={handleSort}
                paddingClass="px-2"
                trackingClass="tracking-normal"
                className="max-w-[195px]"
              />
              <th className="py-3 px-2 whitespace-nowrap">FLOAT</th>
              <SortableHeader
                label="Cantidad"
                sortKey="amount"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
                paddingClass="px-2"
                trackingClass="tracking-normal"
              />
              <SortableHeader
                label={isDcaGrouped ? 'P. Compra DCA' : 'P. Compra'}
                sortKey="buyPrice"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
                paddingClass="px-2"
                trackingClass="tracking-normal"
              />
              <SortableHeader
                label="P. CSFloat"
                sortKey="csfloat"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
                paddingClass="px-2"
                trackingClass="tracking-normal"
                className="text-purple-300 bg-purple-950/20"
              />
              <SortableHeader
                label="P. Steam"
                sortKey="steam"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
                paddingClass="px-2"
                trackingClass="tracking-normal"
                className="text-sky-300 bg-sky-950/20"
              />
              <th className="py-3 px-2 text-right whitespace-nowrap">Inversión</th>
              <SortableHeader
                label={valuationMode === 'net' ? 'Valor Neto' : 'Valor Actual'}
                sortKey="totalValue"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
                paddingClass="px-2"
                trackingClass="tracking-normal"
                className="font-bold"
              />
              <SortableHeader
                label="PnL %"
                sortKey="pnl"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
                paddingClass="px-2"
                trackingClass="tracking-normal"
              />
              <th className="py-3 w-9 px-1.5 text-center whitespace-nowrap sticky right-0 z-10 bg-zinc-950"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/60 font-mono">
            {rows.length === 0 ? (
              <tr>
                <td colSpan={10} className="py-12 text-center text-zinc-500 font-sans text-xs">
                  {searchTerm
                    ? `No se encontraron skins para "${searchTerm}".`
                    : 'No hay CS Skins registradas en la cartera.'}
                </td>
              </tr>
            ) : (
              rows.map((row) => {
                const isMulti = row.items.length > 1;
                const isExpanded = !!expandedGroups[row.rowKey];
                const isPositive = row.pnlEur >= 0;

                return (
                  <React.Fragment key={row.rowKey}>
                    <tr
                      className={`group hover:bg-zinc-800/40 transition-colors font-sans ${
                        isMulti && isExpanded ? 'bg-zinc-800/25' : ''
                      }`}
                    >
                      {/* Item Nombre + Badge Lotes */}
                      <td className="py-3.5 px-2 font-sans font-medium text-zinc-100 max-w-[195px]">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className="truncate block min-w-0" title={row.marketHashName}>
                            {row.marketHashName}
                          </span>
                          {isMulti && (
                            <button
                              type="button"
                              onClick={() => toggleGroupExpand(row.rowKey)}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-purple-500/15 text-purple-300 border border-purple-500/30 hover:bg-purple-500/25 transition-colors cursor-pointer shrink-0"
                              title={
                                isExpanded
                                  ? 'Ocultar desglose de lotes individuales'
                                  : 'Ver desglose de lotes individuales'
                              }
                            >
                              <span>{row.items.length} lotes</span>
                              {isExpanded ? (
                                <ChevronDown className="w-3 h-3" />
                              ) : (
                                <ChevronRight className="w-3 h-3" />
                              )}
                            </button>
                          )}
                        </div>
                      </td>

                      {/* Desgaste / Float */}
                      <td className="py-3.5 px-2 text-xs font-sans">
                        {row.wear || row.floatValue !== null || row.avgFloatValue !== null ? (
                          <div className="space-y-0.5">
                            {row.wear && (
                              <span className="text-zinc-200 font-medium block">
                                {row.wear}
                              </span>
                            )}
                            {!isMulti && row.floatValue !== null && (
                              <span className="text-zinc-400 font-mono text-[11px] block">
                                Float: {row.floatValue.toFixed(4)}
                              </span>
                            )}
                            {isMulti && row.avgFloatValue !== null && (
                              <span className="text-zinc-400 font-mono text-[11px] block">
                                Float medio: {row.avgFloatValue.toFixed(4)}
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-zinc-600">—</span>
                        )}
                      </td>

                      {/* Cantidad */}
                      <td className="py-3.5 px-2 text-right font-mono text-zinc-200">
                        {row.amount}
                      </td>

                      {/* Precio de Compra (€) - Individual o DCA Ponderado */}
                      <td className={`py-3.5 px-2 text-right font-mono text-zinc-300 ${maskClass}`}>
                        {formatMaskedCurrency(row.buyPriceEur, isAnonymized, 'EUR')}
                      </td>

                      {/* P. CSFloat (€) + Badge compacto de otros mercados */}
                      <td className="py-3.5 px-2 text-right font-mono bg-purple-950/10">
                        <div className="inline-flex items-center justify-end gap-1 whitespace-nowrap">
                          <span className={maskClass}>
                            {isAnonymized ? (
                              formatMaskedCurrency(row.precioCsfloat, true, 'EUR')
                            ) : row.precioCsfloat !== undefined &&
                              row.precioCsfloat !== null &&
                              row.precioCsfloat > 0 ? (
                              <span className="text-purple-300 font-medium">
                                {formatCurrency(row.precioCsfloat, 'EUR')}
                              </span>
                            ) : (
                              <span className="text-zinc-500 italic text-xs">N/A</span>
                            )}
                          </span>
                          <MarketplacesPopover
                            externalPrices={row.externalPrices}
                            csfloatPrice={row.precioCsfloat}
                            isAnonymized={isAnonymized}
                          />
                        </div>
                      </td>

                      {/* P. Steam (€) */}
                      <td className={`py-3.5 px-2 text-right font-mono bg-sky-950/10 ${maskClass}`}>
                        {isAnonymized ? (
                          formatMaskedCurrency(row.precioSteam, true, 'EUR')
                        ) : row.precioSteam !== null && row.precioSteam > 0 ? (
                          <span className="text-sky-300">
                            {formatCurrency(row.precioSteam, 'EUR')}
                          </span>
                        ) : (
                          <span className="text-zinc-500 italic text-xs">N/A</span>
                        )}
                      </td>

                      {/* Inversión Total (€) */}
                      <td className={`py-3.5 px-2 text-right font-mono text-zinc-300 ${maskClass}`}>
                        {formatMaskedCurrency(row.totalInvestedEur, isAnonymized, 'EUR')}
                      </td>

                      {/* Valor Real / Neto Total (€) */}
                      <td className={`py-3.5 px-2 text-right font-mono font-semibold text-zinc-100 ${maskClass}`}>
                        {formatMaskedCurrency(row.totalValueEur, isAnonymized, 'EUR')}
                      </td>

                      {/* Rentabilidad */}
                      <td className="py-3.5 px-2 text-right font-sans">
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
                          <span>{formatMaskedPercentage(row.pnlPct, isAnonymized)}</span>
                        </div>
                        <div
                          className={`text-[11px] font-mono ${maskClass} ${
                            isPositive ? 'text-emerald-500/80' : 'text-rose-500/80'
                          }`}
                        >
                          {isPositive && !isAnonymized ? '+' : ''}
                          {formatMaskedCurrency(row.pnlEur, isAnonymized, 'EUR')}
                        </div>
                      </td>

                      {/* Acción fija a la derecha: Menú CRUD si es lote único; Desplegable si son varios lotes */}
                      <td className="py-3.5 w-9 px-1.5 text-center font-sans sticky right-0 z-10 bg-zinc-900 group-hover:bg-zinc-800 transition-colors">
                        {isMulti ? (
                          <button
                            type="button"
                            onClick={() => toggleGroupExpand(row.rowKey)}
                            className="p-1.5 rounded-lg text-zinc-400 hover:text-purple-300 hover:bg-zinc-700/60 transition-colors cursor-pointer"
                            title={isExpanded ? 'Contraer lotes' : 'Expandir lotes'}
                            aria-label={`Desplegar lotes de ${row.marketHashName}`}
                          >
                            {isExpanded ? (
                              <ChevronDown className="w-4 h-4" />
                            ) : (
                              <ChevronRight className="w-4 h-4" />
                            )}
                          </button>
                        ) : (
                          <InvestmentActionMenu
                            itemName={row.items[0].market_hash_name}
                            onSell={() => onSell?.(row.items[0])}
                            onEdit={() => onEdit?.(row.items[0])}
                            onDelete={() => onDelete?.(row.items[0])}
                          />
                        )}
                      </td>
                    </tr>

                    {/* Sub-filas individuales cuando el grupo DCA está expandido */}
                    {isMulti &&
                      isExpanded &&
                      row.items.map((lot, idx) => {
                        const lotEffPrice = getSkinValuationPrice(lot, valuationMode);
                        const lotValueEur = lotEffPrice * lot.amount;
                        const lotInvestedEur =
                          lot.total_invested_eur || lot.buy_price_eur * lot.amount;
                        const lotPnLEur = lotValueEur - lotInvestedEur;
                        const lotPnLPct =
                          lotInvestedEur > 0 ? (lotPnLEur / lotInvestedEur) * 100 : 0;
                        const lotPositive = lotPnLEur >= 0;
                        const lotSteam =
                          lot.precio_steam ??
                          (lot.price_steam_eur > 0 ? lot.price_steam_eur : null);

                        return (
                          <tr
                            key={`lot-${lot.id}`}
                            className="group bg-zinc-950/65 hover:bg-zinc-900/80 transition-colors font-sans text-xs border-l-2 border-l-purple-500/40"
                          >
                            <td className="py-2.5 px-2 max-w-[195px]">
                              <div className="flex items-center gap-1.5 pl-2 min-w-0">
                                <span className="px-1.5 py-0.5 rounded bg-zinc-800/90 text-zinc-400 font-mono text-[10px] shrink-0">
                                  Lote #{idx + 1}
                                </span>
                                <span
                                  className="text-zinc-400 truncate min-w-0"
                                  title={lot.market_hash_name}
                                >
                                  {lot.market_hash_name}
                                </span>
                              </div>
                            </td>

                            <td className="py-2.5 px-2 text-xs font-sans text-zinc-400">
                              {lot.float_value !== null ? (
                                <span className="font-mono text-[11px]">
                                  Float: {lot.float_value.toFixed(4)}
                                </span>
                              ) : (
                                <span>{lot.wear || '—'}</span>
                              )}
                            </td>

                            <td className="py-2.5 px-2 text-right font-mono text-zinc-300">
                              {lot.amount}
                            </td>

                            <td className={`py-2.5 px-2 text-right font-mono text-zinc-400 ${maskClass}`}>
                              {formatMaskedCurrency(lot.buy_price_eur, isAnonymized, 'EUR')}
                            </td>

                            <td className="py-2.5 px-2 text-right font-mono text-zinc-400 bg-purple-950/5">
                              <div className="inline-flex items-center justify-end gap-1 whitespace-nowrap">
                                <span className={maskClass}>
                                  {isAnonymized
                                    ? formatMaskedCurrency(lot.precio_csfloat, true, 'EUR')
                                    : lot.precio_csfloat && lot.precio_csfloat > 0
                                    ? formatCurrency(lot.precio_csfloat, 'EUR')
                                    : 'N/A'}
                                </span>
                                <MarketplacesPopover
                                  externalPrices={lot.external_prices}
                                  csfloatPrice={lot.precio_csfloat}
                                  isAnonymized={isAnonymized}
                                />
                              </div>
                            </td>

                            <td className={`py-2.5 px-2 text-right font-mono text-zinc-400 bg-sky-950/5 ${maskClass}`}>
                              {isAnonymized
                                ? formatMaskedCurrency(lotSteam, true, 'EUR')
                                : lotSteam && lotSteam > 0
                                ? formatCurrency(lotSteam, 'EUR')
                                : 'N/A'}
                            </td>

                            <td className={`py-2.5 px-2 text-right font-mono text-zinc-400 ${maskClass}`}>
                              {formatMaskedCurrency(lotInvestedEur, isAnonymized, 'EUR')}
                            </td>

                            <td className={`py-2.5 px-2 text-right font-mono text-zinc-200 ${maskClass}`}>
                              {formatMaskedCurrency(lotValueEur, isAnonymized, 'EUR')}
                            </td>

                            <td className="py-2.5 px-2 text-right font-sans">
                              <div
                                className={`inline-flex items-center gap-1 font-semibold text-[11px] ${maskClass} ${
                                  lotPositive ? 'text-emerald-400' : 'text-rose-400'
                                }`}
                              >
                                <span>{formatMaskedPercentage(lotPnLPct, isAnonymized)}</span>
                              </div>
                              <div
                                className={`text-[10px] font-mono ${maskClass} ${
                                  lotPositive ? 'text-emerald-500/80' : 'text-rose-500/80'
                                }`}
                              >
                                {lotPositive && !isAnonymized ? '+' : ''}
                                {formatMaskedCurrency(lotPnLEur, isAnonymized, 'EUR')}
                              </div>
                            </td>

                            <td className="py-2.5 w-9 px-1.5 text-center font-sans sticky right-0 z-10 bg-zinc-950 group-hover:bg-zinc-900 transition-colors">
                              <InvestmentActionMenu
                                itemName={`${lot.market_hash_name} (Lote #${idx + 1})`}
                                onSell={() => onSell?.(lot)}
                                onEdit={() => onEdit?.(lot)}
                                onDelete={() => onDelete?.(lot)}
                              />
                            </td>
                          </tr>
                        );
                      })}
                  </React.Fragment>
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
