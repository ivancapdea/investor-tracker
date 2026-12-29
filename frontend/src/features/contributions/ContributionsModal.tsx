import { useEffect, useRef, useState } from 'react';
import { ArrowLeftRight, Loader2, Pencil, Plus, Trash2 } from 'lucide-react';
import { FormMessage } from '../../components/FormMessage';
import { Modal } from '../../components/Modal';
import { deleteContribution, getContributions, getErrorMessage } from '../../services/api';
import type { CashFlow, ContributionsResponse, RealReturns } from '../../types/api';
import {
  formatDay,
  formatMaskedAmount,
  formatMaskedCurrency,
  formatMaskedPnl,
  formatMaskedPrice,
  privacyClass,
} from '../../utils/formatters';
import { FlowForm } from './FlowForm';
import { counterpartyLabel, isEuro } from './flowFields';

interface ContributionsModalProps {
  real: RealReturns;
  isAnonymized: boolean;
  onClose: () => void;
  /** Recarga la cartera: el resultado depende de esta lista. */
  onChanged: () => Promise<void>;
}

/** El dinero que ha entrado en las cuentas y el que ha salido: resumen, lista y formulario. */
export function ContributionsModal({ real, isAnonymized, onClose, onChanged }: ContributionsModalProps) {
  const [data, setData] = useState<ContributionsResponse | null>(null);
  // null = se ve la lista; 'new' = apuntar otra
  const [editing, setEditing] = useState<CashFlow | 'new' | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);

  const lastLoad = useRef(0);
  const load = async () => {
    const turn = ++lastLoad.current;
    try {
      const fresh = await getContributions();
      if (turn === lastLoad.current) setData(fresh); // puede llegar después que otra más reciente
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudieron consultar las aportaciones.'));
    }
  };
  useEffect(() => {
    const timer = setTimeout(load);
    return () => clearTimeout(timer);
  }, []);

  const reload = () => Promise.all([load(), onChanged()]);

  const handleDelete = async (flow: CashFlow) => {
    if (!window.confirm(`${flowTitle(flow)}, ${flowValue(flow, isAnonymized)}. ¿Eliminar? Podrás restaurarla desde la papelera durante 30 días.`)) return;
    setIsBusy(true);
    setErrorMessage(null);
    try {
      await deleteContribution(flow);
    } catch (err: unknown) {
      setErrorMessage(getErrorMessage(err, 'no se pudo eliminar.'));
    }
    await reload(); // también si falla: la lista puede ser antigua
    setIsBusy(false);
  };

  if (editing) {
    const isNew = editing === 'new';
    return (
      <Modal
        key="form"
        title={isNew ? 'Apuntar dinero' : 'Corregir movimiento'}
        subtitle="Lo que entra en tus cuentas de criptomonedas o sale de ellas"
        icon={ArrowLeftRight}
        isBusy={isBusy}
        onClose={onClose}
      >
        <FlowForm
          flow={isNew ? null : editing}
          isAnonymized={isAnonymized}
          onBusy={setIsBusy}
          onCancel={() => setEditing(null)}
          onFailed={reload}
          onSaved={(text) => {
            setErrorMessage(null);
            setWarning(text);
            setEditing(null);
            void reload();
          }}
        />
      </Modal>
    );
  }

  return (
    <Modal
      key="list"
      title="Aportaciones"
      subtitle="El dinero que has puesto y el que has sacado"
      icon={ArrowLeftRight}
      size="xl"
      isBusy={isBusy}
      onClose={onClose}
    >
      <div className="overflow-y-auto p-6 space-y-5">
        {errorMessage && <FormMessage kind="error">{errorMessage}</FormMessage>}
        {warning && <FormMessage kind="success">{`Guardado. ${warning}`}</FormMessage>}

        {!data && !errorMessage && (
          <p role="status" className="flex items-center gap-2 text-sm text-zinc-400">
            <Loader2 className="w-4 h-4 animate-spin" /> Cargando…
          </p>
        )}
        {data && <Totals data={data} real={real} isAnonymized={isAnonymized} />}

        {data && (
          <section aria-label="Movimientos apuntados">
            <div className="flex items-center justify-between gap-3">
              <h3 className="text-sm font-semibold text-zinc-100">
                Apuntado a mano o importado ({data.flows.length})
              </h3>
              <button
                type="button"
                data-autofocus
                onClick={() => {
                  setWarning(null);
                  setEditing('new');
                }}
                className="btn-primary"
              >
                <Plus className="w-4 h-4" />
                Apuntar
              </button>
            </div>
            {data.flows.length === 0 ? (
              <p className="mt-3 text-xs text-zinc-400">
                Todavía no hay nada. Apunta cada ingreso que hayas hecho desde el banco o la tarjeta a un exchange, y lo
                que hayas sacado.
              </p>
            ) : (
              <ul className="mt-2 divide-y divide-zinc-800/60 tabular-nums">
                {data.flows.map((flow) => (
                  <FlowRow
                    key={flow.id}
                    flow={flow}
                    isAnonymized={isAnonymized}
                    isBusy={isBusy}
                    onEdit={() => {
                      setWarning(null);
                      setEditing(flow);
                    }}
                    onDelete={() => void handleDelete(flow)}
                  />
                ))}
              </ul>
            )}
          </section>
        )}
      </div>
    </Modal>
  );
}

interface TotalsProps {
  data: ContributionsResponse;
  real: RealReturns;
  isAnonymized: boolean;
}

function Totals({ data, real, isAnonymized }: TotalsProps) {
  const { total, crypto, skins } = real;
  if (!total || !crypto) {
    return (
      <p className="text-xs text-zinc-400">
        Con criptomonedas o saldos en la cartera y ninguna aportación apuntada no se puede calcular el resultado: todo
        lo que tienes parecería ganancia.
      </p>
    );
  }
  const rows: [string, number, number, boolean?][] = [
    ['Criptomonedas y estables', crypto.contributed_eur, crypto.withdrawn_eur],
    ['Skins', skins.contributed_eur, skins.withdrawn_eur],
    ['Total', total.contributed_eur, total.withdrawn_eur],
  ];
  if (data.from_purchases_eur || data.from_sales_eur) {
    rows.splice(1, 0, ['de ello, en compras y ventas', data.from_purchases_eur, data.from_sales_eur, true]);
  }
  if (total.unknown_in_eur || total.unknown_out_eur) {
    rows.push(['del total, sin origen o destino conocido', total.unknown_in_eur, total.unknown_out_eur, true]);
  }
  const mask = privacyClass(isAnonymized);
  return (
    <section aria-label="Resumen">
      <table className="w-full text-xs tabular-nums">
        <thead>
          <tr className="text-zinc-400">
            <td />
            <th scope="col" className="pb-1.5 text-right font-medium">
              Puesto
            </th>
            <th scope="col" className="pb-1.5 text-right font-medium">
              Sacado
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, put, taken, isDetail]) => (
            <tr
              key={name}
              className={isDetail ? 'text-zinc-400' : name === 'Total' ? 'border-t border-zinc-800 font-bold text-zinc-100' : 'text-zinc-200'}
            >
              <th scope="row" className={`py-1 text-left ${name === 'Total' ? 'font-bold' : 'font-normal'} ${isDetail ? 'pl-3' : ''}`}>
                {name}
              </th>
              <td className={`pl-3 text-right ${mask}`}>{formatMaskedCurrency(put, isAnonymized)}</td>
              <td className={`pl-3 text-right ${mask}`}>{formatMaskedCurrency(taken, isAnonymized)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-2xs text-zinc-400">
        Diferencia sin conciliar:{' '}
        <span className={`font-semibold text-zinc-200 ${mask}`}>
          {formatMaskedPnl(total.unreconciled_eur, isAnonymized)}
        </span>
        . Es la parte del resultado que no explican las compras y ventas guardadas: operaciones antiguas, comisiones o
        movimientos sin apuntar.
      </p>
    </section>
  );
}

const flowTitle = ({ kind, day }: CashFlow) =>
  `${kind === 'deposit' ? 'Aportación' : 'Retirada'} ${day ? `del ${formatDay(day)}` : 'sin fecha'}`;

const flowValue = ({ kind, value_eur }: CashFlow, isAnonymized: boolean) =>
  formatMaskedPnl(kind === 'deposit' ? value_eur : -value_eur, isAnonymized);

interface FlowRowProps {
  flow: CashFlow;
  isAnonymized: boolean;
  isBusy: boolean;
  onEdit: () => void;
  onDelete: () => void;
}

const ACTION =
  'p-2 rounded-lg text-zinc-400 hover:bg-zinc-800 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed';

function FlowRow({ flow, isAnonymized, isBusy, onEdit, onDelete }: FlowRowProps) {
  const mask = privacyClass(isAnonymized);
  const title = flowTitle(flow);
  const value = flowValue(flow, isAnonymized);
  const name = `${title}, ${value}`; // dos del mismo día se distinguen por el importe
  return (
    <li className="flex items-center gap-2 py-2.5">
      <div className="min-w-0 flex-1">
        <p className="text-sm text-zinc-200">{title}</p>
        <p className="text-xs text-zinc-400">
          {!isEuro(flow.symbol) && (
            <>
              <span className={mask}>{formatMaskedAmount(flow.amount, isAnonymized, 6)}</span> {flow.symbol} a{' '}
              <span className={mask}>{formatMaskedPrice(flow.price, isAnonymized, flow.price_currency)}</span> •{' '}
            </>
          )}
          <span className={flow.counterparty === 'unknown' ? 'text-amber-300' : ''}>
            {counterpartyLabel(flow.kind, flow.counterparty)}
          </span>
          {flow.location && ` • ${flow.location}`}
        </p>
        {/* la nota puede llevar importes */}
        {flow.note && !isAnonymized && <p className="text-2xs text-zinc-500 break-words">{flow.note}</p>}
      </div>
      <span className={`text-sm font-semibold whitespace-nowrap text-zinc-100 ${mask}`}>
        {value}
      </span>
      <div className="flex shrink-0">
        <button type="button" disabled={isBusy} onClick={onEdit} aria-label={`Corregir ${name}`} className={`${ACTION} hover:text-zinc-100`}>
          <Pencil className="w-3.5 h-3.5" />
        </button>
        <button type="button" disabled={isBusy} onClick={onDelete} aria-label={`Eliminar ${name}`} className={`${ACTION} hover:text-rose-400`}>
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      </div>
    </li>
  );
}
