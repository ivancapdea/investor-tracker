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
 * Construye el nombre completo de una skin concatenando el desgaste si no está incluido ya.
 */
export function getFullSkinName(
  item: Pick<SkinInvestment, 'market_hash_name' | 'wear'>
): string {
  const name = item.market_hash_name.trim();
  const wear = item.wear?.trim();
  if (wear) {
    const wears = [
      '(Factory New)',
      '(Minimal Wear)',
      '(Field-Tested)',
      '(Well-Worn)',
      '(Battle-Scarred)',
    ];
    if (!wears.some((w) => name.includes(w))) {
      return `${name} (${wear})`;
    }
  }
  return name;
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

/**
 * Retorna la fuente del precio efectivo de una skin ('csfloat', 'steam', 'external', 'none').
 */
export function getSkinPriceSource(item: SkinInvestment): 'csfloat' | 'steam' | 'external' | 'none' {
  if (item.precio_csfloat !== undefined && item.precio_csfloat !== null && item.precio_csfloat > 0) {
    return 'csfloat';
  }
  if (
    (item.precio_steam !== undefined && item.precio_steam !== null && item.precio_steam > 0) ||
    (item.price_steam_eur !== undefined && item.price_steam_eur !== null && item.price_steam_eur > 0)
  ) {
    return 'steam';
  }
  if (item.external_prices && typeof item.external_prices === 'object') {
    const extValues = Object.values(item.external_prices).filter((v) => typeof v === 'number' && v > 0);
    if (extValues.length > 0) {
      return 'external';
    }
  }
  if (item.precio_skinport !== undefined && item.precio_skinport !== null && item.precio_skinport > 0) {
    return 'external';
  }
  if (item.price_real_eur > 0) {
    return 'external';
  }
  return 'none';
}

/**
 * Retorna el precio unitario neto en EUR tras deducir la comisión del marketplace correspondiente:
 * - CSFloat: -2% (precio * 0.98)
 * - Steam: -13.04% (comisión oficial Steam Market: precio / 1.15)
 * - Otros mercados externos: -5% (precio * 0.95)
 */
export function getSkinNetPrice(item: SkinInvestment): number {
  const grossPrice = getEffectiveSkinPrice(item);
  if (grossPrice <= 0) return 0;

  const source = getSkinPriceSource(item);
  if (source === 'csfloat') {
    return grossPrice * 0.98;
  }
  if (source === 'steam') {
    return grossPrice / 1.15;
  }
  if (source === 'external') {
    return grossPrice * 0.95;
  }
  return grossPrice;
}

/**
 * Retorna el precio unitario según el modo de valoración ('gross' | 'net').
 */
export function getSkinValuationPrice(item: SkinInvestment, mode: 'gross' | 'net'): number {
  return mode === 'net' ? getSkinNetPrice(item) : getEffectiveSkinPrice(item);
}

/**
 * Retorna el precio unitario equivalente en Steam Market (con fallback al precio efectivo si no tiene Steam),
 * respetando el modo de valoración Bruto o Neto (precio / 1.15 en Steam Neto).
 */
export function getSkinSteamValuationPrice(
  item: SkinInvestment,
  mode: 'gross' | 'net'
): number {
  const pSteam =
    item.precio_steam !== undefined && item.precio_steam !== null && item.precio_steam > 0
      ? item.precio_steam
      : item.price_steam_eur > 0
      ? item.price_steam_eur
      : 0;

  if (pSteam > 0) {
    return mode === 'net' ? pSteam / 1.15 : pSteam;
  }
  return getSkinValuationPrice(item, mode);
}

/**
 * Para Criptomonedas:
 * Retorna el precio unitario en EUR descontando la comisión estimada del 0.2% en modo Neto.
 */
export function getCryptoValuationPriceEur(currentPriceEur: number, mode: 'gross' | 'net'): number {
  if (currentPriceEur <= 0) return 0;
  return mode === 'net' ? currentPriceEur * 0.998 : currentPriceEur;
}

