import React, { useState } from 'react';
import {
  Loader2,
  Edit3,
  DollarSign,
  Coins,
  Crosshair,
} from 'lucide-react';
import { FormMessage } from './FormMessage';
import { Modal } from './Modal';
import { getErrorMessage, updateInversion } from '../services/api';
import { explainNumber, formatMaskedPrice, parseNumber, parseOptionalNumber, parseUnits, todayIso, toInputValue } from '../utils/formatters';
import { saveConfirmingSales } from '../utils/salesChange';
import { useDelayedClose } from '../utils/useDelayedClose';
import type { EditarInversion } from '../types/api';

export interface EditableItem {
  id: string;
  version: string;
  tipo: 'crypto' | 'skin';
  symbol?: string;
  coin_id?: string;
  market_hash_name?: string;
  wear?: string | null;
  float_value?: number | null;
  amount: number;
  buy_price: number; // USD para crypto, EUR para skins
  buy_price_eur: number;
  paid_price_eur?: number | null;
  buy_fx_estimated?: boolean;
  buy_date: string | null;
  fee_eur: number;
  /** Pagada con dinero nuevo. Solo en criptomonedas. */
  new_money?: boolean;
}

interface EditInvestmentModalProps {
  onClose: () => void;
  onReload: () => void;
  item: EditableItem;
  isAnonymized: boolean;
}

const CS_WEARS = [
  { value: 'Factory New', label: 'Factory New (FN)' },
  { value: 'Minimal Wear', label: 'Minimal Wear (MW)' },
  { value: 'Field-Tested', label: 'Field-Tested (FT)' },
  { value: 'Well-Worn', label: 'Well-Worn (WW)' },
  { value: 'Battle-Scarred', label: 'Battle-Scarred (BS)' },
  { value: '', label: 'Sin desgaste (Cápsulas, Cajas, Stickers)' },
];

export const EditInvestmentModal: React.FC<EditInvestmentModalProps> = ({
  onClose,
  onReload,
  item,
  isAnonymized,
}) => {
  // El componente se monta de nuevo para cada posición, así que basta con los valores iniciales
  // Estados para Crypto
  const [symbol, setSymbol] = useState(item.symbol || '');
  const [coinId, setCoinId] = useState(item.coin_id || '');
  const [cryptoAmount, setCryptoAmount] = useState(toInputValue(item.amount));
  const [cryptoBuyPriceUsd, setCryptoBuyPriceUsd] = useState(toInputValue(item.buy_price));

  // Estados para Skin
  const [marketHashName, setMarketHashName] = useState(item.market_hash_name || '');
  const [wear, setWear] = useState(item.wear || '');
  const [floatValue, setFloatValue] = useState(toInputValue(item.float_value));
  const [skinAmount, setSkinAmount] = useState(toInputValue(item.amount));
  const [skinBuyPriceEur, setSkinBuyPriceEur] = useState(toInputValue(item.buy_price));

  // Comunes
  const [buyDate, setBuyDate] = useState(item.buy_date || '');
  const [feeEur, setFeeEur] = useState(item.fee_eur ? toInputValue(item.fee_eur) : '');

  const [isNewMoney, setIsNewMoney] = useState(item.new_money ?? false);

  const privateField = isAnonymized ? 'field-private' : '';

  // Estados de control
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const delayedClose = useDelayedClose();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    const fee = parseOptionalNumber(feeEur);
    if (isNaN(fee) || fee < 0) {
      setErrorMessage(explainNumber(feeEur) ?? 'La comisión debe ser 0 o superior.');
      return;
    }
    const common = { buy_date: buyDate || null, fee_eur: fee };

    if (item.tipo === 'crypto') {
      const amountNum = parseNumber(cryptoAmount);
      if (isNaN(amountNum) || amountNum <= 0) {
        setErrorMessage(explainNumber(cryptoAmount) ?? 'La cantidad debe ser mayor que 0.');
        return;
      }
      const buyPriceNum = parseNumber(cryptoBuyPriceUsd);
      if (isNaN(buyPriceNum) || buyPriceNum < 0) {
        setErrorMessage(explainNumber(cryptoBuyPriceUsd) ?? 'El precio de compra unitario en USD debe ser 0 o superior.');
        return;
      }
      if (!symbol.trim()) {
        setErrorMessage('El símbolo de la moneda no puede estar vacío.');
        return;
      }

      const payload: EditarInversion = {
        version: item.version,
        amount: amountNum,
        buy_price: buyPriceNum,
        symbol: symbol.trim().toUpperCase(),
        coin_id: coinId.trim().toLowerCase() || undefined,
        new_money: isNewMoney,
        ...common,
      };

      await sendUpdate(payload);
    } else {
      const amountNum = parseUnits(skinAmount);
      if (isNaN(amountNum) || amountNum <= 0) {
        setErrorMessage(explainNumber(skinAmount) ?? 'La cantidad debe ser un número entero, 1 como mínimo.');
        return;
      }
      const buyPriceNum = parseNumber(skinBuyPriceEur);
      if (isNaN(buyPriceNum) || buyPriceNum < 0) {
        setErrorMessage(explainNumber(skinBuyPriceEur) ?? 'El precio de compra unitario en EUR debe ser 0 o superior.');
        return;
      }
      if (!marketHashName.trim()) {
        setErrorMessage('El nombre del item de Steam no puede estar vacío.');
        return;
      }

      let parsedFloat: number | null = null;
      if (floatValue.trim()) {
        const f = parseNumber(floatValue);
        if (isNaN(f) || f < 0 || f > 1) {
          setErrorMessage(explainNumber(floatValue) ?? 'El float debe estar entre 0 y 1.');
          return;
        }
        parsedFloat = f;
      }

      const payload: EditarInversion = {
        version: item.version,
        amount: amountNum,
        buy_price: buyPriceNum,
        market_hash_name: marketHashName.trim(),
        wear: wear.trim() || null,
        float_value: parsedFloat,
        ...common,
      };

      await sendUpdate(payload);
    }
  };

  const sendUpdate = async (payload: EditarInversion) => {
    setIsSubmitting(true);
    try {
      const res = await saveConfirmingSales(
        (confirmed) =>
          updateInversion(item.tipo, item.id, { ...payload, confirm_sales_change: confirmed }),
        isAnonymized
      );
      if (!res) return;
      setSuccessMessage(res.message || 'Posición actualizada correctamente.');
      onReload();
      delayedClose.schedule(onClose, res.warning);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo actualizar la posición.'));
      onReload(); // puede fallar porque lo que muestra la página es antiguo
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      title={`Editar posición (${item.tipo === 'crypto' ? 'Criptomoneda' : 'CS Skin'})`}
      subtitle="Corrige la cantidad, el coste o los datos del activo"
      icon={Edit3}
      isBusy={isSubmitting}
      onClose={onClose}
    >
      {/* Formulario */}
      <form onSubmit={handleSubmit} className="flex-1 overflow-y-auto p-6 space-y-4">
        {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}

        {successMessage && <FormMessage kind="success">{successMessage}</FormMessage>}

        {item.tipo === 'crypto' ? (
          <>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="edit-symbol" className="field-label">
                  Símbolo
                </label>
                <div className="relative">
                  <Coins className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
                  <input
                    id="edit-symbol"
                    type="text"
                    value={symbol}
                    onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                    placeholder="BTC, ETH..."
                    required
                    className="field pl-9"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="edit-coin-id" className="field-label">
                  ID de CoinGecko
                </label>
                <input
                  id="edit-coin-id"
                  type="text"
                  value={coinId}
                  onChange={(e) => setCoinId(e.target.value.toLowerCase())}
                  placeholder="bitcoin, ethereum..."
                  className="field"
                />
              </div>
            </div>

            <div>
              <label htmlFor="edit-amount" className="field-label">
                Cantidad
              </label>
              <input
                id="edit-amount"
                data-autofocus={!isAnonymized || undefined}
                type="text"
                value={cryptoAmount}
                onChange={(e) => setCryptoAmount(e.target.value)}
                placeholder="0,05"
                required
                className={`field ${privateField}`}
              />
            </div>

            <div>
              <label htmlFor="edit-price" className="field-label">
                Precio de compra por unidad ($)
              </label>
              <div className="relative">
                <DollarSign className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
                <input
                  id="edit-price"
                  type="text"
                  value={cryptoBuyPriceUsd}
                  onChange={(e) => setCryptoBuyPriceUsd(e.target.value)}
                  placeholder="65000,00"
                  required
                  className={`field pl-9 ${privateField}`}
                />
              </div>
              {item.paid_price_eur != null && cryptoBuyPriceUsd === toInputValue(item.buy_price) ? (
                <p className="mt-1 text-2xs text-zinc-400">
                  Compra hecha en euros: {formatMaskedPrice(item.paid_price_eur, isAnonymized)} por unidad, aunque cambies la fecha.
                </p>
              ) : buyDate && (buyDate !== item.buy_date || item.buy_fx_estimated) ? (
                <p className="mt-1 text-2xs text-zinc-400">
                  El coste en euros se calculará con el cambio USD/EUR de la fecha de compra.
                </p>
              ) : (
                <p className="mt-1 text-2xs text-zinc-400">
                  Coste guardado: {formatMaskedPrice(item.buy_price_eur, isAnonymized)} por unidad
                  {item.buy_fx_estimated && ' (cambio estimado: indica la fecha de compra para usar el real)'}
                </p>
              )}
            </div>
          </>
        ) : (
          <>
            <div>
              <label htmlFor="edit-name" className="field-label">
                Nombre de mercado en Steam
              </label>
              <div className="relative">
                <Crosshair className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
                <input
                  id="edit-name"
                  type="text"
                  value={marketHashName}
                  onChange={(e) => setMarketHashName(e.target.value)}
                  placeholder="AK-47 | Redline"
                  required
                  className="field pl-9"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="edit-wear" className="field-label">
                  Desgaste
                </label>
                <select
                  id="edit-wear"
                  value={wear}
                  onChange={(e) => setWear(e.target.value)}
                  className="field"
                >
                  {CS_WEARS.map((w) => (
                    <option key={w.label} value={w.value}>
                      {w.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="edit-float" className="field-label">
                  Float (opcional)
                </label>
                <input
                  id="edit-float"
                  type="text"
                  value={floatValue}
                  onChange={(e) => setFloatValue(e.target.value)}
                  placeholder="0,1852"
                  className="field"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="edit-units" className="field-label">
                  Cantidad
                </label>
                <input
                  id="edit-units"
                  data-autofocus={!isAnonymized || undefined}
                  type="number"
                  min="1"
                  step="1"
                  value={skinAmount}
                  onChange={(e) => setSkinAmount(e.target.value)}
                  required
                  className={`field ${privateField}`}
                />
              </div>

              <div>
                <label htmlFor="edit-skin-price" className="field-label">
                  Precio de compra por unidad (€)
                </label>
                <input
                  id="edit-skin-price"
                  type="text"
                  value={skinBuyPriceEur}
                  onChange={(e) => setSkinBuyPriceEur(e.target.value)}
                  placeholder="14,50"
                  required
                  className={`field ${privateField}`}
                />
              </div>
            </div>
          </>
        )}

        {/* Fecha y comisión de compra */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="edit-date" className="field-label">
              Fecha de compra
            </label>
            <input
              id="edit-date"
              type="date"
              max={todayIso()}
              value={buyDate}
              onChange={(e) => setBuyDate(e.target.value)}
              className="field"
            />
          </div>
          <div>
            <label htmlFor="edit-fee" className="field-label">
              Comisión total (€)
            </label>
            <input
              id="edit-fee"
              type="text"
              inputMode="decimal"
              value={feeEur}
              onChange={(e) => setFeeEur(e.target.value)}
              placeholder="0,00"
              className={`field ${privateField}`}
            />
          </div>
        </div>

        {item.tipo === 'crypto' && (
          <div className="flex items-start gap-2">
            <input
              id="edit-new-money"
              type="checkbox"
              checked={isNewMoney}
              onChange={(e) => setIsNewMoney(e.target.checked)}
              className="mt-0.5 accent-emerald-500 cursor-pointer"
            />
            <label htmlFor="edit-new-money" className="cursor-pointer">
              <span className="block text-xs font-medium text-zinc-300">Pagada con dinero nuevo</span>
              <span className="block text-2xs text-zinc-400">
                Su coste cuenta como aportación. Si ya apuntaste ese ingreso en Aportaciones, déjala sin marcar.
              </span>
            </label>
          </div>
        )}

        {/* Botones de acción */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-zinc-800">
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            className="btn-secondary"
          >
            Cancelar
          </button>
          <button
            type="submit"
            disabled={isSubmitting || successMessage !== null}
            className="btn-primary"
          >
            {isSubmitting ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Guardando...</span>
              </>
            ) : (
              <span>Guardar cambios</span>
            )}
          </button>
        </div>
      </form>
    </Modal>
  );
};
