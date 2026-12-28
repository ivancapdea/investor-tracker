import React from 'react';
import { Box, Crosshair } from 'lucide-react';
import type { SkinInvestment, TrashedPurchase } from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import { AssetTable, type AssetRow } from '../../components/AssetTable';
import { MarketplacesPopover } from '../../components/MarketplacesPopover';
import {
  formatMaskedCurrency,
  formatMaskedPrice,
  getEffectiveSkinPrice,
  getFullSkinName,
  getSkinSteamValue,
  getSkinValue,
  privacyClass,
} from '../../utils/formatters';
import { TrashButton } from '../trash/TrashButton';
import { containerKind, describeSkins } from './assetDetail';

interface SkinsListProps {
  skins: SkinInvestment[];
  trash: TrashedPurchase[];
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  onOpen: (skin: SkinInvestment) => void;
  onEdit: (skin: SkinInvestment) => void;
  onSell: (skin: SkinInvestment) => void;
  onCreateAlert: (skin: SkinInvestment) => void;
  onDelete: (skin: SkinInvestment) => void;
  onRefresh: () => Promise<void>;
}

interface SkinRow extends AssetRow<SkinInvestment> {
  csfloatPrice: number | null;
  steamPrice: number | null;
  externalPrices: Record<string, number> | undefined;
}

export const SkinsList: React.FC<SkinsListProps> = ({
  skins,
  trash,
  isAnonymized,
  valuationMode,
  onRefresh,
  ...tableProps
}) => {
  const mask = privacyClass(isAnonymized);

  const buildRow = (items: SkinInvestment[]): SkinRow => {
    const sum = (pick: (s: SkinInvestment) => number) =>
      items.reduce((total, s) => total + pick(s), 0);
    const quoted = items.find((s) => getEffectiveSkinPrice(s) > 0) ?? items[0];
    const amount = sum((s) => s.amount);
    const kind = quoted.wear ? null : containerKind(quoted.market_hash_name);

    return {
      name: quoted.market_hash_name,
      subtitle: describeSkins(items),
      avatar: kind ? <Box className="w-4 h-4" /> : <Crosshair className="w-4 h-4" />,
      items,
      amount,
      buyPriceEur: sum((s) => s.amount * s.buy_price_eur) / amount,
      csfloatPrice: items.find((s) => s.precio_csfloat)?.precio_csfloat ?? null,
      steamPrice: items.find((s) => s.precio_steam)?.precio_steam ?? null,
      externalPrices: quoted.external_prices,
      investedEur: sum((s) => s.total_invested_eur),
      // Un lote aún sin cotización suma su coste, igual que en los totales
      valueEur:
        getEffectiveSkinPrice(quoted) > 0 ? sum((s) => getSkinValue(s, valuationMode)) : 0,
    };
  };

  const marketPrice = (price: number | null, color: string) =>
    price ? (
      <span className={`${color} ${mask}`}>{formatMaskedPrice(price, isAnonymized)}</span>
    ) : (
      <span className="text-zinc-500">—</span>
    );

  const steamTotal = skins.reduce((total, s) => total + getSkinSteamValue(s, valuationMode), 0);

  return (
    <AssetTable
      accent="purple"
      icon={Crosshair}
      title="Cartera CS Skins"
      items={skins}
      buildRow={buildRow}
      groupKey={getFullSkinName}
      matches={(s, term) => getFullSkinName(s).toLowerCase().includes(term)}
      searchPlaceholder="Buscar por nombre o desgaste..."
      actions={
        trash.length > 0 && (
          <TrashButton trash={trash} isAnonymized={isAnonymized} onChanged={onRefresh} />
        )
      }
      extraSummary={
        <>
          • Ref. Steam:{' '}
          <span className={`font-medium text-sky-300/90 ${mask}`}>
            {formatMaskedCurrency(steamTotal, isAnonymized)}
          </span>{' '}
        </>
      }
      priceColumns={[
        {
          id: 'buyPrice',
          label: 'P. compra',
          sortValue: (row) => row.buyPriceEur,
          render: (row) => (
            <span className={mask}>{formatMaskedPrice(row.buyPriceEur, isAnonymized)}</span>
          ),
        },
        {
          id: 'csfloat',
          label: 'P. CSFloat',
          sortValue: (row) => row.csfloatPrice,
          render: (row) => (
            <div className="inline-flex items-center gap-1.5">
              {marketPrice(row.csfloatPrice, 'text-purple-300')}
              {/* Ancho fijo para que los precios queden alineados entre filas */}
              <span className="inline-flex justify-end w-12">
                <MarketplacesPopover
                  externalPrices={row.externalPrices}
                  csfloatPrice={row.csfloatPrice}
                  isAnonymized={isAnonymized}
                />
              </span>
            </div>
          ),
        },
        {
          id: 'steam',
          label: 'P. Steam',
          sortValue: (row) => row.steamPrice,
          render: (row) => marketPrice(row.steamPrice, 'text-sky-300'),
        },
      ]}
      isAnonymized={isAnonymized}
      valuationMode={valuationMode}
      {...tableProps}
    />
  );
};
