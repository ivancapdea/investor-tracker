import { Activity, useState, useEffect, useCallback, useMemo } from 'react';
import { Header } from './components/Header';
import { TabSelector } from './components/TabSelector';
import { LoadingState } from './components/LoadingState';
import { ErrorState } from './components/ErrorState';
import { AccessTokenForm } from './components/AccessTokenForm';
import { StalePricesNotice } from './components/StalePricesNotice';
import { AddInvestmentModal, type InvestmentPreset } from './components/AddInvestmentModal';
import { EditInvestmentModal, type EditableItem } from './components/EditInvestmentModal';
import { SellInvestmentModal, type SellableItem } from './components/SellInvestmentModal';
import { PortfolioOverview } from './features/portfolio/PortfolioOverview';
import { AssetPage } from './features/assets/AssetPage';
import { getCryptoDetail, getSkinDetail } from './features/assets/assetDetail';
import { CryptoList } from './features/assets/CryptoList';
import { SkinsList } from './features/assets/SkinsList';
import { AlertsButton } from './features/alerts/AlertsButton';
import { AlertsPanel } from './features/alerts/AlertsPanel';
import { useAlerts } from './features/alerts/useAlerts';
import { HighlightsCard } from './features/news/HighlightsCard';
import { NewsPage } from './features/news/NewsPage';
import { useNews } from './features/news/useNews';
import {
  getInversiones,
  deleteInversion,
  deleteRealizedTrade,
  undoRealizedTrade,
  getErrorMessage,
  isTokenRequired,
  saveAccessToken,
  type LoadMode,
} from './services/api';
import {
  getEffectiveSkinPrice,
  formatSince,
  getCryptoValue,
  getDayChange,
  getSkinValue,
  oldestPriceDate,
} from './utils/formatters';
import { useRoute, type AssetRef } from './utils/useRoute';
import type {
  CryptoInvestment,
  PortfolioResponse,
  RealizedTrade,
  SkinInvestment,
} from './types/api';
import type { PortfolioSummary, ServerStatus, TabId, ValuationMode } from './types/investments';

// Frecuencia de consulta mientras el servidor actualiza cotizaciones en segundo plano
const REFRESH_POLL_MS = 3000;
// Con la página abierta: recoger los precios que el servidor actualiza por su cuenta
const IDLE_POLL_MS = 5 * 60 * 1000;
// Sin conexión: volver a intentarlo hasta que el servidor responda
const RECONNECT_POLL_MS = 15000;

const TAB_NAMES: Record<TabId, string> = {
  overview: 'Resumen',
  crypto: 'Criptomonedas',
  skins: 'CS Skins',
  news: 'Noticias',
};
const tabOf = (asset: AssetRef) => (asset.type === 'crypto' ? 'crypto' : 'skins');

function App() {
  const { asset, isNews, openAsset, closeAsset, openNews, showList } = useRoute();
  // Pestaña de la cartera a la que se vuelve desde Noticias
  const [listTab, setListTab] = useState<Exclude<TabId, 'news'>>(() =>
    asset ? tabOf(asset) : 'overview'
  );
  const activeTab: TabId = isNews ? 'news' : listTab;
  const [serverStatus, setServerStatus] = useState<ServerStatus>('checking');
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [needsToken, setNeedsToken] = useState<boolean>(false);
  const [data, setData] = useState<PortfolioResponse | null>(null);

  // Estado del Modal de Nueva Inversión
  const [isAddModalOpen, setIsAddModalOpen] = useState<boolean>(false);
  // Desde la ficha de un activo, con sus datos ya puestos
  const [addPreset, setAddPreset] = useState<InvestmentPreset | null>(null);

  // Estados de Modales de Edición y Venta
  const [editingItem, setEditingItem] = useState<EditableItem | null>(null);
  const [sellingItem, setSellingItem] = useState<SellableItem | null>(null);
  // Deshaciendo o borrando una venta: impide repetir la petición
  const [isTradeBusy, setIsTradeBusy] = useState<boolean>(false);

  const { alerts, reloadAlerts } = useAlerts(data);
  // Panel de alertas: null = cerrado. assetKey rellena el activo de una alerta nueva
  const [alertsPanel, setAlertsPanel] = useState<{ assetKey: string | null } | null>(null);
  const closeAlerts = useCallback(() => setAlertsPanel(null), []);
  const handleCreateAlert = useCallback(
    (item: { asset_key: string }) => setAlertsPanel({ assetKey: item.asset_key }),
    []
  );

  // Estado del Modo Privacidad / Anonimización (persistido en localStorage)
  const [isAnonymized, setIsAnonymized] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem('investor_app_anonymized');
      return saved === 'true';
    } catch {
      return false;
    }
  });

  const handleToggleAnonymized = useCallback(() => {
    setIsAnonymized((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('investor_app_anonymized', String(next));
      } catch {
        // En caso de modo incógnito restrictivo o cookies bloqueadas
      }
      return next;
    });
  }, []);

  // Estado del Modo de Valoración: Bruto vs Neto (descontando comisiones de mercado)
  const [valuationMode, setValuationMode] = useState<ValuationMode>(() => {
    try {
      const saved = localStorage.getItem('investor_app_valuation_mode');
      return saved === 'net' ? 'net' : 'gross';
    } catch {
      return 'gross';
    }
  });

  const handleToggleValuationMode = useCallback((mode: ValuationMode) => {
    setValuationMode(mode);
    try {
      localStorage.setItem('investor_app_valuation_mode', mode);
    } catch {
      // Ignorar restricciones locales
    }
  }, []);

  const openTab = useCallback(
    (tab: TabId) => {
      if (tab === 'news') return openNews();
      setListTab(tab);
      showList();
    },
    [openNews, showList]
  );

  // Compras del activo cuya ficha está abierta
  const assetLots = useMemo(() => {
    const isOpen = (item: { asset_key: string }) => item.asset_key === asset?.key;
    return {
      cryptos: asset?.type === 'crypto' ? (data?.cryptos ?? []).filter(isOpen) : [],
      skins: asset?.type === 'skin' ? (data?.skins ?? []).filter(isOpen) : [],
    };
  }, [asset, data]);
  const isAssetShown = assetLots.cryptos.length + assetLots.skins.length > 0;

  // Vendido, eliminado o de una dirección antigua: se vuelve a la lista
  const isAssetMissing = asset !== null && data !== null && !isAssetShown;
  useEffect(() => {
    if (isAssetMissing) closeAsset();
  }, [isAssetMissing, closeAsset]);

  const loadData = useCallback(async (mode: LoadMode = 'normal') => {
    try {
      const response = await getInversiones(mode);
      setData(response);
      setServerStatus('online');
      setErrorMessage(null);
      setNeedsToken(false);
    } catch (err: unknown) {
      setServerStatus('offline');
      setNeedsToken(isTokenRequired(err));
      setErrorMessage(getErrorMessage(err, 'no se pudieron consultar los datos.'));
    } finally {
      setIsLoading(false);
    }
  }, []);

  // Carga inicial
  useEffect(() => {
    const timer = setTimeout(() => loadData());
    return () => clearTimeout(timer);
  }, [loadData]);

  // Mantener al día la página abierta, sin pedir al servidor más refrescos de los que ya hace
  const isOffline = errorMessage !== null;
  const isServerRefreshing = !!data?.refreshing;
  useEffect(() => {
    if (needsToken) return;
    let delay = IDLE_POLL_MS;
    if (isServerRefreshing) delay = REFRESH_POLL_MS;
    if (isOffline) delay = RECONNECT_POLL_MS;
    const timer = setInterval(() => loadData('passive'), delay);
    return () => clearInterval(timer);
  }, [needsToken, isOffline, isServerRefreshing, loadData]);

  // Si fallan las noticias, se comprueba si es el servidor el que no responde
  const checkServer = useCallback(() => void loadData('passive'), [loadData]);
  const news = useNews(data !== null && !isOffline, checkServer);

  // Recarga los datos; con force inicia además un refresco de cotizaciones en el servidor
  const handleRefresh = useCallback(
    (force: boolean = false) => {
      setIsLoading(true);
      return loadData(force ? 'force' : 'normal');
    },
    [loadData]
  );

  const handleSubmitToken = useCallback(
    (token: string) => {
      saveAccessToken(token);
      handleRefresh();
    },
    [handleRefresh]
  );

  const handleManualRefresh = useCallback(() => {
    handleRefresh(true);
  }, [handleRefresh]);

  // Antigüedad real de los precios: la cotización menos reciente de la cartera
  const pricesAsOf = useMemo(
    () => oldestPriceDate([...(data?.cryptos || []), ...(data?.skins || [])]),
    [data]
  );

  // Cálculo memoizado del resumen financiero del portafolio (responde a valuationMode)
  const summary: PortfolioSummary = useMemo(() => {
    const cryptos = data?.cryptos || [];
    const skins = data?.skins || [];
    // Las monedas estables suman lo mismo al valor y a lo invertido: no generan PnL
    const stableValue = (data?.stablecoins || []).reduce((acc, s) => acc + s.value_eur, 0);

    const cryptoInvested = cryptos.reduce((acc, c) => acc + c.total_invested_eur, stableValue);
    const cryptoValue = cryptos.reduce((acc, c) => acc + getCryptoValue(c, valuationMode), stableValue);
    const cryptoPnL = cryptoValue - cryptoInvested;
    const cryptoPnLPct = cryptoInvested > 0 ? (cryptoPnL / cryptoInvested) * 100 : 0;

    const skinsInvested = skins.reduce((acc, s) => acc + (s.total_invested_eur || s.buy_price_eur * s.amount), 0);
    const skinsValue = skins.reduce((acc, s) => acc + getSkinValue(s, valuationMode), 0);
    const skinsPnL = skinsValue - skinsInvested;
    const skinsPnLPct = skinsInvested > 0 ? (skinsPnL / skinsInvested) * 100 : 0;

    const totalInvested = cryptoInvested + skinsInvested;
    const totalValue = cryptoValue + skinsValue;
    const totalPnL = totalValue - totalInvested;
    const totalPnLPct = totalInvested > 0 ? (totalPnL / totalInvested) * 100 : 0;

    const totalRealizedPnL = (data?.realized_trades || []).reduce(
      (acc, t) => acc + (t.pnl_eur || 0),
      0
    );

    const cryptoAlloc = totalValue > 0 ? (cryptoValue / totalValue) * 100 : 0;
    const skinsAlloc = totalValue > 0 ? (skinsValue / totalValue) * 100 : 0;

    return {
      total_value_eur: totalValue,
      total_invested_eur: totalInvested,
      total_pnl_eur: totalPnL,
      total_pnl_percentage: totalPnLPct,
      total_realized_pnl_eur: totalRealizedPnL,
      day_change: getDayChange(cryptos, skins, data?.previous_day ?? null, valuationMode),
      usd_eur_rate: data?.usd_eur_rate,
      crypto: {
        total_value_eur: cryptoValue,
        total_invested_eur: cryptoInvested,
        pnl_eur: cryptoPnL,
        pnl_percentage: cryptoPnLPct,
        allocation_percentage: cryptoAlloc,
        count: cryptos.length,
      },
      skins: {
        total_value_eur: skinsValue,
        total_invested_eur: skinsInvested,
        pnl_eur: skinsPnL,
        pnl_percentage: skinsPnLPct,
        allocation_percentage: skinsAlloc,
        count: skins.length,
      },
    };
  }, [data, valuationMode]);

  // Manejadores de acciones para Crypto
  const handleEditCrypto = useCallback((c: CryptoInvestment) => {
    setEditingItem({
      id: c.id,
      version: c.version,
      tipo: 'crypto',
      symbol: c.symbol,
      coin_id: c.coin_id,
      amount: c.amount,
      buy_price: c.buy_price,
      buy_price_eur: c.buy_price_eur,
      paid_price_eur: c.paid_price_eur,
      buy_fx_estimated: c.buy_fx_estimated,
      buy_date: c.buy_date,
      fee_eur: c.fee_eur,
    });
  }, []);

  const handleSellCrypto = useCallback((c: CryptoInvestment) => {
    setSellingItem({
      id: c.id,
      version: c.version,
      tipo: 'crypto',
      name: c.symbol,
      detail: c.coin_id,
      amount: c.amount,
      buy_price: c.buy_price,
      buy_price_eur: c.buy_price_eur,
      current_price: c.current_price_usd,
      buy_date: c.buy_date,
      fee_eur: c.fee_eur,
    });
  }, []);

  const handleDeleteCrypto = useCallback(
    async (c: CryptoInvestment) => {
      try {
        await deleteInversion('crypto', c);
      } catch (err) {
        console.error('Error al eliminar inversión crypto:', err);
        alert(getErrorMessage(err, 'no se pudo eliminar la inversión de criptomoneda.'));
      }
      handleRefresh(); // también si falla: la lista puede ser antigua
    },
    [handleRefresh]
  );

  // Manejadores de acciones para Skins
  const handleEditSkin = useCallback((s: SkinInvestment) => {
    setEditingItem({
      id: s.id,
      version: s.version,
      tipo: 'skin',
      market_hash_name: s.market_hash_name,
      wear: s.wear,
      float_value: s.float_value,
      amount: s.amount,
      buy_price: s.buy_price_eur,
      buy_price_eur: s.buy_price_eur,
      buy_date: s.buy_date,
      fee_eur: s.fee_eur,
    });
  }, []);

  const handleSellSkin = useCallback((s: SkinInvestment) => {
    const effectivePrice = getEffectiveSkinPrice(s);
    setSellingItem({
      id: s.id,
      version: s.version,
      tipo: 'skin',
      name: s.market_hash_name,
      detail: s.wear,
      amount: s.amount,
      buy_price: s.buy_price_eur,
      buy_price_eur: s.buy_price_eur,
      current_price: effectivePrice,
      buy_date: s.buy_date,
      fee_eur: s.fee_eur,
    });
  }, []);

  const handleDeleteSkin = useCallback(
    async (s: SkinInvestment) => {
      try {
        await deleteInversion('skin', s);
      } catch (err) {
        console.error('Error al eliminar inversión skin:', err);
        alert(getErrorMessage(err, 'no se pudo eliminar la inversión de CS Skin.'));
      }
      handleRefresh();
    },
    [handleRefresh]
  );

  // Acciones sobre una venta cerrada. Si fallan también se recarga: la lista puede ser antigua
  const runTradeAction = useCallback(
    async (action: () => Promise<string | void>, fallback: string) => {
      setIsTradeBusy(true);
      try {
        const message = await action();
        if (message) alert(message);
      } catch (err) {
        console.error('Error en una operación cerrada:', err);
        alert(getErrorMessage(err, fallback));
      }
      await handleRefresh();
      setIsTradeBusy(false);
    },
    [handleRefresh]
  );

  const handleUndoTrade = useCallback(
    (trade: RealizedTrade) =>
      runTradeAction(
        async () => (await undoRealizedTrade(trade)).message,
        'no se pudo deshacer la venta.'
      ),
    [runTradeAction]
  );

  const handleDeleteTrade = useCallback(
    (trade: RealizedTrade) =>
      runTradeAction(
        () => deleteRealizedTrade(trade),
        'no se pudo borrar la venta del historial.'
      ),
    [runTradeAction]
  );

  const assetPageProps = {
    backLabel: TAB_NAMES[activeTab],
    alerts: (alerts?.alerts ?? []).filter(
      (a) => a.asset_type === asset?.type && a.asset_key === asset.key
    ),
    isAnonymized,
    valuationMode,
    onBack: closeAsset,
    onCreateAlert: handleCreateAlert,
    onAlertsChanged: reloadAlerts,
  };

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col font-sans selection:bg-emerald-500/20 selection:text-emerald-300">
      {/* Header Superior con control de privacidad y botón de alta */}
      <Header
        serverStatus={serverStatus}
        isLoading={isLoading || isServerRefreshing}
        onRefresh={handleManualRefresh}
        onRestored={() => handleRefresh()}
        pricesAsOf={pricesAsOf}
        lastBackupAt={data?.last_backup_at}
        isAnonymized={isAnonymized}
        onToggleAnonymized={handleToggleAnonymized}
        onOpenAddModal={() => setIsAddModalOpen(true)}
        valuationMode={valuationMode}
        onToggleValuationMode={handleToggleValuationMode}
      />

      {/* Contenido Principal */}
      <main className="flex-1 max-w-page w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 xl:py-6 space-y-6 sm:space-y-8 xl:space-y-6">
        
        {/* Barra superior de pestañas (visible si no hay error bloqueante o si ya hay datos previos) */}
        {(!errorMessage || data) && (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <TabSelector
              activeTab={activeTab}
              onTabChange={openTab}
              cryptoCount={data?.cryptos.length || 0}
              skinsCount={data?.skins.length || 0}
            />
            {alerts && (
              <AlertsButton
                unread={alerts.unread}
                onClick={() => setAlertsPanel({ assetKey: null })}
              />
            )}
          </div>
        )}

        {/* Notificación no intrusiva si el servidor cayó pero conservamos datos previos en cache */}
        {errorMessage && data && (
          <div className="p-4 rounded-xl bg-rose-950/30 border border-rose-900/50 text-rose-300 text-xs flex items-center justify-between">
            <span>
              Aviso: Mostrando los últimos datos conocidos. {errorMessage}
            </span>
            <button
              onClick={handleManualRefresh}
              className="px-2.5 py-1 rounded bg-rose-900/60 hover:bg-rose-800 text-rose-200 font-medium transition-colors cursor-pointer"
            >
              Reintentar
            </button>
          </div>
        )}

        {/* Mientras se actualizan los precios o si no hay conexión, ya se indica de otra forma */}
        {data && !isLoading && !isServerRefreshing && !isOffline && (isAssetShown || !isNews) && (
          <StalePricesNotice
            cryptos={isAssetShown ? assetLots.cryptos : activeTab === 'skins' ? [] : data.cryptos}
            skins={isAssetShown ? assetLots.skins : activeTab === 'crypto' ? [] : data.skins}
            approximateRate={data.usd_eur_rate_estimated ? data.usd_eur_rate : undefined}
            onRetry={handleManualRefresh}
          />
        )}

        {/* Estado de Carga Inicial */}
        {isLoading && !data && <LoadingState />}

        {/* Estado de Error si no hay datos */}
        {errorMessage && !data && !isLoading && !needsToken && (
          <ErrorState
            message={errorMessage}
            onRetry={() => handleRefresh()}
            isRetrying={isLoading}
          />
        )}

        {/* Acceso desde otro dispositivo: el servidor pide la clave */}
        {needsToken && !isLoading && <AccessTokenForm onSubmit={handleSubmitToken} />}

        {/* Ficha de un activo */}
        {data && assetLots.cryptos.length > 0 && (
          <AssetPage
            key={assetLots.cryptos[0].asset_key}
            detail={getCryptoDetail(assetLots.cryptos, valuationMode)}
            changeReference="en 24 h"
            onAddPurchase={(c) =>
              setAddPreset({ tipo: 'crypto', symbol: c.symbol, coinId: c.coin_id })
            }
            onEdit={handleEditCrypto}
            onSell={handleSellCrypto}
            onDelete={handleDeleteCrypto}
            {...assetPageProps}
          />
        )}
        {data && assetLots.skins.length > 0 && (
          <AssetPage
            key={assetLots.skins[0].asset_key}
            detail={getSkinDetail(assetLots.skins, valuationMode)}
            changeReference={data.previous_day ? formatSince(data.previous_day) : ''}
            onAddPurchase={(s) =>
              setAddPreset({ tipo: 'skin', marketHashName: s.market_hash_name, wear: s.wear ?? '' })
            }
            onEdit={handleEditSkin}
            onSell={handleSellSkin}
            onDelete={handleDeleteSkin}
            {...assetPageProps}
          />
        )}

        {/* Vistas según pestaña activa cuando hay datos. Con una ficha abierta se ocultan sin
            desmontarlas: al volver conservan su búsqueda, filtro, orden y posición */}
        {data && (
          <Activity mode={isNews && !isAssetShown ? 'visible' : 'hidden'}>
            <NewsPage {...news} />
          </Activity>
        )}
        {data && (
          <Activity mode={isNews || isAssetShown ? 'hidden' : 'visible'}>
            {listTab === 'overview' && (
              <PortfolioOverview
                summary={summary}
                cryptos={data.cryptos}
                skins={data.skins}
                stablecoins={data.stablecoins}
                realizedTrades={data.realized_trades}
                previousDay={data.previous_day}
                historySince={data.history_since}
                highlights={<HighlightsCard {...news} onSeeAll={openNews} />}
                onSelectTab={openTab}
                onOpenAsset={openAsset}
                isAnonymized={isAnonymized}
                valuationMode={valuationMode}
                onUndoTrade={handleUndoTrade}
                onDeleteTrade={handleDeleteTrade}
                isTradeBusy={isTradeBusy}
              />
            )}

            {listTab === 'crypto' && (
              <CryptoList
                cryptos={data.cryptos}
                stablecoins={data.stablecoins}
                trash={data.trash.filter((t) => t.asset_type === 'crypto')}
                isAnonymized={isAnonymized}
                valuationMode={valuationMode}
                onOpen={(c) => openAsset({ type: 'crypto', key: c.asset_key })}
                onEdit={handleEditCrypto}
                onSell={handleSellCrypto}
                onCreateAlert={handleCreateAlert}
                onDelete={handleDeleteCrypto}
                onRefresh={handleRefresh}
              />
            )}

            {listTab === 'skins' && (
              <SkinsList
                skins={data.skins}
                trash={data.trash.filter((t) => t.asset_type === 'skin')}
                isAnonymized={isAnonymized}
                valuationMode={valuationMode}
                onOpen={(s) => openAsset({ type: 'skin', key: s.asset_key })}
                onEdit={handleEditSkin}
                onSell={handleSellSkin}
                onCreateAlert={handleCreateAlert}
                onDelete={handleDeleteSkin}
                onRefresh={handleRefresh}
              />
            )}
          </Activity>
        )}
      </main>

      {/* Modal para Crear Nueva Inversión */}
      <AddInvestmentModal
        isOpen={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        onSuccess={() => handleRefresh()}
        usdEurRate={data?.usd_eur_rate}
      />
      {addPreset && (
        <AddInvestmentModal
          isOpen
          preset={addPreset}
          onClose={() => setAddPreset(null)}
          onSuccess={() => handleRefresh()}
          usdEurRate={data?.usd_eur_rate}
        />
      )}

      {/* Modal para Editar Inversión */}
      {editingItem && (
        <EditInvestmentModal
          key={`${editingItem.tipo}-${editingItem.id}`}
          item={editingItem}
          isAnonymized={isAnonymized}
          onClose={() => setEditingItem(null)}
          onReload={() => handleRefresh()}
        />
      )}

      {/* Modal para Registrar Venta */}
      {sellingItem && (
        <SellInvestmentModal
          key={`${sellingItem.tipo}-${sellingItem.id}`}
          item={sellingItem}
          usdEurRate={data?.usd_eur_rate}
          onClose={() => setSellingItem(null)}
          onReload={() => handleRefresh()}
        />
      )}

      {alertsPanel && alerts && (
        <AlertsPanel
          data={alerts}
          initialAssetKey={alertsPanel.assetKey}
          isAnonymized={isAnonymized}
          onClose={closeAlerts}
          onChanged={reloadAlerts}
          onOpenAsset={(ref) => {
            closeAlerts();
            const owned: { asset_key: string }[] = ref.type === 'crypto' ? data!.cryptos : data!.skins;
            if (owned.some((item) => item.asset_key === ref.key)) openAsset(ref);
            else openTab(tabOf(ref));
          }}
        />
      )}

      {/* Footer Minimalista */}
      <footer className="border-t border-zinc-800/80 bg-zinc-950/60 py-6 text-center text-xs text-zinc-500">
        <div className="max-w-page mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-2">
          <span>Investment Tracker &copy; 2026</span>
          <span>Precios de CoinGecko, Binance, KuCoin, CSFloat, Steam y otros mercados de skins</span>
        </div>
      </footer>
    </div>
  );
}

export default App;
