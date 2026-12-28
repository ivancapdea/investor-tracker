import type { CryptoInvestment, SkinInvestment } from '../types/api';
import type { DayChange, ValuationMode } from '../types/investments';

/** Fecha local de hoy en formato YYYY-MM-DD, como la espera <input type="date">. */
export function todayIso(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

// «12.000» puede ser 12.000 o 12 con tres decimales; «0.125» solo puede ser un decimal
const AMBIGUOUS = /^-?0*[1-9]\d*\.\d{3}$/;
const VALID = [
  /^-?\d+(?:[.,]\d*)?$/, // 1234 · 1234,56 · 1234.56
  /^-?[.,]\d+$/, // ,5
  /^-?\d{1,3}(?:\.\d{3})+,\d*$/, // 1.234,56
  /^-?\d{1,3}(?:\.\d{3}){2,}$/, // 1.234.567
  /^-?\d+(?:[.,]\d+)?e[+-]?\d+$/i, // 1,5e-7
];
/** Formato inglés: 1,234.56 */
const REVERSED = /^-?\d{1,3}(?:,\d{3})+(?:\.\d+)?$/;

/**
 * Interpreta un número escrito por el usuario: '1234,56', '1.234,56' o '1234.56'.
 * Vacío, ambiguo o no válido = NaN; explainNumber dice por qué.
 */
export function parseNumber(value: string): number {
  const text = value.trim();
  if (AMBIGUOUS.test(text) || !VALID.some((format) => format.test(text))) return NaN;
  const hasThousands = text.includes(',') || text.indexOf('.') !== text.lastIndexOf('.');
  const number = Number((hasThousands ? text.replaceAll('.', '') : text).replace(',', '.'));
  return Number.isFinite(number) ? number : NaN;
}

/** Como parseNumber, para unidades que no se dividen: con decimales = NaN. */
export function parseUnits(value: string): number {
  const number = parseNumber(value);
  return Number.isSafeInteger(number) ? number : NaN;
}

/** Por qué no se acepta un número y cómo escribirlo; null si no hay una causa concreta que explicar. */
export function explainNumber(value: string): string | null {
  const text = value.trim();
  if (AMBIGUOUS.test(text)) {
    const thousands = text.replace('.', '');
    const decimal = text.replace('.', ',');
    return `«${text}» puede ser ${thousands} o ${toInputValue(Number(text))}. Escribe ${thousands} o ${decimal}.`;
  }
  if (REVERSED.test(text) && Number.isNaN(parseNumber(text))) {
    const fixed = text.replaceAll(',', '').replace('.', ',');
    return `«${text}» no se entiende: la coma separa los decimales. Escribe ${fixed}.`;
  }
  return null;
}

/** Como parseNumber, para campos opcionales: vacío = 0. */
export function parseOptionalNumber(value: string): number {
  return value.trim() ? parseNumber(value) : 0;
}

/** Número con coma decimal para rellenar un campo de texto, sin perder precisión. */
export function toInputValue(value: number | null | undefined): string {
  return value === null || value === undefined
    ? ''
    : value.toLocaleString('es-ES', { useGrouping: false, maximumFractionDigits: 20 });
}

type Currency = 'EUR' | 'USD';
type Numeric = number | null | undefined;

// Todos los números de la app usan el formato español: 1.085,96 € · 48.217,00 $ · +113,85 %
function formatNumber(value: Numeric, options: Intl.NumberFormatOptions): string {
  return new Intl.NumberFormat('es-ES', {
    useGrouping: 'always',
    currencyDisplay: 'narrowSymbol',
    ...options,
  }).format(Number.isFinite(value) ? (value as number) : 0);
}

const MASKS: Record<Currency, string> = { EUR: '•••• €', USD: '•••• $' };

/** Importe (valor, inversión, PnL): siempre con dos decimales. */
export function formatCurrency(value: Numeric, currency: Currency = 'EUR'): string {
  return formatNumber(value, { style: 'currency', currency });
}

/** Precio unitario: añade decimales en precios inferiores a 1 para que no se muestren como 0,00. */
export function formatPrice(value: Numeric, currency: Currency = 'EUR'): string {
  const size = Math.abs(value ?? 0);
  const maximumFractionDigits =
    size === 0 || size >= 1 ? 2 : size >= 0.01 ? 4 : size >= 0.0001 ? 6 : 8;
  return formatNumber(value, {
    style: 'currency',
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits,
  });
}

export function formatMaskedCurrency(
  value: Numeric,
  isAnonymized: boolean,
  currency: Currency = 'EUR'
): string {
  return isAnonymized ? MASKS[currency] : formatCurrency(value, currency);
}

export function formatMaskedPrice(
  value: Numeric,
  isAnonymized: boolean,
  currency: Currency = 'EUR'
): string {
  return isAnonymized ? MASKS[currency] : formatPrice(value, currency);
}

/** Ganancia o pérdida en euros, con signo. */
export function formatMaskedPnl(value: Numeric, isAnonymized: boolean): string {
  return isAnonymized
    ? MASKS.EUR
    : formatNumber(value, { style: 'currency', currency: 'EUR', signDisplay: 'exceptZero' });
}

/** Rentabilidad en porcentaje, con signo. */
function formatPercentage(value: Numeric, decimals: number): string {
  return formatNumber((value ?? 0) / 100, {
    style: 'percent',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
    signDisplay: 'exceptZero',
  });
}

export function formatMaskedPercentage(value: Numeric, isAnonymized: boolean): string {
  return isAnonymized ? '•••• %' : formatPercentage(value, 2);
}

/** Diferencia aproximada entre dos precios: +18 %. */
export function formatWholePercentage(value: Numeric): string {
  return formatPercentage(value, 0);
}

/** Peso dentro de un total, sin signo: 18,4 %. */
export function formatShare(value: Numeric): string {
  return formatNumber((value ?? 0) / 100, {
    style: 'percent',
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

/** Difumina los importes en modo privacidad. */
export function privacyClass(isAnonymized: boolean): string {
  return isAnonymized ? 'blur-xs select-none' : '';
}

/** Color de una ganancia o pérdida; neutro si se muestra como cero. */
export function pnlColor(value: number): string {
  if (Math.abs(value) < 0.005) return 'text-zinc-300';
  return value > 0 ? 'text-emerald-400' : 'text-rose-400';
}

/** Cantidad de unidades, con los decimales significativos. */
export function formatAmount(value: Numeric, maximumFractionDigits = 8): string {
  return formatNumber(value, { maximumFractionDigits });
}

/** Día 'YYYY-MM-DD' del servidor (UTC) como '22 dic'. */
export function formatShortDay(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString('es-ES', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short',
  });
}

/** Día 'YYYY-MM-DD' del servidor (UTC) como '22 dic 2024'. */
export function formatDay(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString('es-ES', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

/** Referencia de la variación diaria: 'desde ayer' o 'desde el 22 dic'. */
export function formatSince(day: string): string {
  const yesterday = new Date();
  yesterday.setUTCDate(yesterday.getUTCDate() - 1);
  return day === yesterday.toISOString().slice(0, 10)
    ? 'desde ayer'
    : `desde el ${formatShortDay(day)}`;
}

/** Momento reciente en hora local: 'hoy a las 9:05', 'ayer a las 22:10' o 'el 22 dic a las 22:10'. */
export function formatMoment(date: Date): string {
  const time = date.toLocaleTimeString('es-ES', { hour: 'numeric', minute: '2-digit' });
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  let day = `el ${date.toLocaleDateString('es-ES', { day: 'numeric', month: 'short' })}`;
  if (date.toDateString() === new Date().toDateString()) day = 'hoy';
  else if (date.toDateString() === yesterday.toDateString()) day = 'ayer';
  return `${day} ${date.getHours() === 1 ? 'a la' : 'a las'} ${time}`;
}

/** Fecha del precio menos reciente; null si ninguno la tiene. */
export function oldestPriceDate(items: { prices_updated_at: string | null }[]): Date | null {
  const times = items.flatMap((item) =>
    item.prices_updated_at ? [new Date(item.prices_updated_at).getTime()] : []
  );
  return times.length > 0 ? new Date(Math.min(...times)) : null;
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
 * Precio real de mercado, calculado por el backend:
 * CSFloat > Steam > mediana de mercados externos > Skinport.
 */
export function getEffectiveSkinPrice(item: SkinInvestment): number {
  return item.price_real_eur > 0 ? item.price_real_eur : 0;
}

/**
 * Descuenta de un precio de skin la comisión de venta de su mercado:
 * CSFloat 2 %, Steam 13,04 % (precio / 1,15) y otros mercados 5 %.
 */
export function applySkinFee(price: number, source: SkinInvestment['price_source']): number {
  if (source === 'csfloat') return price * 0.98;
  if (source === 'steam') return price / 1.15;
  if (source === 'external') return price * 0.95;
  return price;
}

/**
 * Retorna el precio unitario según el modo de valoración ('gross' | 'net').
 */
export function getSkinValuationPrice(item: SkinInvestment, mode: ValuationMode): number {
  const price = getEffectiveSkinPrice(item);
  return mode === 'net' ? applySkinFee(price, item.price_source) : price;
}

/** Valor de mercado o, mientras no haya cotización, el coste: así no aparece como una pérdida total. */
export function valueOrCost(value: number, investedEur: number): number {
  return value > 0 ? value : investedEur;
}

/** Valor total de una posición de skins. */
export function getSkinValue(item: SkinInvestment, mode: ValuationMode): number {
  return valueOrCost(getSkinValuationPrice(item, mode) * item.amount, item.total_invested_eur);
}

/** Valor total de una compra de criptomonedas. */
export function getCryptoValue(c: CryptoInvestment, mode: ValuationMode): number {
  return valueOrCost(getCryptoValuationPrice(c.current_price_eur, mode) * c.amount, c.total_invested_eur);
}

/**
 * Valor total de una posición con el precio de Steam Market (o el efectivo si no tiene Steam),
 * respetando el modo de valoración Bruto o Neto (precio / 1.15 en Steam Neto).
 */
export function getSkinSteamValue(item: SkinInvestment, mode: ValuationMode): number {
  const pSteam =
    item.precio_steam !== undefined && item.precio_steam !== null && item.precio_steam > 0
      ? item.precio_steam
      : item.price_steam_eur > 0
      ? item.price_steam_eur
      : 0;

  if (pSteam > 0) {
    return (mode === 'net' ? pSteam / 1.15 : pSteam) * item.amount;
  }
  return getSkinValue(item, mode);
}

/** Compras cuyo coste en euros usa un cambio aproximado por no tener fecha (o no poder consultarla). */
export function lacksBuyDate(c: CryptoInvestment): boolean {
  return !c.buy_date || c.buy_fx_estimated;
}

/** Precio de una criptomoneda; en modo neto descuenta una comisión estimada del 0,2 %. */
export function getCryptoValuationPrice(price: number, mode: ValuationMode): number {
  if (price <= 0) return 0;
  return mode === 'net' ? price * 0.998 : price;
}

/** Referencia común de las criptomonedas (hace 24 h) y las skins (último día con precios). */
function dayReference(cryptos: number, skins: number, previousDay: string | null): string {
  if (skins === 0 || !previousDay) return 'en 24 h';
  const since = formatSince(previousDay);
  return cryptos === 0 || since === 'desde ayer' ? since : `cripto en 24 h, skins ${since}`;
}

/**
 * Variación de las posiciones actuales: las criptomonedas en 24 h y las skins desde el último día
 * anterior con precios. Las compradas después cuentan desde su precio de compra.
 * Retorna null si aún no hay referencia.
 */
export function getDayChange(
  cryptos: CryptoInvestment[],
  skins: SkinInvestment[],
  previousDay: string | null,
  mode: ValuationMode
): DayChange | null {
  const positions = [
    ...cryptos.map((c) => ({
      type: 'crypto' as const,
      amount: c.amount,
      now: getCryptoValuationPrice(c.current_price_eur, mode),
      before:
        c.previous_price_eur === null
          ? null
          : getCryptoValuationPrice(c.previous_price_eur, mode),
    })),
    ...skins.map((s) => ({
      type: 'skin' as const,
      amount: s.amount,
      now: getSkinValuationPrice(s, mode),
      before:
        s.previous_price_eur === null
          ? null
          : mode === 'net'
          ? applySkinFee(s.previous_price_eur, s.price_source)
          : s.previous_price_eur,
    })),
  ];

  let valueNow = 0;
  let valueBefore = 0;
  let missing = 0;
  const counted = { crypto: 0, skin: 0 };
  for (const { type, amount, now, before } of positions) {
    if (before === null || now <= 0) {
      missing += 1;
      continue;
    }
    valueNow += now * amount;
    valueBefore += before * amount;
    counted[type] += 1;
  }
  if (valueBefore <= 0) return null;

  const eur = valueNow - valueBefore;
  return {
    eur,
    pct: (eur / valueBefore) * 100,
    reference: dayReference(counted.crypto, counted.skin, previousDay),
    missing,
  };
}
