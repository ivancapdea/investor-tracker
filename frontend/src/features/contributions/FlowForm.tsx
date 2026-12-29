import React, { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { FormMessage } from '../../components/FormMessage';
import { getErrorMessage, saveContribution } from '../../services/api';
import type { CashFlow, Counterparty } from '../../types/api';
import { todayIso } from '../../utils/formatters';
import {
  COUNTERPARTY_KEYS,
  counterpartyName,
  emptyFlow,
  flowToForm,
  isEuro,
  readFlow,
  suggestPrice,
  type FlowForm as Fields,
} from './flowFields';

interface FlowFormProps {
  /** Aportación o retirada que se corrige; null para apuntar una. */
  flow: CashFlow | null;
  isAnonymized: boolean;
  onBusy: (isBusy: boolean) => void;
  onCancel: () => void;
  /** Con lo que haya que revisar, si el servidor avisa de algo. */
  onSaved: (warning: string | null) => void;
  /** No se ha podido guardar: puede ser porque la lista es antigua. */
  onFailed: () => void;
}

export function FlowForm({ flow, isAnonymized, onBusy, onCancel, onSaved, onFailed }: FlowFormProps) {
  const [form, setForm] = useState<Fields>(() => (flow ? flowToForm(flow) : emptyFlow(todayIso())));
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const isDeposit = form.kind === 'deposit';
  const privateField = isAnonymized && flow ? 'field-private' : '';
  const set = (values: Partial<Fields>) => setForm((current) => ({ ...current, ...values }));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    const read = readFlow(form);
    if ('error' in read) return setErrorMessage(read.error);
    setIsSubmitting(true);
    onBusy(true);
    try {
      const saved = await saveContribution(read.payload, flow);
      onBusy(false);
      onSaved(saved.warning);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo guardar.'));
      setIsSubmitting(false);
      onBusy(false);
      onFailed();
    }
  };

  return (
    <form onSubmit={handleSubmit} className="overflow-y-auto p-6 space-y-4">
      {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}
      <p className="text-xs text-zinc-400">
        No apuntes aquí las compras de criptomonedas hechas con dinero nuevo, sus ventas cobradas en el banco ni las
        skins: ya cuentan solas.
      </p>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="flow-kind" className="field-label">
            Qué ha pasado
          </label>
          <select
            id="flow-kind"
            data-autofocus={!flow || undefined}
            disabled={flow !== null}
            value={form.kind}
            onChange={(e) => set({ kind: e.target.value as Fields['kind'] })}
            className="field disabled:opacity-60"
          >
            <option value="deposit">He metido dinero</option>
            <option value="withdrawal">He sacado dinero</option>
          </select>
        </div>
        <div>
          <label htmlFor="flow-day" className="field-label">
            Fecha
          </label>
          <input
            id="flow-day"
            type="date"
            data-autofocus={!!flow || undefined}
            max={todayIso()}
            value={form.day}
            onChange={(e) => set({ day: e.target.value })}
            className="field cursor-pointer"
          />
        </div>
        <div>
          <label htmlFor="flow-amount" className="field-label">
            Cantidad
          </label>
          <input
            id="flow-amount"
            type="text"
            inputMode="decimal"
            placeholder="100,00"
            value={form.amount}
            onChange={(e) => set({ amount: e.target.value })}
            className={`field ${privateField}`}
          />
        </div>
        <div>
          <label htmlFor="flow-symbol" className="field-label">
            Moneda
          </label>
          <input
            id="flow-symbol"
            type="text"
            maxLength={12}
            placeholder="EUR, USDT, BTC…"
            value={form.symbol}
            onChange={(e) => set({ symbol: e.target.value.toUpperCase(), ...suggestPrice(e.target.value) })}
            className="field"
          />
        </div>
        {!isEuro(form.symbol) && (
          <>
            <div>
              <label htmlFor="flow-price" className="field-label">
                Precio de una unidad ese día
              </label>
              <input
                id="flow-price"
                type="text"
                inputMode="decimal"
                value={form.price}
                onChange={(e) => set({ price: e.target.value })}
                className={`field ${privateField}`}
              />
            </div>
            <div>
              <label htmlFor="flow-currency" className="field-label">
                Ese precio está en
              </label>
              <select
                id="flow-currency"
                value={form.priceCurrency}
                onChange={(e) => set({ priceCurrency: e.target.value as Fields['priceCurrency'] })}
                className="field"
              >
                <option value="EUR">Euros</option>
                <option value="USD">Dólares</option>
              </select>
            </div>
          </>
        )}
        <div>
          <label htmlFor="flow-counterparty" className="field-label">
            {isDeposit ? 'De dónde viene' : 'Adónde va'}
          </label>
          <select
            id="flow-counterparty"
            value={form.counterparty}
            onChange={(e) => set({ counterparty: e.target.value as Counterparty })}
            className="field"
          >
            <option value="" disabled>
              Elige una opción
            </option>
            {COUNTERPARTY_KEYS.map((key) => (
              <option key={key} value={key}>
                {counterpartyName(form.kind, key)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="flow-location" className="field-label">
            {isDeposit ? 'En qué cuenta entró' : 'De qué cuenta salió'}{' '}
            <span className="text-zinc-500">(opcional)</span>
          </label>
          <input
            id="flow-location"
            type="text"
            maxLength={40}
            placeholder="Exchange o monedero"
            value={form.location}
            onChange={(e) => set({ location: e.target.value })}
            className="field"
          />
        </div>
      </div>
      <div>
        <label htmlFor="flow-note" className="field-label">
          Nota <span className="text-zinc-500">(opcional)</span>
        </label>
        <input
          id="flow-note"
          type="text"
          maxLength={200}
          value={form.note}
          onChange={(e) => set({ note: e.target.value })}
          className={`field ${privateField}`}
        />
      </div>

      <div className="flex items-center justify-end gap-3 pt-3 border-t border-zinc-800">
        <button type="button" onClick={onCancel} disabled={isSubmitting} className="btn-secondary">
          Volver
        </button>
        <button type="submit" disabled={isSubmitting} className="btn-primary">
          {isSubmitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
          Guardar
        </button>
      </div>
    </form>
  );
}
