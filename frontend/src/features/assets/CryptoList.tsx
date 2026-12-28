import React, { useState } from 'react';
import { CalendarDays, Coins } from 'lucide-react';
import type {
  Asset,
  CryptoInvestment,
  StablecoinBalance,
  Totals,
  TrashedPurchase,
} from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import { AssetTable, type AssetLabel } from '../../components/AssetTable';
import { formatMaskedPrice, lacksBuyDate, privacyClass } from '../../utils/formatters';
import { TrashButton } from '../trash/TrashButton';
import { BuyDatesModal } from './BuyDatesModal';
import { StablecoinStrip } from './StablecoinStrip';

interface CryptoListProps {
  cryptos: CryptoInvestment[];
  assets: Asset[];
  /** Sin las monedas estables. */
  totals: Totals;
  stablecoins: StablecoinBalance[];
  stablecoinsEur: number;
  trash: TrashedPurchase[];
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  onOpen: (crypto: CryptoInvestment) => void;
  onEdit: (crypto: CryptoInvestment) => void;
  onSell: (crypto: CryptoInvestment) => void;
  onCreateAlert: (crypto: CryptoInvestment) => void;
  onDelete: (crypto: CryptoInvestment) => void;
  onRefresh: () => Promise<void>;
}

interface CryptoLabel extends AssetLabel<CryptoInvestment> {
  buyPriceEur: number;
  buyPriceUsd: number;
  priceUsd: number;
  priceEur: number;
}

export const CryptoList: React.FC<CryptoListProps> = ({
  cryptos,
  stablecoins,
  stablecoinsEur,
  trash,
  isAnonymized,
  valuationMode,
  onRefresh,
  ...tableProps
}) => {
  const [isDatesOpen, setIsDatesOpen] = useState(false);
  const withoutDate = cryptos.filter(lacksBuyDate).length;

  const describe = (items: CryptoInvestment[], asset: Asset | null): CryptoLabel => {
    const [first] = items;
    const name = first.symbol.trim().toUpperCase();
    const figures = (asset ?? first)[valuationMode];
    return {
      name,
      subtitle: items.length > 1 ? 'Precio medio ponderado' : first.coin_id,
      avatar: name.slice(0, 3),
      items,
      asset,
      buyPriceUsd: asset?.buy_price_usd ?? first.buy_price,
      buyPriceEur: (asset ?? first).buy_price_eur,
      priceUsd: figures.price_usd ?? 0,
      priceEur: figures.price_eur,
    };
  };

  const dualPrice = (usd: number, eur: number, note?: React.ReactNode) => (
    <div className={privacyClass(isAnonymized)}>
      <div>{formatMaskedPrice(usd, isAnonymized, 'USD')}</div>
      <div className="text-2xs text-zinc-500">
        {formatMaskedPrice(eur, isAnonymized)}
        {note}
      </div>
    </div>
  );

  return (
    <>
      <AssetTable
        accent="amber"
        icon={Coins}
        title="Cartera Cripto"
        items={cryptos}
        describe={describe}
        matches={(c, term) =>
          c.symbol.toLowerCase().includes(term) || c.coin_id.toLowerCase().includes(term)
        }
        searchPlaceholder="Buscar por símbolo o ID..."
        actions={
          <>
            {trash.length > 0 && (
              <TrashButton trash={trash} isAnonymized={isAnonymized} onChanged={onRefresh} />
            )}
            {withoutDate > 0 && (
              <button
                type="button"
                onClick={() => setIsDatesOpen(true)}
                title="El coste en euros de estas compras usa un cambio dólar/euro aproximado"
                className="inline-flex items-center gap-1.5 px-2.5 py-2 rounded-lg border border-amber-500/30 bg-amber-500/10 text-xs font-medium text-amber-300 hover:bg-amber-500/20 whitespace-nowrap transition-colors cursor-pointer self-start sm:self-auto"
              >
                <CalendarDays className="w-3.5 h-3.5" />
                {withoutDate === 1 ? '1 compra sin fecha' : `${withoutDate} compras sin fecha`}
              </button>
            )}
          </>
        }
        banner={
          <StablecoinStrip
            stablecoins={stablecoins}
            totalEur={stablecoinsEur}
            isAnonymized={isAnonymized}
            onRefresh={onRefresh}
          />
        }
        priceColumns={[
          {
            id: 'buyPrice',
            label: 'P. compra',
            sortValue: (row) => row.buyPriceEur,
            render: (row) =>
              dualPrice(
                row.buyPriceUsd,
                row.buyPriceEur,
                row.items.some((c) => c.buy_fx_estimated) && (
                  <span
                    className="ml-1 text-amber-400/80 cursor-help"
                    title="Cambio USD/EUR estimado: indica la fecha de compra para usar el real"
                  >
                    ≈
                  </span>
                )
              ),
          },
          {
            id: 'price',
            label: valuationMode === 'net' ? 'P. actual neto' : 'P. actual',
            sortValue: (row) => row.priceEur,
            render: (row) =>
              row.priceEur > 0 ? (
                dualPrice(row.priceUsd, row.priceEur)
              ) : (
                <span className="text-zinc-500">—</span>
              ),
          },
        ]}
        isAnonymized={isAnonymized}
        valuationMode={valuationMode}
        {...tableProps}
      />

      {isDatesOpen && (
        <BuyDatesModal
          cryptos={cryptos}
          isAnonymized={isAnonymized}
          onClose={() => setIsDatesOpen(false)}
          onSaved={onRefresh}
        />
      )}
    </>
  );
};
