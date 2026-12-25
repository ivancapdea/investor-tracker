import React from 'react';
import { Box, Crosshair, ShieldAlert } from 'lucide-react';
import type { SkinInvestment, ValuationMode } from '../../types/investments';
import { AssetTable, type AssetRow } from '../../components/AssetTable';
import { MarketplacesPopover } from '../../components/MarketplacesPopover';
import {
  formatAmount,
  formatMaskedCurrency,
  formatMaskedPrice,
  getEffectiveSkinPrice,
  getFullSkinName,
  getSkinSteamValuationPrice,
  getSkinValuationPrice,
  privacyClass,
} from '../../utils/formatters';

interface SkinsListProps {
  skins: SkinInvestment[];
  initialSearch?: string;
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  onEdit: (skin: SkinInvestment) => void;
  onSell: (skin: SkinInvestment) => void;
  onCreateAlert: (skin: SkinInvestment) => void;
  onDelete: (skin: SkinInvestment) => void;
}

interface SkinRow extends AssetRow<SkinInvestment> {
  csfloatPrice: number | null;
  steamPrice: number | null;
  externalPrices: Record<string, number> | undefined;
}

/** Tipo de artículo cuando no es un arma con desgaste. */
function containerKind(name: string): string | null {
  if (/capsule\b|autograph$/i.test(name)) return 'Cápsula';
  if (/package$/i.test(name)) return 'Paquete';
  if (/case$/i.test(name)) return 'Caja';
  return null;
}

export const SkinsList: React.FC<SkinsListProps> = ({
  skins,
  isAnonymized,
  valuationMode,
  ...tableProps
}) => {
  const mask = privacyClass(isAnonymized);

  const buildRow = (items: SkinInvestment[]): SkinRow => {
    const sum = (pick: (s: SkinInvestment) => number) =>
      items.reduce((total, s) => total + pick(s), 0);
    const quoted = items.find((s) => getEffectiveSkinPrice(s) > 0) ?? items[0];
    const amount = sum((s) => s.amount);
    const floats = items.flatMap((s) => (s.float_value === null ? [] : [s.float_value]));
    const averageFloat = floats.reduce((total, value) => total + value, 0) / floats.length;
    const kind = quoted.wear ? null : containerKind(quoted.market_hash_name);

    const details = [
      quoted.wear ?? kind ?? 'Artículo',
      floats.length > 0 &&
        `${floats.length > 1 ? 'Float medio' : 'Float'} ${formatAmount(averageFloat, 4)}`,
    ];

    return {
      name: quoted.market_hash_name,
      subtitle: details.filter(Boolean).join(' · '),
      avatar: kind ? <Box className="w-4 h-4" /> : <Crosshair className="w-4 h-4" />,
      items,
      amount,
      buyPriceEur: sum((s) => s.amount * s.buy_price_eur) / amount,
      csfloatPrice: items.find((s) => s.precio_csfloat)?.precio_csfloat ?? null,
      steamPrice: items.find((s) => s.precio_steam)?.precio_steam ?? null,
      externalPrices: quoted.external_prices,
      investedEur: sum((s) => s.total_invested_eur),
      valueEur: getSkinValuationPrice(quoted, valuationMode) * amount,
    };
  };

  const marketPrice = (price: number | null, color: string) =>
    price ? (
      <span className={`${color} ${mask}`}>{formatMaskedPrice(price, isAnonymized)}</span>
    ) : (
      <span className="text-zinc-500">—</span>
    );

  const steamTotal = skins.reduce(
    (total, s) => total + getSkinSteamValuationPrice(s, valuationMode) * s.amount,
    0
  );

  return (
    <div className="space-y-5">
      <AssetTable
        accent="purple"
        icon={Crosshair}
        title="Cartera CS Skins"
        items={skins}
        buildRow={buildRow}
        groupKey={getFullSkinName}
        matches={(s, term) => getFullSkinName(s).toLowerCase().includes(term)}
        searchPlaceholder="Buscar por nombre o desgaste..."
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

      {skins.some((s) => getEffectiveSkinPrice(s) === 0) && (
        <div className="flex items-center gap-2 p-3 rounded-lg bg-amber-950/20 border border-amber-800/40 text-amber-300 text-xs">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>
            Algunos artículos no tienen cotización en ningún mercado ahora mismo: se valoran a{' '}
            {formatMaskedCurrency(0, false)} hasta la próxima actualización.
          </span>
        </div>
      )}
    </div>
  );
};
