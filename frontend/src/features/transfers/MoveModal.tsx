import React, { useState } from 'react';
import { ArrowLeftRight, Loader2, MapPin } from 'lucide-react';
import { FormMessage } from '../../components/FormMessage';
import { Modal } from '../../components/Modal';
import { createTransfer, getErrorMessage } from '../../services/api';
import { formatMaskedAmount, formatMaskedCurrency, todayIso, toInputValue } from '../../utils/formatters';
import { feeOf, placeName, readMove, type MovableCoin } from './places';
import { PlaceField } from './PlaceField';
import { usePlaceField } from './usePlaceField';

const EVERY = '*';
const idOf = (coin: MovableCoin) => `${coin.type}:${coin.key}`;

export interface MoveStart {
  /** asset_key de la moneda; sin ella, se elige en la ventana. */
  key?: string;
  /** undefined: de donde más haya. */
  from?: string | null;
}

interface MoveModalProps {
  coins: MovableCoin[];
  known: string[];
  start: MoveStart;
  isAnonymized: boolean;
  onClose: () => void;
  onChanged: () => Promise<void>;
}

/** Mover monedas entre cuentas propias o, si no consta, indicar dónde están. */
export function MoveModal({ coins, known, start, isAnonymized, onClose, onChanged }: MoveModalProps) {
  // Lo que había al abrirla: la cartera se recarga cada poco y no debe cambiar lo que se está rellenando
  const [all] = useState(coins);
  // Al ubicarlas todas no se rellena ninguna cantidad: las de ahora, que si falla una no se repiten las ya guardadas
  const unplaced = coins.filter((coin) => coin.places.some((p) => p.place === null));
  const candidates = start.from === undefined ? all : all.filter((coin) => coin.places.some((p) => p.place === start.from));
  const [coinId, setCoinId] = useState(() => {
    if (!start.key && start.from === null && unplaced.length > 1) return EVERY;
    return idOf(all.find((coin) => coin.key === start.key) ?? candidates[0] ?? all[0]);
  });
  const [fromChoice, setFromChoice] = useState<string | null | undefined>(start.from);
  const isEvery = coinId === EVERY;
  const coin = all.find((c) => idOf(c) === coinId) ?? unplaced[0] ?? all[0];
  const from = coin.places.find((p) => p.place === fromChoice) ?? coin.places[0];
  const isPlacing = isEvery || from.place === null;

  const destination = usePlaceField(known.filter((name) => isPlacing || name !== from.place), '');
  const [sentText, setSentText] = useState('');
  const [receivedText, setReceivedText] = useState('');
  const [day, setDay] = useState(todayIso);
  const [isBusy, setIsBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const fee = isPlacing ? null : feeOf(sentText, receivedText);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    const found = isEvery
      ? destination.place
        ? { destination: destination.place }
        : { error: 'Escribe el nombre del lugar.' }
      : readMove({ from, sentText, receivedText, destination: destination.place, isAnonymized });
    if ('error' in found) return setErrorMessage(found.error);

    const moves = isEvery
      ? unplaced.map((c) => {
          const amount = c.places.find((p) => p.place === null)!.amount;
          return { coin: c, sent: amount, received: amount };
        })
      : [{ coin, sent: (found as { sent: number }).sent, received: (found as { received: number }).received }];
    setIsBusy(true);
    try {
      for (const move of moves) {
        await createTransfer({
          asset_type: move.coin.type,
          asset_key: move.coin.key,
          sent: move.sent,
          received: move.received,
          origin: isPlacing ? null : from.place,
          destination: found.destination,
          day: day || null,
        });
      }
      await onChanged();
      onClose();
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo guardar.'));
      await onChanged(); // puede fallar porque lo que muestra la página es antiguo
    } finally {
      setIsBusy(false);
    }
  };

  const privateField = isAnonymized ? 'field-private' : '';
  return (
    <Modal
      title={isPlacing ? 'Indicar dónde está' : 'Mover de cuenta'}
      subtitle={isPlacing ? 'No cambia ninguna cifra' : 'Entre tus cuentas: no es una venta ni una retirada'}
      icon={isPlacing ? MapPin : ArrowLeftRight}
      isBusy={isBusy}
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="p-6 space-y-4 overflow-y-auto">
        {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="move-coin" className="field-label">
              Moneda
            </label>
            <select
              id="move-coin"
              className="field cursor-pointer"
              value={coinId}
              onChange={(e) => {
                setCoinId(e.target.value);
                setSentText('');
                setReceivedText('');
              }}
            >
              {unplaced.length > 1 && <option value={EVERY}>Todas las que están sin ubicar ({unplaced.length})</option>}
              {all.map((c) => (
                <option key={idOf(c)} value={idOf(c)}>
                  {c.symbol}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="move-day" className="field-label">
              Fecha
            </label>
            <input
              id="move-day"
              type="date"
              max={todayIso()}
              value={day}
              onChange={(e) => setDay(e.target.value)}
              className="field cursor-pointer"
            />
          </div>
          {!isEvery && (
            <div>
              <label htmlFor="move-from" className="field-label">
                Desde
              </label>
              <select
                id="move-from"
                className="field cursor-pointer"
                value={from.place ?? ''}
                onChange={(e) => setFromChoice(e.target.value || null)}
              >
                {coin.places.map(({ place, amount }) => (
                  <option key={place} value={place ?? ''}>
                    {placeName(place)} · {formatMaskedAmount(amount, isAnonymized, 6)}
                  </option>
                ))}
              </select>
            </div>
          )}
          <PlaceField id="move-to" label={isPlacing ? 'Está en' : 'Hasta'} {...destination.fields} />
        </div>

        {!isEvery && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <div className="flex items-center justify-between">
                <label htmlFor="move-sent" className="field-label">
                  {isPlacing ? 'Cantidad' : 'Ha salido'}
                </label>
                <button
                  type="button"
                  onClick={() => setSentText(toInputValue(from.amount))}
                  className="mb-1.5 text-xs text-emerald-400 hover:underline cursor-pointer"
                >
                  Todo
                </button>
              </div>
              <input
                id="move-sent"
                data-autofocus
                type="text"
                inputMode="decimal"
                placeholder="0"
                value={sentText}
                onChange={(e) => setSentText(e.target.value)}
                className={`field ${privateField}`}
              />
            </div>
            {!isPlacing && (
              <div>
                <label htmlFor="move-received" className="field-label">
                  Ha llegado
                </label>
                <input
                  id="move-received"
                  type="text"
                  inputMode="decimal"
                  placeholder="0"
                  value={receivedText}
                  onChange={(e) => setReceivedText(e.target.value)}
                  className={`field ${privateField}`}
                />
              </div>
            )}
          </div>
        )}

        {fee !== null && (
          <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            {fee > 0
              ? `Comisión: ${formatMaskedAmount(fee, isAnonymized)} ${coin.symbol}${
                  coin.priceEur > 0 ? ` (${formatMaskedCurrency(fee * coin.priceEur, isAnonymized)})` : ''
                }. Se resta de tu cartera${coin.type === 'crypto' ? ' y baja tu PnL' : ''}.`
              : 'Sin comisión.'}
          </p>
        )}

        <div className="pt-3 border-t border-zinc-800 flex items-center justify-end gap-3">
          <button type="button" onClick={onClose} disabled={isBusy} className="btn-secondary">
            Cancelar
          </button>
          <button type="submit" disabled={isBusy} className="btn-primary">
            {isBusy && <Loader2 className="w-4 h-4 animate-spin" />}
            {isBusy ? 'Guardando...' : isPlacing ? 'Guardar' : 'Mover'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
