import React, { useState, useMemo } from 'react';
import {
  Search,
  TrendingUp,
  TrendingDown,
  Coins,
  Scale,
  Layers,
  ChevronDown,
  ChevronRight,
} from 'lucide-react';
import type { CryptoInvestment, ValuationMode } from '../../types/investments';
import { InvestmentActionMenu } from '../../components/InvestmentActionMenu';
import {
  SortableHeader,
  toggleSortState,
  compareSortableValues,
  type SortState,
} from '../../components/SortableHeader';
import {
  formatAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  getCryptoValuationPriceEur,
} from '../../utils/formatters';

interface CryptoListProps {
  cryptos: CryptoInvestment[];
  isAnonymized: boolean;
  valuationMode?: ValuationMode;
  onEdit?: (crypto: CryptoInvestment) => void;
  onSell?: (crypto: CryptoInvestment) => void;
  onDelete?: (crypto: CryptoInvestment) => void;
}

type CryptoSortKey =
  | 'symbol'
  | 'amount'
  | 'buyPrice'
  | 'currentPrice'
  | 'totalValue'
  | 'pnl';

interface CryptoRowModel {
  rowKey: string;
  symbol: string;
  coinId: string;
  amount: number;
  buyPriceUsd: number;
  buyPriceEur: number;
  effPriceUsd: number;
  effPriceEur: number;
  totalInvestedEur: number;
  effTotalValueEur: number;
  effPnLEur: number;
  effPnLPct: number;
  items: CryptoInvestment[];
}

export const CryptoList: React.FC<CryptoListProps> = ({
  cryptos,
  isAnonymized,
  valuationMode = 'gross',
  onEdit,
  onSell,
  onDelete,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [isDcaGrouped, setIsDcaGrouped] = useState(false);
  const [sortState, setSortState] = useState<SortState<CryptoSortKey> | null>(null);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});

  const filteredCryptos = useMemo(() => {
    if (!searchTerm.trim()) return cryptos;
    const term = searchTerm.toLowerCase();
    return cryptos.filter(
      (c) =>
        c.symbol.toLowerCase().includes(term) ||
        c.coin_id.toLowerCase().includes(term)
    );
  }, [cryptos, searchTerm]);

  const rows: CryptoRowModel[] = useMemo(() => {
    const buildSingleRow = (item: CryptoInvestment): CryptoRowModel => {
      const effPriceEur = getCryptoValuationPriceEur(item.current_price_eur, valuationMode);
      const effPriceUsd =
        valuationMode === 'net' ? item.current_price_usd * 0.998 : item.current_price_usd;
      const effTotalValueEur = effPriceEur * item.amount;
      const effPnLEur = effTotalValueEur - item.total_invested_eur;
      const effPnLPct =
        item.total_invested_eur > 0 ? (effPnLEur / item.total_invested_eur) * 100 : 0;

      return {
        rowKey: `single-${item.id}`,
        symbol: item.symbol,
        coinId: item.coin_id,
        amount: item.amount,
        buyPriceUsd: item.buy_price,
        buyPriceEur: item.buy_price_eur,
        effPriceUsd,
        effPriceEur,
        totalInvestedEur: item.total_invested_eur,
        effTotalValueEur,
        effPnLEur,
        effPnLPct,
        items: [item],
      };
    };

    let baseRows: CryptoRowModel[];

    if (!isDcaGrouped) {
      baseRows = filteredCryptos.map(buildSingleRow);
    } else {
      const groupedMap = new Map<string, CryptoInvestment[]>();
      for (const item of filteredCryptos) {
        const key = item.symbol.trim().toUpperCase();
        const existing = groupedMap.get(key);
        if (existing) {
          existing.push(item);
        } else {
          groupedMap.set(key, [item]);
        }
      }

      baseRows = Array.from(groupedMap.entries()).map(([symKey, items]) => {
        if (items.length === 1) {
          return buildSingleRow(items[0]);
        }

        const totalAmount = items.reduce((acc, i) => acc + i.amount, 0);
        const weightedBuyUsd =
          totalAmount > 0
            ? items.reduce((acc, i) => acc + i.amount * i.buy_price, 0) / totalAmount
            : 0;
        const weightedBuyEur =
          totalAmount > 0
            ? items.reduce((acc, i) => acc + i.amount * i.buy_price_eur, 0) / totalAmount
            : 0;
        const totalInvestedEur = items.reduce((acc, i) => acc + i.total_invested_eur, 0);

        const refItem =
          items.find((i) => i.current_price_eur > 0) || items[0];
        const effPriceEur = getCryptoValuationPriceEur(
          refItem.current_price_eur,
          valuationMode
        );
        const effPriceUsd =
          valuationMode === 'net'
            ? refItem.current_price_usd * 0.998
            : refItem.current_price_usd;
        const effTotalValueEur = effPriceEur * totalAmount;
        const effPnLEur = effTotalValueEur - totalInvestedEur;
        const effPnLPct =
          totalInvestedEur > 0 ? (effPnLEur / totalInvestedEur) * 100 : 0;

        return {
          rowKey: `dca-${symKey}`,
          symbol: symKey,
          coinId: refItem.coin_id,
          amount: totalAmount,
          buyPriceUsd: weightedBuyUsd,
          buyPriceEur: weightedBuyEur,
          effPriceUsd,
          effPriceEur,
          totalInvestedEur,
          effTotalValueEur,
          effPnLEur,
          effPnLPct,
          items,
        };
      });
    }

    if (!sortState) return baseRows;

    const getSortValue = (row: CryptoRowModel, key: CryptoSortKey): string | number => {
      switch (key) {
        case 'symbol':
          return row.symbol;
        case 'amount':
          return row.amount;
        case 'buyPrice':
          return row.buyPriceEur;
        case 'currentPrice':
          return row.effPriceEur;
        case 'totalValue':
          return row.effTotalValueEur;
        case 'pnl':
          return row.effPnLEur;
      }
    };

    return [...baseRows].sort((a, b) =>
      compareSortableValues(
        getSortValue(a, sortState.key),
        getSortValue(b, sortState.key),
        sortState.direction
      )
    );
  }, [filteredCryptos, isDcaGrouped, valuationMode, sortState]);

  const totalInvested = useMemo(
    () => cryptos.reduce((acc, c) => acc + c.total_invested_eur, 0),
    [cryptos]
  );
  const totalValue = useMemo(
    () =>
      cryptos.reduce(
        (acc, c) =>
          acc + getCryptoValuationPriceEur(c.current_price_eur, valuationMode) * c.amount,
        0
      ),
    [cryptos, valuationMode]
  );
  const totalPnL = totalValue - totalInvested;
  const totalPnLPct = totalInvested > 0 ? (totalPnL / totalInvested) * 100 : 0;

  const maskClass = isAnonymized ? 'blur-xs select-none tracking-wider' : '';

  const handleSort = (key: CryptoSortKey) => {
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
          <div className="p-2 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20">
            <Coins className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-zinc-100">Cartera Cripto</h2>
              {valuationMode === 'net' && (
                <span
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60"
                  title="Modo Neto: descuenta -0.2% estimado de comisión/spread en la valoración"
                >
                  <Scale className="w-3 h-3 text-emerald-400" />
                  <span>Valoración Neta (-0.2%)</span>
                </span>
              )}
              {isDcaGrouped && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-amber-950/60 text-amber-300 border border-amber-800/50">
                  <Layers className="w-3 h-3" />
                  <span>Vista DCA</span>
                </span>
              )}
            </div>
            <p className="text-xs text-zinc-400">
              {cryptos.length} {cryptos.length === 1 ? 'posición' : 'posiciones'}
              {isDcaGrouped ? ` (${rows.length} activos)` : ''} • Valor:{' '}
              <span className={`font-semibold text-zinc-200 ${maskClass}`}>
                {formatMaskedCurrency(totalValue, isAnonymized)}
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
            title="Alterna entre lotes individuales o agrupación por activo con precio medio ponderado (DCA)"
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
                  ? 'bg-amber-600/90 text-white font-semibold shadow-sm'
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
              placeholder="Buscar por símbolo o ID..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full pl-9 pr-4 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs sm:text-sm text-zinc-200 placeholder-zinc-500 focus:outline-none focus:border-amber-500/50 transition-colors"
            />
          </div>
        </div>
      </div>

      {/* Tabla de Criptomonedas */}
      <div className="overflow-x-auto rounded-xl border border-zinc-800 bg-zinc-900/60 shadow-lg">
        <table className="w-full text-left text-xs sm:text-sm text-zinc-300">
          <thead className="bg-zinc-950/80 text-[11px] font-semibold uppercase tracking-wider text-zinc-400 border-b border-zinc-800">
            <tr>
              <SortableHeader
                label="Activo"
                sortKey="symbol"
                currentSort={sortState}
                onSort={handleSort}
              />
              <SortableHeader
                label="Cantidad"
                sortKey="amount"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
              />
              <SortableHeader
                label={isDcaGrouped ? 'P. Compra DCA' : 'P. Compra'}
                sortKey="buyPrice"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
              />
              <SortableHeader
                label={valuationMode === 'net' ? 'P. Actual Neto' : 'P. Actual'}
                sortKey="currentPrice"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
              />
              <th className="py-3 px-4 text-right whitespace-nowrap">Inversión (€)</th>
              <SortableHeader
                label={valuationMode === 'net' ? 'Valor Neto (€)' : 'Valor Actual (€)'}
                sortKey="totalValue"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
                className="font-bold"
              />
              <SortableHeader
                label="PnL (€ / %)"
                sortKey="pnl"
                currentSort={sortState}
                onSort={handleSort}
                align="right"
              />
              <th className="py-3 px-3 text-center w-12 whitespace-nowrap"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/60 font-mono">
            {rows.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-12 text-center text-zinc-500 font-sans text-xs">
                  {searchTerm
                    ? `No se encontraron criptomonedas para "${searchTerm}".`
                    : 'No hay criptomonedas registradas en la cartera.'}
                </td>
              </tr>
            ) : (
              rows.map((row) => {
                const isMulti = row.items.length > 1;
                const isExpanded = !!expandedGroups[row.rowKey];
                const isPositive = row.effPnLEur >= 0;

                return (
                  <React.Fragment key={row.rowKey}>
                    <tr
                      className={`hover:bg-zinc-800/40 transition-colors font-sans ${
                        isMulti && isExpanded ? 'bg-zinc-800/25' : ''
                      }`}
                    >
                      {/* Nombre, Ticker y Badge de Lotes */}
                      <td className="py-3.5 px-4 font-sans">
                        <div className="flex items-center gap-2.5">
                          <div className="w-8 h-8 rounded-full bg-zinc-800 border border-zinc-700/60 flex items-center justify-center font-bold text-xs text-amber-400 shrink-0">
                            {row.symbol.slice(0, 3)}
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-bold text-zinc-100">{row.symbol}</span>
                              {isMulti && (
                                <button
                                  type="button"
                                  onClick={() => toggleGroupExpand(row.rowKey)}
                                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 transition-colors cursor-pointer"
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
                            <div className="text-[11px] text-zinc-500">
                              {isMulti ? `Precio medio ponderado DCA` : row.coinId}
                            </div>
                          </div>
                        </div>
                      </td>

                      {/* Cantidad */}
                      <td className="py-3.5 px-4 text-right font-mono text-zinc-200">
                        {formatAmount(row.amount, 6)}
                      </td>

                      {/* Precio de Compra (Individual o DCA Ponderado) */}
                      <td className="py-3.5 px-4 text-right font-mono text-zinc-300">
                        <div className={maskClass}>
                          {formatMaskedCurrency(row.buyPriceUsd, isAnonymized, 'USD')}
                        </div>
                        <div className={`text-[10px] text-zinc-500 ${maskClass}`}>
                          {formatMaskedCurrency(row.buyPriceEur, isAnonymized, 'EUR')}
                        </div>
                      </td>

                      {/* Precio Actual (Neto / Bruto) */}
                      <td className="py-3.5 px-4 text-right font-mono text-zinc-200">
                        <div className={maskClass}>
                          {formatMaskedCurrency(row.effPriceUsd, isAnonymized, 'USD')}
                        </div>
                        <div className={`text-[10px] text-zinc-400 ${maskClass}`}>
                          {formatMaskedCurrency(row.effPriceEur, isAnonymized, 'EUR')}
                        </div>
                      </td>

                      {/* Inversión Total (€) */}
                      <td className={`py-3.5 px-4 text-right font-mono text-zinc-300 ${maskClass}`}>
                        {formatMaskedCurrency(row.totalInvestedEur, isAnonymized, 'EUR')}
                      </td>

                      {/* Valor Actual / Neto (€) */}
                      <td className={`py-3.5 px-4 text-right font-mono font-semibold text-zinc-100 ${maskClass}`}>
                        {formatMaskedCurrency(row.effTotalValueEur, isAnonymized, 'EUR')}
                      </td>

                      {/* Rentabilidad (€ y %) */}
                      <td className="py-3.5 px-4 text-right font-sans">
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
                          <span>{formatMaskedPercentage(row.effPnLPct, isAnonymized)}</span>
                        </div>
                        <div
                          className={`text-[11px] font-mono ${maskClass} ${
                            isPositive ? 'text-emerald-500/80' : 'text-rose-500/80'
                          }`}
                        >
                          {isPositive && !isAnonymized ? '+' : ''}
                          {formatMaskedCurrency(row.effPnLEur, isAnonymized, 'EUR')}
                        </div>
                      </td>

                      {/* Acción (Menú CRUD si es lote único; Desplegable si son varios lotes) */}
                      <td className="py-3.5 px-3 text-center font-sans">
                        {isMulti ? (
                          <button
                            type="button"
                            onClick={() => toggleGroupExpand(row.rowKey)}
                            className="p-1.5 rounded-lg text-zinc-400 hover:text-amber-300 hover:bg-zinc-800 transition-colors cursor-pointer"
                            title={isExpanded ? 'Contraer lotes' : 'Expandir lotes'}
                            aria-label={`Desplegar lotes de ${row.symbol}`}
                          >
                            {isExpanded ? (
                              <ChevronDown className="w-4 h-4" />
                            ) : (
                              <ChevronRight className="w-4 h-4" />
                            )}
                          </button>
                        ) : (
                          <InvestmentActionMenu
                            itemName={row.items[0].symbol}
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
                        const lotEffPriceEur = getCryptoValuationPriceEur(
                          lot.current_price_eur,
                          valuationMode
                        );
                        const lotEffPriceUsd =
                          valuationMode === 'net'
                            ? lot.current_price_usd * 0.998
                            : lot.current_price_usd;
                        const lotValueEur = lotEffPriceEur * lot.amount;
                        const lotPnLEur = lotValueEur - lot.total_invested_eur;
                        const lotPnLPct =
                          lot.total_invested_eur > 0
                            ? (lotPnLEur / lot.total_invested_eur) * 100
                            : 0;
                        const lotPositive = lotPnLEur >= 0;

                        return (
                          <tr
                            key={`lot-${lot.id}`}
                            className="bg-zinc-950/65 hover:bg-zinc-900/80 transition-colors font-sans text-xs border-l-2 border-l-amber-500/40"
                          >
                            <td className="py-2.5 pl-9 pr-4">
                              <div className="flex items-center gap-2">
                                <span className="px-1.5 py-0.5 rounded bg-zinc-800/90 text-zinc-400 font-mono text-[10px]">
                                  Lote #{idx + 1}
                                </span>
                                <span className="text-zinc-400 text-[11px]">{lot.coin_id}</span>
                              </div>
                            </td>

                            <td className="py-2.5 px-4 text-right font-mono text-zinc-300">
                              {formatAmount(lot.amount, 6)}
                            </td>

                            <td className="py-2.5 px-4 text-right font-mono text-zinc-400">
                              <div className={maskClass}>
                                {formatMaskedCurrency(lot.buy_price, isAnonymized, 'USD')}
                              </div>
                              <div className={`text-[10px] text-zinc-500 ${maskClass}`}>
                                {formatMaskedCurrency(lot.buy_price_eur, isAnonymized, 'EUR')}
                              </div>
                            </td>

                            <td className="py-2.5 px-4 text-right font-mono text-zinc-400">
                              <div className={maskClass}>
                                {formatMaskedCurrency(lotEffPriceUsd, isAnonymized, 'USD')}
                              </div>
                              <div className={`text-[10px] text-zinc-500 ${maskClass}`}>
                                {formatMaskedCurrency(lotEffPriceEur, isAnonymized, 'EUR')}
                              </div>
                            </td>

                            <td className={`py-2.5 px-4 text-right font-mono text-zinc-400 ${maskClass}`}>
                              {formatMaskedCurrency(lot.total_invested_eur, isAnonymized, 'EUR')}
                            </td>

                            <td className={`py-2.5 px-4 text-right font-mono text-zinc-200 ${maskClass}`}>
                              {formatMaskedCurrency(lotValueEur, isAnonymized, 'EUR')}
                            </td>

                            <td className="py-2.5 px-4 text-right font-sans">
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

                            <td className="py-2.5 px-3 text-center font-sans">
                              <InvestmentActionMenu
                                itemName={`${lot.symbol} (Lote #${idx + 1})`}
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
    </div>
  );
};
