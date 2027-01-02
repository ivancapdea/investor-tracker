import React, { useState } from 'react';
import {
  Coins,
  Crosshair,
  Loader2,
  Sparkles,
} from 'lucide-react';
import { BalanceFields } from './BalanceFields';
import { ChoiceField } from './ChoiceField';
import { FormMessage } from './FormMessage';
import { Modal } from './Modal';
import { createInversion, getErrorMessage } from '../services/api';
import { explainNumber, formatPrice, parseNumber, parseOptionalNumber, parseUnits, todayIso } from '../utils/formatters';
import { useBalanceChoice } from '../utils/useBalanceChoice';
import { useDelayedClose } from '../utils/useDelayedClose';
import { PlaceField } from '../features/transfers/PlaceField';
import { usePlaceField } from '../features/transfers/usePlaceField';
import type { NuevaInversion, StablecoinBalance } from '../types/api';

/** Activo con el que se abre el formulario, para añadir otra compra. */
export type InvestmentPreset =
  | { tipo: 'crypto'; symbol: string; coinId: string }
  | { tipo: 'skin'; marketHashName: string; wear: string };

interface AddInvestmentModalProps {
  isOpen: boolean;
  preset?: InvestmentPreset;
  onClose: () => void;
  onReload: () => void;
  usdEurRate?: number;
  /** Saldos con los que se puede pagar. */
  stablecoins: StablecoinBalance[];
  /** Lugares en los que ya hay algo, para no volver a escribirlos. */
  knownPlaces: string[];
  isAnonymized: boolean;
}

const PAYMENTS = [
  { value: 'new', label: 'Dinero nuevo', hint: 'Del banco o la tarjeta, si no lo has apuntado ya en Aportaciones' },
  { value: 'balance', label: 'Saldo que ya tenía', hint: 'En el exchange o el monedero' },
] as const;

const COMMON_CRYPTOS: Record<string, { name: string; coin_id: string }> = {
  BTC: { name: 'Bitcoin', coin_id: 'btc' },
  ETH: { name: 'Ethereum', coin_id: 'eth' },
  SOL: { name: 'Solana', coin_id: 'sol' },
  LINK: { name: 'Chainlink', coin_id: 'link' },
  XRP: { name: 'XRP', coin_id: 'xrp' },
  DOT: { name: 'Polkadot', coin_id: 'dot' },
  RUNE: { name: 'THORChain', coin_id: 'rune' },
  HBAR: { name: 'Hedera', coin_id: 'hbar' },
  AVAX: { name: 'Avalanche', coin_id: 'avax' },
  NEAR: { name: 'NEAR Protocol', coin_id: 'near' },
  DAG: { name: 'Constellation', coin_id: 'dag' },
  SONIC: { name: 'Sonic', coin_id: 'sonic' },
};

const CS_WEARS = [
  { value: 'Factory New', label: 'Factory New (FN)' },
  { value: 'Minimal Wear', label: 'Minimal Wear (MW)' },
  { value: 'Field-Tested', label: 'Field-Tested (FT)' },
  { value: 'Well-Worn', label: 'Well-Worn (WW)' },
  { value: 'Battle-Scarred', label: 'Battle-Scarred (BS)' },
  { value: '', label: 'Sin desgaste (Cápsulas, Cajas, Stickers)' },
];

export const AddInvestmentModal: React.FC<AddInvestmentModalProps> = ({
  isOpen,
  preset,
  onClose,
  onReload,
  usdEurRate,
  stablecoins,
  knownPlaces,
  isAnonymized,
}) => {
  const cryptoPreset = preset?.tipo === 'crypto' ? preset : null;
  const skinPreset = preset?.tipo === 'skin' ? preset : null;
  const [assetType, setAssetType] = useState<'crypto' | 'skin'>(preset?.tipo ?? 'crypto');

  // Campos Crypto
  const [symbol, setSymbol] = useState(cryptoPreset?.symbol ?? '');
  const [coinId, setCoinId] = useState(cryptoPreset?.coinId ?? '');
  const [cryptoAmount, setCryptoAmount] = useState('');
  const [cryptoBuyPriceEur, setCryptoBuyPriceEur] = useState('');
  const [feeEur, setFeeEur] = useState('');

  const [payment, setPayment] = useState<'new' | 'balance' | ''>('');
  const cryptoCost = parseNumber(cryptoAmount) * parseNumber(cryptoBuyPriceEur) + parseOptionalNumber(feeEur);
  const balanceChoice = useBalanceChoice(
    stablecoins,
    'spend',
    cryptoCost > 0 ? cryptoCost : null,
    usdEurRate ?? 0
  );

  // Lo comprado con un saldo suele quedarse donde estaba ese saldo
  const payer = stablecoins.find((coin) => payment === 'balance' && String(coin.id) === balanceChoice.fields.target);
  const placeField = usePlaceField(knownPlaces, payer?.location ?? '', 'Sin indicar');

  // Campos CS Skin
  const [marketHashName, setMarketHashName] = useState(skinPreset?.marketHashName ?? '');
  const [wear, setWear] = useState(skinPreset?.wear ?? 'Field-Tested');
  const [floatValue, setFloatValue] = useState('');
  const [skinAmount, setSkinAmount] = useState('1');
  const [skinBuyPriceEur, setSkinBuyPriceEur] = useState('');

  // Fecha de operación
  const [investmentDate, setInvestmentDate] = useState(todayIso);

  // Estados de control
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const delayedClose = useDelayedClose();

  // Reset del formulario
  const resetForm = () => {
    setSymbol('');
    setCoinId('');
    setCryptoAmount('');
    setCryptoBuyPriceEur('');
    setPayment('');
    balanceChoice.reset();
    placeField.reset();
    setMarketHashName('');
    setWear('Field-Tested');
    setFloatValue('');
    setSkinAmount('1');
    setSkinBuyPriceEur('');
    setInvestmentDate(todayIso());
    setFeeEur('');
    setErrorMessage(null);
    setSuccessMessage(null);
  };

  // Cierre manual: si ya se guardó, la próxima apertura empieza con el formulario vacío
  const handleClose = () => {
    delayedClose.cancel();
    if (successMessage !== null) resetForm();
    onClose();
  };

  // Si no está abierto, no renderizar nada
  if (!isOpen) return null;

  // Manejo de autocompletado rápido para Ticker de Crypto
  const handleSymbolChange = (val: string) => {
    const cleanSym = val.trim().toUpperCase();
    setSymbol(cleanSym);
    if (COMMON_CRYPTOS[cleanSym]) {
      setCoinId(COMMON_CRYPTOS[cleanSym].coin_id);
    } else if (!coinId || Object.values(COMMON_CRYPTOS).some((c) => c.coin_id === coinId)) {
      setCoinId(cleanSym.toLowerCase());
    }
  };

  const handleSelectQuickCrypto = (sym: string) => {
    setSymbol(sym);
    setCoinId(COMMON_CRYPTOS[sym].coin_id);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    // Validaciones
    const fee = parseOptionalNumber(feeEur);
    if (isNaN(fee) || fee < 0) {
      setErrorMessage(explainNumber(feeEur) ?? 'La comisión debe ser 0 o superior.');
      return;
    }
    const common = { buy_date: investmentDate || null, fee_eur: fee };

    if (assetType === 'crypto') {
      if (!symbol.trim()) {
        setErrorMessage('Por favor, indica el símbolo de la criptomoneda (ej. BTC).');
        return;
      }
      const finalCoinId = coinId.trim() || symbol.trim().toLowerCase();
      const amountNum = parseNumber(cryptoAmount);
      if (isNaN(amountNum) || amountNum <= 0) {
        setErrorMessage(explainNumber(cryptoAmount) ?? 'La cantidad debe ser un número mayor a 0.');
        return;
      }
      const priceEurNum = parseNumber(cryptoBuyPriceEur);
      if (isNaN(priceEurNum) || priceEurNum < 0) {
        setErrorMessage(explainNumber(cryptoBuyPriceEur) ?? 'El precio de compra unitario debe ser 0 o superior.');
        return;
      }

      if (placeField.isMissing) {
        setErrorMessage('Escribe el nombre del lugar en el que guardas la compra.');
        return;
      }
      if (!payment) {
        setErrorMessage('Indica con qué pagaste la compra.');
        return;
      }
      const paid = payment === 'balance' ? balanceChoice.read() : { balance: undefined };
      if ('error' in paid) {
        setErrorMessage(paid.error);
        return;
      }

      // Se envía en euros: el backend aplica el cambio del día de la compra
      const payload: NuevaInversion = {
        tipo: 'crypto',
        symbol: symbol.trim().toUpperCase(),
        coin_id: finalCoinId,
        amount: amountNum,
        buy_price: priceEurNum,
        buy_currency: 'EUR',
        new_money: payment === 'new',
        location: placeField.place,
        balance: paid.balance as NuevaInversion['balance'],
        ...common,
      };

      await sendPayload(payload);
    } else {
      // Validaciones Skin
      if (!marketHashName.trim()) {
        setErrorMessage('Por favor, introduce el nombre exacto de la Skin en Steam (ej. AK-47 | Redline).');
        return;
      }
      const amountNum = parseUnits(skinAmount);
      if (isNaN(amountNum) || amountNum <= 0) {
        setErrorMessage(explainNumber(skinAmount) ?? 'La cantidad debe ser un número entero, 1 como mínimo.');
        return;
      }
      const priceEurNum = parseNumber(skinBuyPriceEur);
      if (isNaN(priceEurNum) || priceEurNum < 0) {
        setErrorMessage(explainNumber(skinBuyPriceEur) ?? 'El precio de compra unitario (€) debe ser 0 o superior.');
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

      const payload: NuevaInversion = {
        tipo: 'skin',
        market_hash_name: marketHashName.trim(),
        wear: wear.trim() || null,
        float_value: parsedFloat,
        amount: amountNum,
        buy_price: priceEurNum,
        ...common,
      };

      await sendPayload(payload);
    }
  };

  const sendPayload = async (payload: NuevaInversion) => {
    setIsSubmitting(true);
    try {
      const res = await createInversion(payload);
      setSuccessMessage(res.message || 'Inversión registrada correctamente.');
      onReload();
      delayedClose.schedule(() => {
        resetForm();
        onClose();
      }, res.warning);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo registrar la inversión.'));
      onReload(); // puede fallar porque los saldos que muestra la página son antiguos
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      title="Nueva inversión"
      subtitle="Añade una posición a tu cartera"
      icon={Sparkles}
      isBusy={isSubmitting}
      onClose={handleClose}
    >
      {/* Selector de Tipo de Activo */}
      <div className="px-6 pt-4 pb-2">
        <span
          id="add-type"
          className="text-xs font-semibold text-zinc-400 uppercase tracking-wider block mb-2"
        >
          Tipo de activo
        </span>
        <div
          role="group"
          aria-labelledby="add-type"
          className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-zinc-950 border border-zinc-800"
        >
          <button
            type="button"
            aria-pressed={assetType === 'crypto'}
            onClick={() => {
              setAssetType('crypto');
              setErrorMessage(null);
            }}
            className={`flex items-center justify-center gap-2 py-2 rounded-lg text-xs sm:text-sm font-semibold transition-all cursor-pointer ${
              assetType === 'crypto'
                ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30 shadow-sm'
                : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-900 border border-transparent'
            }`}
          >
            <Coins className="w-4 h-4 text-amber-400" />
            <span>Criptomoneda</span>
          </button>

          <button
            type="button"
            aria-pressed={assetType === 'skin'}
            onClick={() => {
              setAssetType('skin');
              setErrorMessage(null);
            }}
            className={`flex items-center justify-center gap-2 py-2 rounded-lg text-xs sm:text-sm font-semibold transition-all cursor-pointer ${
              assetType === 'skin'
                ? 'bg-purple-500/15 text-purple-300 border border-purple-500/30 shadow-sm'
                : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-900 border border-transparent'
            }`}
          >
            <Crosshair className="w-4 h-4 text-purple-400" />
            <span>CS Skin</span>
          </button>
        </div>
      </div>

      {/* Formulario */}
      <form onSubmit={handleSubmit} className="px-6 py-4 space-y-4 overflow-y-auto">
        {/* Mensajes de Feedback */}
        {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}

        {successMessage && <FormMessage kind="success">{successMessage}</FormMessage>}

        {assetType === 'crypto' ? (
          /* --- CAMPOS PARA CRIPTOMONEDAS --- */
          <>
            {/* Ticker y Atajos */}
            <div>
              <label htmlFor="add-symbol" className="field-label">
                Símbolo <span className="text-rose-400">*</span>
              </label>
              <div className="relative">
                <input
                  id="add-symbol"
                  data-autofocus={!preset || undefined}
                  type="text"
                  required
                  placeholder="BTC, ETH, SOL, XRP..."
                  value={symbol}
                  onChange={(e) => handleSymbolChange(e.target.value)}
                  className="field uppercase"
                />
              </div>
              {/* Atajos comunes */}
              <div className="flex flex-wrap items-center gap-1.5 mt-2">
                <span className="text-2xs text-zinc-500">Sugerencias:</span>
                {['BTC', 'ETH', 'SOL', 'LINK', 'XRP', 'DOT'].map((sym) => (
                  <button
                    key={sym}
                    type="button"
                    onClick={() => handleSelectQuickCrypto(sym)}
                    className="px-2 py-0.5 rounded text-2xs bg-zinc-800/80 hover:bg-zinc-700 text-zinc-300 border border-zinc-700/60 transition-colors cursor-pointer"
                  >
                    {sym}
                  </button>
                ))}
              </div>
            </div>

            {/* ID de CoinGecko (opcional/editable) */}
            <div>
              <label htmlFor="add-coin-id" className="field-label">
                ID de CoinGecko
              </label>
              <input
                id="add-coin-id"
                type="text"
                placeholder="ej. bitcoin, ethereum, solana"
                value={coinId}
                onChange={(e) => setCoinId(e.target.value.toLowerCase())}
                className="field"
              />
              <span className="text-2xs text-zinc-500 block mt-1">
                Identificador para consultar la cotización automática en CoinGecko.
              </span>
            </div>

            {/* Cantidad y Precio */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="add-amount" className="field-label">
                  Cantidad <span className="text-rose-400">*</span>
                </label>
                <input
                  id="add-amount"
                  data-autofocus={!!preset || undefined}
                  type="text"
                  inputMode="decimal"
                  required
                  placeholder="0,05"
                  value={cryptoAmount}
                  onChange={(e) => setCryptoAmount(e.target.value)}
                  className="field"
                />
              </div>

              <div>
                <label htmlFor="add-price" className="field-label">
                  Precio de compra por unidad (€) <span className="text-rose-400">*</span>
                </label>
                <input
                  id="add-price"
                  type="text"
                  inputMode="decimal"
                  required
                  placeholder="65000,00"
                  value={cryptoBuyPriceEur}
                  onChange={(e) => setCryptoBuyPriceEur(e.target.value)}
                  className="field"
                />
                {usdEurRate && parseNumber(cryptoBuyPriceEur) > 0 && (
                  <span className="text-2xs text-zinc-500 block mt-1">
                    ≈ {formatPrice(parseNumber(cryptoBuyPriceEur) / usdEurRate, 'USD')} al cambio actual
                  </span>
                )}
              </div>
            </div>
          </>
        ) : (
          /* --- CAMPOS PARA CS SKINS --- */
          <>
            {/* Nombre exacto del Item */}
            <div>
              <label htmlFor="add-name" className="field-label">
                Nombre de mercado en Steam <span className="text-rose-400">*</span>
              </label>
              <input
                id="add-name"
                data-autofocus={!preset || undefined}
                type="text"
                required
                placeholder="ej. AK-47 | Redline, Weapon Case..."
                value={marketHashName}
                onChange={(e) => setMarketHashName(e.target.value)}
                className="field"
              />
            </div>

            {/* Desgaste y Float */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="add-wear" className="field-label">
                  Desgaste
                </label>
                <select
                  id="add-wear"
                  value={wear}
                  onChange={(e) => setWear(e.target.value)}
                  className="field cursor-pointer"
                >
                  {CS_WEARS.map((w) => (
                    <option key={w.value} value={w.value}>
                      {w.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="add-float" className="field-label">
                  Float <span className="text-zinc-500">(opcional)</span>
                </label>
                <input
                  id="add-float"
                  type="text"
                  inputMode="decimal"
                  placeholder="0,1540"
                  value={floatValue}
                  onChange={(e) => setFloatValue(e.target.value)}
                  className="field"
                />
              </div>
            </div>

            {/* Cantidad y Precio */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="add-units" className="field-label">
                  Cantidad <span className="text-rose-400">*</span>
                </label>
                <input
                  id="add-units"
                  data-autofocus={!!preset || undefined}
                  type="number"
                  step="1"
                  min="1"
                  required
                  placeholder="1"
                  value={skinAmount}
                  onChange={(e) => setSkinAmount(e.target.value)}
                  className="field"
                />
              </div>

              <div>
                <label htmlFor="add-skin-price" className="field-label">
                  Precio de compra por unidad (€) <span className="text-rose-400">*</span>
                </label>
                <input
                  id="add-skin-price"
                  type="text"
                  inputMode="decimal"
                  required
                  placeholder="12,50"
                  value={skinBuyPriceEur}
                  onChange={(e) => setSkinBuyPriceEur(e.target.value)}
                  className="field"
                />
              </div>
            </div>
          </>
        )}

        {/* Fecha de Adquisición y comisión */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label
              htmlFor="add-date"
              className="field-label"
            >
              Fecha de compra
            </label>
            <input
              id="add-date"
              type="date"
              max={todayIso()}
              value={investmentDate}
              onChange={(e) => setInvestmentDate(e.target.value)}
              className="field cursor-pointer"
            />
          </div>
          <div>
            <label htmlFor="add-fee" className="field-label">
              Comisión total (€) <span className="text-zinc-500">(opcional)</span>
            </label>
            <input
              id="add-fee"
              type="text"
              inputMode="decimal"
              placeholder="0,00"
              value={feeEur}
              onChange={(e) => setFeeEur(e.target.value)}
              className="field"
            />
          </div>
        </div>

        {assetType === 'crypto' && (
          <ChoiceField
            id="add-payment"
            question="¿Con qué la pagaste?"
            choices={PAYMENTS}
            value={payment}
            onChange={setPayment}
          >
            {payment === 'balance' && (
              <BalanceFields id="add-balance" isAnonymized={isAnonymized} {...balanceChoice.fields} />
            )}
          </ChoiceField>
        )}

        {assetType === 'crypto' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <PlaceField id="add-place" label="¿Dónde queda guardada?" {...placeField.fields} />
          </div>
        )}

        {/* Botones de Acción */}
        <div className="pt-3 border-t border-zinc-800 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={handleClose}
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
            {isSubmitting && <Loader2 className="w-4 h-4 animate-spin" />}
            <span>{isSubmitting ? 'Guardando...' : 'Guardar inversión'}</span>
          </button>
        </div>
      </form>
    </Modal>
  );
};
