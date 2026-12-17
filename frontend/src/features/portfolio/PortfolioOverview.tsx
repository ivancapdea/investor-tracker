import React, { useState, useEffect } from 'react';
import {
  TrendingUp,
  TrendingDown,
  Wallet,
  PiggyBank,
  Coins,
  Crosshair,
  Percent,
  Receipt,
  ChevronDown,
  ChevronUp,
  Trash2,
  Scale,
} from 'lucide-react';
import type {
  CryptoInvestment,
  SkinInvestment,
  PortfolioSummary,
  RealizedTrade,
  ValuationMode,
  PortfolioSnapshot,
} from '../../types/investments';
import { getSnapshots } from '../../services/api';
import { PortfolioCharts } from './PortfolioCharts';
import {
  formatMaskedCurrency,
  formatMaskedPercentage,
  getSkinValuationPrice,
  getSkinSteamValuationPrice,
  getCryptoValuationPriceEur,
} from '../../utils/formatters';

interface PortfolioOverviewProps {
  summary: PortfolioSummary;
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  realizedTrades?: RealizedTrade[];
  onSelectTab: (tab: 'crypto' | 'skins') => void;
  isAnonymized: boolean;
  valuationMode?: ValuationMode;
  onDeleteTrade?: (tradeId: number) => void;
}

export const PortfolioOverview: React.FC<PortfolioOverviewProps> = ({
  summary,
  cryptos,
  skins,
  realizedTrades = [],
  onSelectTab,
  isAnonymized,
  valuationMode = 'gross',
  onDeleteTrade,
}) => {
  const [isTradesExpanded, setIsTradesExpanded] = useState(true);
  const [snapshots, setSnapshots] = useState<PortfolioSnapshot[]>([]);
  const [isSnapshotsLoading, setIsSnapshotsLoading] = useState<boolean>(false);

  useEffect(() => {
    let ignore = false;
    async function loadSnapshots() {
      setIsSnapshotsLoading(true);
      try {
        const res = await getSnapshots(365);
        if (!ignore) {
          setSnapshots(res);
        }
      } catch (err) {
        console.error('Error al cargar snapshots históricos:', err);
      } finally {
        if (!ignore) {
          setIsSnapshotsLoading(false);
        }
      }
    }
    loadSnapshots();
    return () => {
      ignore = true;
    };
  }, [cryptos, skins, summary.total_value_eur]);

  const isPositivePnL = summary.total_pnl_eur >= 0;
  const cryptoPositive = summary.crypto.pnl_eur >= 0;
  const skinsPositive = summary.skins.pnl_eur >= 0;
  const realizedPnL = summary.total_realized_pnl_eur ?? 0;
  const isPositiveRealized = realizedPnL >= 0;
  const skinsSteamTotalValue = skins.reduce(
    (acc, s) => acc + getSkinSteamValuationPrice(s, valuationMode) * s.amount,
    0
  );

  // Encontrar el mejor y peor activo por rentabilidad según el modo de valoración activo
  const allAssets = [
    ...cryptos.map((c) => {
      const valEurUnit = getCryptoValuationPriceEur(c.current_price_eur, valuationMode);
      const valTotal = valEurUnit * c.amount;
      const pnl = valTotal - c.total_invested_eur;
      const pct = c.total_invested_eur > 0 ? (pnl / c.total_invested_eur) * 100 : 0;
      return {
        name: `${c.symbol} (${c.coin_id.toUpperCase()})`,
        type: 'Crypto',
        pnlPct: pct,
        pnlEur: pnl,
        value: valTotal,
      };
    }),
    ...skins.map((s) => {
      const valEurUnit = getSkinValuationPrice(s, valuationMode);
      const effVal = valEurUnit * s.amount;
      const inv = s.total_invested_eur || s.buy_price_eur * s.amount;
      const pnl = effVal - inv;
      const pct = inv > 0 ? (pnl / inv) * 100 : 0;
      return {
        name: s.market_hash_name,
        type: 'CS Skin',
        pnlPct: pct,
        pnlEur: pnl,
        value: effVal,
      };
    }),
  ];

  const sortedByPnL = [...allAssets].sort((a, b) => b.pnlPct - a.pnlPct);
  const topGainer = sortedByPnL.length > 0 ? sortedByPnL[0] : null;
  const topLoser = sortedByPnL.length > 0 ? sortedByPnL[sortedByPnL.length - 1] : null;

  const maskClass = isAnonymized ? 'blur-xs select-none tracking-wider' : '';

  return (
    <div className="space-y-6 sm:space-y-8">
      {/* Banner Informativo si Valoración Neta está activa */}
      {valuationMode === 'net' && (
        <div className="flex items-center gap-2.5 p-3 rounded-xl bg-emerald-950/30 border border-emerald-800/40 text-emerald-300 text-xs shadow-sm">
          <Scale className="w-4 h-4 shrink-0 text-emerald-400" />
          <span>
            <strong>Valoración Neta activa:</strong> Valores de mercado y rentabilidades calculados tras descontar comisiones de liquidación (-2% CSFloat, -13.04% Steam Market [precio / 1.15], -5% mercados externos, -0.2% criptomonedas).
          </span>
        </div>
      )}
      
      {/* Tarjetas Principales de KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        
        {/* Valor Total Actual */}
        <div className="p-4 rounded-2xl bg-zinc-900/80 border border-zinc-800 shadow-lg relative overflow-hidden">
          <div className="flex items-center justify-between text-zinc-400 mb-2">
            <span className="text-[11px] font-medium uppercase tracking-wider flex items-center gap-1.5">
              <span>Valor Actual</span>
              {valuationMode === 'net' && (
                <span className="px-1.5 py-0.2 rounded text-[9px] font-bold bg-emerald-950 text-emerald-400 border border-emerald-800/60">
                  NETO
                </span>
              )}
            </span>
            <div className="p-1.5 rounded-lg bg-zinc-800 text-emerald-400">
              <Wallet className="w-4 h-4" />
            </div>
          </div>
          <div className={`text-xl sm:text-2xl font-extrabold text-zinc-100 tracking-tight ${maskClass}`}>
            {formatMaskedCurrency(summary.total_value_eur, isAnonymized)}
          </div>
          <div className="mt-1.5 text-[11px] text-zinc-400">
            Suma de valor de mercado
          </div>
        </div>

        {/* Capital Total Invertido */}
        <div className="p-4 rounded-2xl bg-zinc-900/80 border border-zinc-800 shadow-lg relative overflow-hidden">
          <div className="flex items-center justify-between text-zinc-400 mb-2">
            <span className="text-[11px] font-medium uppercase tracking-wider">Capital Invertido</span>
            <div className="p-1.5 rounded-lg bg-zinc-800 text-cyan-400">
              <PiggyBank className="w-4 h-4" />
            </div>
          </div>
          <div className={`text-xl sm:text-2xl font-extrabold text-zinc-100 tracking-tight ${maskClass}`}>
            {formatMaskedCurrency(summary.total_invested_eur, isAnonymized)}
          </div>
          <div className="mt-1.5 text-[11px] text-zinc-400">
            Coste histórico activo
          </div>
        </div>

        {/* PnL Latente (Abierto) (€) */}
        <div className="p-4 rounded-2xl bg-zinc-900/80 border border-zinc-800 shadow-lg relative overflow-hidden">
          <div className="flex items-center justify-between text-zinc-400 mb-2">
            <span className="text-[11px] font-medium uppercase tracking-wider">PnL Latente</span>
            <div
              className={`p-1.5 rounded-lg ${
                isPositivePnL
                  ? 'bg-emerald-950/60 text-emerald-400'
                  : 'bg-rose-950/60 text-rose-400'
              }`}
            >
              {isPositivePnL ? (
                <TrendingUp className="w-4 h-4" />
              ) : (
                <TrendingDown className="w-4 h-4" />
              )}
            </div>
          </div>
          <div
            className={`text-xl sm:text-2xl font-extrabold tracking-tight ${maskClass} ${
              isPositivePnL ? 'text-emerald-400' : 'text-rose-400'
            }`}
          >
            {isPositivePnL && !isAnonymized ? '+' : ''}
            {formatMaskedCurrency(summary.total_pnl_eur, isAnonymized)}
          </div>
          <div className="mt-1.5 text-[11px] text-zinc-400">
            {formatMaskedPercentage(summary.total_pnl_percentage, isAnonymized)} no realizado
          </div>
        </div>

        {/* PnL Realizado (Cerrado) (€) */}
        <div className="p-4 rounded-2xl bg-zinc-900/80 border border-zinc-800 shadow-lg relative overflow-hidden">
          <div className="flex items-center justify-between text-zinc-400 mb-2">
            <span className="text-[11px] font-medium uppercase tracking-wider">PnL Realizado</span>
            <div
              className={`p-1.5 rounded-lg ${
                isPositiveRealized
                  ? 'bg-emerald-950/60 text-emerald-400'
                  : 'bg-rose-950/60 text-rose-400'
              }`}
            >
              <Receipt className="w-4 h-4" />
            </div>
          </div>
          <div
            className={`text-xl sm:text-2xl font-extrabold tracking-tight ${maskClass} ${
              isPositiveRealized ? 'text-emerald-400' : 'text-rose-400'
            }`}
          >
            {isPositiveRealized && !isAnonymized && realizedPnL > 0 ? '+' : ''}
            {formatMaskedCurrency(realizedPnL, isAnonymized)}
          </div>
          <div className="mt-1.5 text-[11px] text-zinc-400">
            Beneficio cerrado ({realizedTrades.length} ventas)
          </div>
        </div>

        {/* Rentabilidad Global (%) */}
        <div className="p-4 rounded-2xl bg-zinc-900/80 border border-zinc-800 shadow-lg relative overflow-hidden">
          <div className="flex items-center justify-between text-zinc-400 mb-2">
            <span className="text-[11px] font-medium uppercase tracking-wider">Retorno Cartera</span>
            <div
              className={`p-1.5 rounded-lg ${
                isPositivePnL
                  ? 'bg-emerald-950/60 text-emerald-400'
                  : 'bg-rose-950/60 text-rose-400'
              }`}
            >
              <Percent className="w-4 h-4" />
            </div>
          </div>
          <div
            className={`text-xl sm:text-2xl font-extrabold tracking-tight ${maskClass} ${
              isPositivePnL ? 'text-emerald-400' : 'text-rose-400'
            }`}
          >
            {formatMaskedPercentage(summary.total_pnl_percentage, isAnonymized)}
          </div>
          <div className="mt-1.5 text-[11px] text-zinc-400">
            Rentabilidad ponderada
          </div>
        </div>

      </div>

      {/* Gráficos de Evolución Temporal y Distribución por Activo (Recharts) */}
      <PortfolioCharts
        snapshots={snapshots}
        isSnapshotsLoading={isSnapshotsLoading}
        cryptos={cryptos}
        skins={skins}
        isAnonymized={isAnonymized}
        valuationMode={valuationMode}
      />

      {/* Desglose por Clase de Activo (Criptomonedas vs CS Skins) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        
        {/* Tarjeta Criptomonedas */}
        <div
          onClick={() => onSelectTab('crypto')}
          className="p-6 rounded-2xl bg-zinc-900/90 border border-zinc-800 hover:border-zinc-700 transition-all cursor-pointer shadow-lg group relative"
        >
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-xl bg-amber-500/10 text-amber-400 border border-amber-500/20">
                <Coins className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-zinc-100 group-hover:text-amber-400 transition-colors">
                  Criptomonedas
                </h3>
                <span className="text-xs text-zinc-500">
                  {summary.crypto.count} posiciones registradas
                </span>
              </div>
            </div>
            <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-zinc-800 text-zinc-300 border border-zinc-700/60">
              {summary.crypto.allocation_percentage.toFixed(1)}% cartera
            </span>
          </div>

          <div className="grid grid-cols-2 gap-4 pt-3 border-t border-zinc-800/80">
            <div>
              <span className="text-xs text-zinc-400 block">Valor Actual</span>
              <span className={`text-lg font-bold text-zinc-100 ${maskClass}`}>
                {formatMaskedCurrency(summary.crypto.total_value_eur, isAnonymized)}
              </span>
            </div>
            <div>
              <span className="text-xs text-zinc-400 block">Inversión</span>
              <span className={`text-lg font-bold text-zinc-100 ${maskClass}`}>
                {formatMaskedCurrency(summary.crypto.total_invested_eur, isAnonymized)}
              </span>
            </div>
            <div>
              <span className="text-xs text-zinc-400 block">PnL (€)</span>
              <span
                className={`text-sm font-semibold ${maskClass} ${
                  cryptoPositive ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {cryptoPositive && !isAnonymized ? '+' : ''}
                {formatMaskedCurrency(summary.crypto.pnl_eur, isAnonymized)}
              </span>
            </div>
            <div>
              <span className="text-xs text-zinc-400 block">Rentabilidad</span>
              <span
                className={`text-sm font-semibold ${maskClass} ${
                  cryptoPositive ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {formatMaskedPercentage(summary.crypto.pnl_percentage, isAnonymized)}
              </span>
            </div>
          </div>
        </div>

        {/* Tarjeta CS Skins */}
        <div
          onClick={() => onSelectTab('skins')}
          className="p-6 rounded-2xl bg-zinc-900/90 border border-zinc-800 hover:border-zinc-700 transition-all cursor-pointer shadow-lg group relative"
        >
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-xl bg-purple-500/10 text-purple-400 border border-purple-500/20">
                <Crosshair className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-zinc-100 group-hover:text-purple-400 transition-colors">
                  Counter-Strike Skins
                </h3>
                <span className="text-xs text-zinc-500">
                  {summary.skins.count} posiciones registradas
                </span>
              </div>
            </div>
            <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-zinc-800 text-zinc-300 border border-zinc-700/60">
              {summary.skins.allocation_percentage.toFixed(1)}% cartera
            </span>
          </div>

          <div className="grid grid-cols-2 gap-4 pt-3 border-t border-zinc-800/80">
            <div>
              <span className="text-xs text-zinc-400 block">Valor Actual (CSFloat)</span>
              <span className={`text-lg font-bold text-zinc-100 block ${maskClass}`}>
                {formatMaskedCurrency(summary.skins.total_value_eur, isAnonymized)}
              </span>
              <span className={`text-xs text-zinc-400 block mt-0.5 ${maskClass}`}>
                Steam: {formatMaskedCurrency(skinsSteamTotalValue, isAnonymized)}
              </span>
            </div>
            <div>
              <span className="text-xs text-zinc-400 block">Inversión</span>
              <span className={`text-lg font-bold text-zinc-100 ${maskClass}`}>
                {formatMaskedCurrency(summary.skins.total_invested_eur, isAnonymized)}
              </span>
            </div>
            <div>
              <span className="text-xs text-zinc-400 block">PnL (€)</span>
              <span
                className={`text-sm font-semibold ${maskClass} ${
                  skinsPositive ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {skinsPositive && !isAnonymized ? '+' : ''}
                {formatMaskedCurrency(summary.skins.pnl_eur, isAnonymized)}
              </span>
            </div>
            <div>
              <span className="text-xs text-zinc-400 block">Rentabilidad</span>
              <span
                className={`text-sm font-semibold ${maskClass} ${
                  skinsPositive ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {formatMaskedPercentage(summary.skins.pnl_percentage, isAnonymized)}
              </span>
            </div>
          </div>
        </div>

      </div>

      {/* Barra de Distribución / Asignación de Cartera */}
      <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800">
        <div className="flex items-center justify-between mb-3 text-xs">
          <span className="font-semibold text-zinc-300 uppercase tracking-wider">
            Distribución de Capital por Categoría
          </span>
          <span className={`text-zinc-400 ${maskClass}`}>
            Total: {formatMaskedCurrency(summary.total_value_eur, isAnonymized)}
          </span>
        </div>

        <div className="w-full h-3 rounded-full bg-zinc-800 overflow-hidden flex">
          <div
            className="h-full bg-amber-500 transition-all duration-500"
            style={{ width: `${Math.max(0, Math.min(100, summary.crypto.allocation_percentage))}%` }}
            title={`Cripto: ${summary.crypto.allocation_percentage.toFixed(1)}%`}
          />
          <div
            className="h-full bg-purple-500 transition-all duration-500"
            style={{ width: `${Math.max(0, Math.min(100, summary.skins.allocation_percentage))}%` }}
            title={`CS Skins: ${summary.skins.allocation_percentage.toFixed(1)}%`}
          />
        </div>

        <div className="flex items-center justify-between mt-3 text-xs text-zinc-400">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" />
            <span>
              Cripto: {summary.crypto.allocation_percentage.toFixed(1)}% (
              <span className={maskClass}>
                {formatMaskedCurrency(summary.crypto.total_value_eur, isAnonymized)}
              </span>
              )
            </span>
          </div>
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-purple-500 inline-block" />
            <span>
              CS Skins: {summary.skins.allocation_percentage.toFixed(1)}% (
              <span className={maskClass}>
                {formatMaskedCurrency(summary.skins.total_value_eur, isAnonymized)}
              </span>
              )
            </span>
          </div>
        </div>
      </div>

      {/* Activos más destacados (Top gainer y top loser) */}
      {(topGainer || topLoser) && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {topGainer && (
            <div className="p-4 rounded-xl bg-zinc-900/60 border border-emerald-950/80 flex items-center justify-between">
              <div>
                <span className="text-[11px] font-semibold text-emerald-400 uppercase tracking-wider block">
                  Mejor Rendimiento
                </span>
                <span className="text-sm font-bold text-zinc-200">
                  {topGainer.name}
                </span>
                <span className="text-xs text-zinc-500 block">
                  {topGainer.type} • Valor:{' '}
                  <span className={maskClass}>
                    {formatMaskedCurrency(topGainer.value, isAnonymized)}
                  </span>
                </span>
              </div>
              <div className="text-right">
                <span className={`text-sm font-bold text-emerald-400 ${maskClass}`}>
                  {formatMaskedPercentage(topGainer.pnlPct, isAnonymized)}
                </span>
                <span className={`text-xs text-emerald-500/80 block ${maskClass}`}>
                  {!isAnonymized && '+'}
                  {formatMaskedCurrency(topGainer.pnlEur, isAnonymized)}
                </span>
              </div>
            </div>
          )}

          {topLoser && topLoser !== topGainer && (
            <div className="p-4 rounded-xl bg-zinc-900/60 border border-rose-950/80 flex items-center justify-between">
              <div>
                <span className="text-[11px] font-semibold text-rose-400 uppercase tracking-wider block">
                  Menor Rendimiento
                </span>
                <span className="text-sm font-bold text-zinc-200">
                  {topLoser.name}
                </span>
                <span className="text-xs text-zinc-500 block">
                  {topLoser.type} • Valor:{' '}
                  <span className={maskClass}>
                    {formatMaskedCurrency(topLoser.value, isAnonymized)}
                  </span>
                </span>
              </div>
              <div className="text-right">
                <span className={`text-sm font-bold text-rose-400 ${maskClass}`}>
                  {formatMaskedPercentage(topLoser.pnlPct, isAnonymized)}
                </span>
                <span className={`text-xs text-rose-500/80 block ${maskClass}`}>
                  {formatMaskedCurrency(topLoser.pnlEur, isAnonymized)}
                </span>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Sección de Operaciones Cerradas (Realized Trades) */}
      <div className="rounded-2xl bg-zinc-900/80 border border-zinc-800 shadow-lg overflow-hidden">
        <button
          type="button"
          onClick={() => setIsTradesExpanded(!isTradesExpanded)}
          className="w-full flex items-center justify-between p-5 text-left hover:bg-zinc-800/30 transition-colors focus:outline-none"
        >
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <Receipt className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-zinc-100 flex items-center gap-2">
                <span>Operaciones Cerradas (PnL Realizado)</span>
                <span className="text-xs font-mono font-normal px-2 py-0.5 rounded-full bg-zinc-800 text-zinc-400">
                  {realizedTrades.length} {realizedTrades.length === 1 ? 'venta' : 'ventas'}
                </span>
              </h3>
              <p className="text-xs text-zinc-400">
                Historial de liquidaciones ejecutadas y rentabilidades consolidadas
              </p>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="text-right hidden sm:block">
              <span className="text-xs text-zinc-400 block">Total Realizado</span>
              <span
                className={`text-sm font-mono font-bold ${maskClass} ${
                  isPositiveRealized ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {isPositiveRealized && !isAnonymized && realizedPnL > 0 ? '+' : ''}
                {formatMaskedCurrency(realizedPnL, isAnonymized)}
              </span>
            </div>
            <div className="p-1 rounded-lg text-zinc-400 hover:text-zinc-200">
              {isTradesExpanded ? (
                <ChevronUp className="w-5 h-5" />
              ) : (
                <ChevronDown className="w-5 h-5" />
              )}
            </div>
          </div>
        </button>

        {isTradesExpanded && (
          <div className="border-t border-zinc-800 overflow-x-auto">
            {realizedTrades.length === 0 ? (
              <div className="py-12 text-center text-zinc-500 text-xs font-sans">
                Aún no has registrado ninguna venta en tu cartera. Usa el menú de opciones (···) en Cripto o Skins para "Registrar Venta".
              </div>
            ) : (
              <table className="w-full text-left text-xs text-zinc-300">
                <thead className="bg-zinc-950/80 text-[11px] font-semibold uppercase tracking-wider text-zinc-400 border-b border-zinc-800">
                  <tr>
                    <th className="py-3 px-4">Fecha</th>
                    <th className="py-3 px-4">Activo</th>
                    <th className="py-3 px-4">Tipo</th>
                    <th className="py-3 px-4 text-right">Cantidad Vendida</th>
                    <th className="py-3 px-4 text-right">P. Compra (€)</th>
                    <th className="py-3 px-4 text-right">P. Venta (€)</th>
                    <th className="py-3 px-4 text-right">Total Percibido</th>
                    <th className="py-3 px-4 text-right">PnL Realizado</th>
                    <th className="py-3 px-3 text-center w-10"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/60 font-mono">
                  {realizedTrades.map((t) => {
                    const isPositive = t.pnl_eur >= 0;
                    const dateFormatted = t.sold_at
                      ? new Date(t.sold_at).toLocaleString('es-ES', {
                          day: '2-digit',
                          month: '2-digit',
                          year: 'numeric',
                          hour: '2-digit',
                          minute: '2-digit',
                        })
                      : '—';
                    const totalReceived = t.sell_price_eur * t.amount_sold;

                    return (
                      <tr key={t.id} className="hover:bg-zinc-800/30 transition-colors font-sans">
                        <td className="py-3 px-4 text-xs font-mono text-zinc-400 whitespace-nowrap">
                          {dateFormatted}
                        </td>
                        <td className="py-3 px-4 font-medium text-zinc-100">
                          <div className="flex items-center gap-2">
                            <span className="font-bold">{t.asset_name}</span>
                            {t.detail && (
                              <span className="px-1.5 py-0.5 text-[10px] font-normal bg-zinc-800 text-zinc-400 rounded">
                                {t.detail}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-3 px-4 text-xs font-sans">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase ${
                              t.asset_type === 'crypto'
                                ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                                : 'bg-purple-500/10 text-purple-400 border border-purple-500/20'
                            }`}
                          >
                            {t.asset_type}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right font-mono text-zinc-200">
                          {t.amount_sold.toLocaleString('es-ES', { maximumFractionDigits: 6 })}
                        </td>
                        <td className={`py-3 px-4 text-right font-mono text-zinc-400 ${maskClass}`}>
                          {formatMaskedCurrency(t.buy_price_eur, isAnonymized)}
                        </td>
                        <td className={`py-3 px-4 text-right font-mono text-zinc-200 ${maskClass}`}>
                          {formatMaskedCurrency(t.sell_price_eur, isAnonymized)}
                        </td>
                        <td className={`py-3 px-4 text-right font-mono font-medium text-zinc-100 ${maskClass}`}>
                          {formatMaskedCurrency(totalReceived, isAnonymized)}
                        </td>
                        <td className="py-3 px-4 text-right font-sans">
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
                            <span>{formatMaskedPercentage(t.pnl_percentage, isAnonymized)}</span>
                          </div>
                          <div
                            className={`text-[11px] font-mono ${maskClass} ${
                              isPositive ? 'text-emerald-500/80' : 'text-rose-500/80'
                            }`}
                          >
                            {isPositive && !isAnonymized ? '+' : ''}
                            {formatMaskedCurrency(t.pnl_eur, isAnonymized)}
                          </div>
                        </td>

                        {/* Botón Eliminar Registro de Venta */}
                        <td className="py-3 px-3 text-center font-sans">
                          <button
                            type="button"
                            onClick={() => {
                              if (
                                window.confirm(
                                  `¿Estás seguro de que deseas eliminar la operación cerrada de "${t.asset_name}" (${t.amount_sold} u.) del historial de ventas?`
                                )
                              ) {
                                onDeleteTrade?.(t.id);
                              }
                            }}
                            className="p-1.5 rounded-lg text-zinc-500 hover:text-rose-400 hover:bg-rose-950/40 transition-colors cursor-pointer"
                            title="Eliminar este registro del historial"
                            aria-label={`Eliminar registro de ${t.asset_name}`}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>

    </div>
  );
};
