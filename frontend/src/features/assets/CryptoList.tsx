import React from 'react';
import { Coins } from 'lucide-react';
import type { CryptoInvestment, ValuationMode } from '../../types/investments';
import { AssetTable, type AssetRow } from '../../components/AssetTable';
import { formatMaskedPrice, getCryptoValuationPrice, privacyClass } from '../../utils/formatters';

interface CryptoListProps {
  cryptos: CryptoInvestment[];
  initialSearch?: string;
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  onEdit: (crypto: CryptoInvestment) => void;
  onSell: (crypto: CryptoInvestment) => void;
  onDelete: (crypto: CryptoInvestment) => void;
}

interface CryptoRow extends AssetRow<CryptoInvestment> {
  buyPriceUsd: number;
  priceUsd: number;
  priceEur: number;
}

export const CryptoList: React.FC<CryptoListProps> = ({
  cryptos,
  isAnonymized,
  valuationMode,
  ...tableProps
}) => {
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
      valueEur: priceEur * amount,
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
                  title="Cambio USD/EUR estimado: edita la posición e indica la fecha de compra para usar el real"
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
          render: (row) => dualPrice(row.priceUsd, row.priceEur),
        },
      ]}
      isAnonymized={isAnonymized}
      valuationMode={valuationMode}
      {...tableProps}
    />
  );
};
