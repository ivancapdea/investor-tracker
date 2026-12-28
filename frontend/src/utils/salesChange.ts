import axios from 'axios';
import { formatMaskedCurrency } from './formatters';

/** Lo que cambia en las ventas ya registradas al corregir su compra. */
export interface SalesChange {
  sales: number;
  pnl_before_eur: number;
  pnl_after_eur: number;
}

/** El cambio que hay que confirmar, si el servidor ha rechazado la petición por eso. */
export function salesChangeOf(err: unknown): SalesChange | null {
  if (!axios.isAxiosError(err) || err.response?.data?.code !== 'confirm_sales_change') return null;
  return err.response.data;
}

export function salesChangeQuestion(change: SalesChange, isAnonymized: boolean): string {
  const euros = (value: number) => formatMaskedCurrency(value, isAnonymized);
  const whose =
    change.sales === 1 ? 'de 1 venta ya registrada' : `de ${change.sales} ventas ya registradas`;
  return `Este cambio también corrige el beneficio ${whose}: pasa de ${euros(change.pnl_before_eur)} a ${euros(change.pnl_after_eur)}.\n\n¿Guardar el cambio?`;
}

/**
 * Guarda y, si cambia el beneficio de ventas ya registradas, enseña antes cuánto.
 * Devuelve null si el usuario prefiere no guardarlo.
 */
export async function saveConfirmingSales<T>(
  save: (confirmed: boolean) => Promise<T>,
  isAnonymized: boolean
): Promise<T | null> {
  try {
    return await save(false);
  } catch (err: unknown) {
    const change = salesChangeOf(err);
    if (!change) throw err;
    return window.confirm(salesChangeQuestion(change, isAnonymized)) ? save(true) : null;
  }
}
