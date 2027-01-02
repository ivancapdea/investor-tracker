import { formatMaskedAmount, privacyClass } from '../../utils/formatters';
import { placeColor, placeName, type PlacedAmount } from './places';

export const PlaceDot = ({ place, known }: { place: string | null; known: string[] }) => (
  <span
    aria-hidden="true"
    className="inline-block w-2 h-2 rounded-full shrink-0"
    style={{ background: placeColor(place, known) }}
  />
);

interface PlaceBarProps {
  places: PlacedAmount[];
  known: string[];
  isAnonymized: boolean;
}

/** Dónde está una moneda. Si está repartida, cuánto hay en cada sitio y una barra con la proporción. */
export function PlaceBar({ places, known, isAnonymized }: PlaceBarProps) {
  const isSplit = places.length > 1;
  const total = places.reduce((sum, { amount }) => sum + amount, 0);
  return (
    <span className="block pt-0.5 text-zinc-400">
      <span className="flex flex-wrap gap-x-2">
        {places.map(({ place, amount }) => (
          <span key={place} className="inline-flex items-center gap-1">
            <PlaceDot place={place} known={known} />
            {placeName(place)}
            {isSplit && (
              <span className={`text-zinc-300 ${privacyClass(isAnonymized)}`}>{formatMaskedAmount(amount, isAnonymized)}</span>
            )}
          </span>
        ))}
      </span>
      {/* Sin cifras, la proporción seguiría diciendo cómo está repartido */}
      {isSplit && !isAnonymized && (
        <span aria-hidden="true" className="mt-1 flex gap-0.5 h-1 w-44 rounded-full overflow-hidden">
          {places.map(({ place, amount }) => (
            <span key={place} style={{ width: `${(amount / total) * 100}%`, background: placeColor(place, known) }} />
          ))}
        </span>
      )}
    </span>
  );
}
