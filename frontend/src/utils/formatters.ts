import type { SkinInvestment } from '../types/investments';

/**
 * Formatea un valor numérico como divisa (EUR por defecto, o USD).
 */
export function formatCurrency(
  value: number | null | undefined,
  currency: 'EUR' | 'USD' = 'EUR',
  minimumFractionDigits = 2
): string {
  if (value === null || value === undefined || isNaN(value)) {
    return currency === 'EUR' ? '0,00 €' : '$0.00';
  }

  // Ajustar decimales según la magnitud para no mostrar $0.00 en micro-precios (ej: VRA)
  let maxFractionDigits = minimumFractionDigits;
  if (value !== 0 && Math.abs(value) < 1) {
    if (Math.abs(value) < 0.0001) {
      maxFractionDigits = 8;
    } else if (Math.abs(value) < 0.01) {
      maxFractionDigits = 6;
    } else {
      maxFractionDigits = 4;
    }
  }

  return new Intl.NumberFormat(currency === 'EUR' ? 'es-ES' : 'en-US', {
    style: 'currency',
    currency,
    minimumFractionDigits,
    maximumFractionDigits: maxFractionDigits,
  }).format(value);
}

/**
 * Retorna el valor formateado como divisa o una máscara si el modo anonimizado está activo.
 */
export function formatMaskedCurrency(
  value: number | null | undefined,
  isAnonymized: boolean,
  currency: 'EUR' | 'USD' = 'EUR',
  minimumFractionDigits = 2
): string {
  if (isAnonymized) {
    return currency === 'EUR' ? '•••• €' : '$ ••••';
  }
  return formatCurrency(value, currency, minimumFractionDigits);
}

/**
 * Formatea un porcentaje con signo explícito si es positivo.
 */
export function formatPercentage(value: number | null | undefined): string {
  if (value === null || value === undefined || isNaN(value)) {
    return '0.00%';
  }
  const prefix = value > 0 ? '+' : '';
  return `${prefix}${value.toFixed(2)}%`;
}

/**
 * Retorna el porcentaje formateado o una máscara si el modo anonimizado está activo.
 */
export function formatMaskedPercentage(
  value: number | null | undefined,
  isAnonymized: boolean
): string {
  if (isAnonymized) {
    return '•••• %';
  }
  return formatPercentage(value);
}

/**
 * Formatea una cantidad de activos (cripto o skins) respetando decimales significativos.
 */
export function formatAmount(
  value: number | null | undefined,
  maxDecimals = 8
): string {
  if (value === null || value === undefined || isNaN(value)) {
    return '0';
  }
  return new Intl.NumberFormat('es-ES', {
    maximumFractionDigits: maxDecimals,
  }).format(value);
}

/**
 * Obtiene el precio real de mercado con prioridad: CSFloat > Steam > Mejor Mercado Externo > Skinport.
 */
export function getEffectiveSkinPrice(item: SkinInvestment): number {
  if (item.precio_csfloat !== undefined && item.precio_csfloat !== null && item.precio_csfloat > 0) {
    return item.precio_csfloat;
  }
  if (item.precio_steam !== undefined && item.precio_steam !== null && item.precio_steam > 0) {
    return item.precio_steam;
  }
  if (item.price_steam_eur !== undefined && item.price_steam_eur !== null && item.price_steam_eur > 0) {
    return item.price_steam_eur;
  }
  if (item.external_prices && typeof item.external_prices === 'object') {
    const extValues = Object.values(item.external_prices).filter((v) => typeof v === 'number' && v > 0);
    if (extValues.length > 0) {
      return Math.max(...extValues);
    }
  }
  if (item.precio_skinport !== undefined && item.precio_skinport !== null && item.precio_skinport > 0) {
    return item.precio_skinport;
  }
  if (item.price_real_eur > 0) {
    return item.price_real_eur;
  }
  return 0;
}
