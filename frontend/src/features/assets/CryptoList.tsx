import React, { useState } from 'react';
import { ArrowLeftRight, CalendarDays, Coins, History, MapPin } from 'lucide-react';
import type {
  Asset,
  CryptoInvestment,
  Place,
  StablecoinBalance,
  Totals,
  TrashedPurchase,
} from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import { AssetTable, type AssetLabel } from '../../components/AssetTable';
import {
  formatMaskedAmount,
  formatMaskedCurrency,
  formatMaskedPrice,
  lacksBuyDate,
  privacyClass,
} from '../../utils/formatters';
import { MoveModal, type MoveStart } from '../transfers/MoveModal';
import { PlaceBar, PlaceDot } from '../transfers/PlaceBar';
import { placeName, type MovableCoin } from '../transfers/places';
import { TransfersModal } from '../transfers/TransfersModal';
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
  /** Dónde está cada moneda, también las estables. */
  coins: MovableCoin[];
  places: Place[];
  knownPlaces: string[];
  trash: TrashedPurchase[];
  isAnonymized: boolean;
  valuationMode: ValuationMode;
  onOpen: (crypto: CryptoInvestment) => void;
  onEdit: (crypto: CryptoInvestment) => void;
  /** place: de dónde sale, si se vende desde un lugar. */
  onSell: (crypto: CryptoInvestment, place?: string | null) => void;
  onCreateAlert: (crypto: CryptoInvestment) => void;
  onDelete: (crypto: CryptoInvestment) => void;
  onRefresh: () => Promise<void>;
}

/** Lo que hay de una moneda en un lugar, como si fuera una compra. */
interface PlacedCrypto extends CryptoInvestment {
  place: string | null;
}
const isPlaced = (item: CryptoInvestment): item is PlacedCrypto => 'place' in item;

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
  coins,
  places,
  knownPlaces,
  trash,
  isAnonymized,
  valuationMode,
  onSell,
  onRefresh,
  ...tableProps
}) => {
  const [isDatesOpen, setIsDatesOpen] = useState(false);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [moving, setMoving] = useState<MoveStart | null>(null);
  const withoutDate = cryptos.filter(lacksBuyDate).length;
  const mask = privacyClass(isAnonymized);

  const placesOf = (key: string) => coins.find((c) => c.type === 'crypto' && c.key === key)?.places ?? [];

  const itemsIn = ({ name, coins: here }: Place): PlacedCrypto[] =>
    here.flatMap((part) => {
      const first = cryptos.find((c) => c.asset_key === part.asset_key);
      const asset = tableProps.assets.find((a) => a.asset_key === part.asset_key);
      if (!first || !asset) return [];
      return [
        {
          ...first,
          id: `${part.asset_key}@${placeName(name)}`,
          place: name,
          amount: part.amount,
          total_invested_eur: part.total_invested_eur,
          buy_price: asset.buy_price_usd ?? first.buy_price,
          buy_price_eur: asset.buy_price_eur,
          gross: { ...first.gross, ...part.gross },
          net: { ...first.net, ...part.net },
        },
      ];
    });

  const subtitleOf = (items: CryptoInvestment[], asset: Asset | null) => {
    const [first] = items;
    if (isPlaced(first)) {
      const all = placesOf(first.asset_key);
      if (all.length < 2) return first.place === null ? first.coin_id : 'Todo aquí';
      const total = tableProps.assets.find((a) => a.asset_key === first.asset_key)?.amount;
      return (
        <span className={mask}>de {formatMaskedAmount(total, isAnonymized, 6)} en total</span>
      );
    }
    if (asset && knownPlaces.length > 0) {
      return <PlaceBar places={placesOf(asset.asset_key)} known={knownPlaces} isAnonymized={isAnonymized} />;
    }
    return items.length > 1 ? 'Precio medio ponderado' : first.coin_id;
  };

  const describe = (items: CryptoInvestment[], asset: Asset | null): CryptoLabel => {
    const [first] = items;
    const name = first.symbol.trim().toUpperCase();
    const figures = (asset ?? first)[valuationMode];
    return {
      name,
      subtitle: subtitleOf(items, asset),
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
        onSell={(c) => onSell(c, isPlaced(c) ? c.place : undefined)}
        onMove={(c) => setMoving({ key: c.asset_key, from: isPlaced(c) ? c.place : undefined })}
        viewAction={
          <button
            type="button"
            onClick={() => setIsHistoryOpen(true)}
            aria-label="Traspasos entre tus cuentas"
            title="Traspasos entre tus cuentas"
            className="p-2 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors cursor-pointer"
          >
            <History className="w-4 h-4" />
          </button>
        }
        places={places.map((place) => ({
          key: placeName(place.name),
          items: itemsIn(place),
          purchaseOf: (item) => {
            const lots = cryptos.filter((c) => c.asset_key === item.asset_key);
            return lots.length === 1 ? { ...lots[0], place: place.name } : null;
          },
          header: (
            <PlaceHeader
              place={place}
              known={knownPlaces}
              valueEur={place[valuationMode].value_eur}
              isAnonymized={isAnonymized}
              onMove={() => setMoving({ from: place.name })}
            />
          ),
        }))}
      />

      {isHistoryOpen && (
        <TransfersModal
          isAnonymized={isAnonymized}
          onClose={() => setIsHistoryOpen(false)}
          onChanged={onRefresh}
        />
      )}
      {moving && coins.length > 0 && (
        <MoveModal
          coins={coins}
          known={knownPlaces}
          start={moving}
          isAnonymized={isAnonymized}
          onClose={() => setMoving(null)}
          onChanged={onRefresh}
        />
      )}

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

interface PlaceHeaderProps {
  place: Place;
  known: string[];
  valueEur: number;
  isAnonymized: boolean;
  onMove: () => void;
}

/** Título de un lugar: cuánto suma, las monedas estables que incluye y el botón para mover desde allí. */
function PlaceHeader({ place, known, valueEur, isAnonymized, onMove }: PlaceHeaderProps) {
  const mask = privacyClass(isAnonymized);
  const isUnplaced = place.name === null;
  const Icon = isUnplaced ? MapPin : ArrowLeftRight;
  const stable = place.stablecoins.map((c) => `${formatMaskedAmount(c.amount, isAnonymized, 2)} ${c.symbol}`);
  return (
    // En el móvil la tabla se desplaza: el título se queda a la vista, con su botón al lado
    <div className="sticky left-4 inline-flex lg:flex items-center gap-2 text-xs">
      <PlaceDot place={place.name} known={known} />
      <span className="font-bold text-zinc-100">{placeName(place.name)}</span>
      <span className={`text-zinc-300 ${mask}`}>{formatMaskedCurrency(valueEur, isAnonymized)}</span>
      {stable.length > 0 && (
        <span className={`text-zinc-500 ${mask}`}>incluye {stable.join(' y ')}</span>
      )}
      <button
        type="button"
        onClick={onMove}
        aria-label={isUnplaced ? undefined : `Mover desde ${place.name}`}
        className="ml-auto inline-flex items-center gap-1.5 px-2 py-1 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors cursor-pointer"
      >
        <Icon className="w-3.5 h-3.5" />
        {isUnplaced ? 'Indicar dónde está' : 'Mover'}
      </button>
    </div>
  );
}
