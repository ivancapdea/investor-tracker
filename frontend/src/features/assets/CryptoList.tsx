import React, { useState } from 'react';
import { CalendarDays, Coins } from 'lucide-react';
import type { CryptoInvestment, StablecoinBalance, TrashedPurchase } from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import { AssetTable, type AssetRow } from '../../components/AssetTable';
import {
  formatMaskedPrice,
  getCryptoValuationPrice,
  getCryptoValue,
  lacksBuyDate,
  privacyClass,
} from '../../utils/formatters';
import { TrashButton } from '../trash/TrashButton';
import { BuyDatesModal } from './BuyDatesModal';
import { StablecoinStrip } from './StablecoinStrip';

interface CryptoListProps {
  cryptos: CryptoInvestment[];
  stablecoins: StablecoinBalance[];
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

interface CryptoRow extends AssetRow<CryptoInvestment> {
  buyPriceUsd: number;
  priceUsd: number;
  priceEur: number;
}

export const CryptoList: React.FC<CryptoListProps> = ({
  cryptos,
  stablecoins,
  trash,
  isAnonymized,
  valuationMode,
  onRefresh,
  ...tableProps
}) => {
  const [isDatesOpen, setIsDatesOpen] = useState(false);
  const withoutDate = cryptos.filter(lacksBuyDate).length;

  const buildRow = (items: CryptoInvestment[]): CryptoRow => {
    const sum = (pick: (c: CryptoInvestment) => number) =>
      items.reduce((total, c) => total + pick(c), 0);
    const quoted = items.find((c) => c.current_price_eur > 0) ?? items[0];
    const amount = sum((c) => c.amount);
    const priceEur = getCryptoValuationPrice(quoted.current_price_eur, valuationMode);

    return {
      name: quoted.symbol.trim().toUpperCase(),
      subtitle: items.length > 1 ? 'Precio medio ponderado' : quoted.coin_id,
      avatar: quoted.symbol.trim().toUpperCase().slice(0, 3),
      items,
      amount,
      buyPriceUsd: sum((c) => c.amount * c.buy_price) / amount,
      buyPriceEur: sum((c) => c.amount * c.buy_price_eur) / amount,
      priceUsd: getCryptoValuationPrice(quoted.current_price_usd, valuationMode),
      priceEur,
      investedEur: sum((c) => c.total_invested_eur),
      // Un lote aún sin cotización suma su coste, igual que en los totales
      valueEur: priceEur > 0 ? sum((c) => getCryptoValue(c, valuationMode)) : 0,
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
        buildRow={buildRow}
        groupKey={(c) => c.symbol.trim().toUpperCase()}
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
