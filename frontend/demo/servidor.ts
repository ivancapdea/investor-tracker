/** Lo que hace el servidor con cada petición, en el navegador y sobre la cartera inventada de datos.json. */
import type {
  AlertSettings,
  AlertsResponse,
  Aportacion,
  EditarAportacion,
  EditarInversion,
  EditarSaldoEstable,
  FechasCompra,
  NewsResponse,
  NuevaAlerta,
  NuevaInversion,
  NuevoTraspaso,
  PortfolioSnapshot,
  PriceHistoryResponse,
  RegistrarVenta,
  SaldoEstable,
  StablecoinSymbol,
} from '../src/types/api';
import {
  balancesOf,
  clean,
  coinPrice,
  contributionsOf,
  NET,
  percentage,
  portfolioOf,
  quoteOf,
  resolve,
  saleResult,
  samePlace,
  spelled,
  standing,
  today,
  transfersOf,
  type Flow,
  type Lot,
  type Move,
  type Portfolio,
  type Quote,
} from './cartera';

interface Movement {
  id: string;
  kind: string;
  lot_id: string;
  asset_type: 'crypto' | 'skin' | 'cash';
  recorded_at: string;
  group_id?: string;
  operation_on?: string;
  coin_id?: string;
  symbol?: string;
  market_hash_name?: string;
  wear?: string;
  quantity: number;
  unit_price?: number;
  currency?: 'USD' | 'EUR';
  fee_eur?: number;
  counterparty?: Flow['counterparty'];
  location?: string;
  destination?: string;
  received?: number;
  note?: string;
}

export interface Recorded {
  /** Día en que se grabó: todas las fechas se acercan a hoy lo mismo que él. */
  day: string;
  fx: number;
  movements: Movement[];
  balances: Portfolio['balances'];
  quotes: Omit<Quote, 'previousEur'>[];
  /** Precio de cada día, hasta hoy, de 'tipo/clave'. */
  histories: Record<string, number[]>;
  alerts: AlertsResponse;
  news: NewsResponse;
  snapshots: PortfolioSnapshot[];
}

export interface Reply {
  status: number;
  data: unknown;
}

const DAY = 864e5;
const UNSUPPORTED = 'Esto no funciona en la demo: necesita la aplicación instalada.';

/** Una petición rechazada, con su explicación. */
class Rejected extends Error {
  status: number;
  extra: object;
  constructor(status: number, detail: string, extra: object = {}) {
    super(detail);
    this.status = status;
    this.extra = extra;
  }
}

const written = (n: number) => String(n).replace('.', ',');
const newId = () => crypto.getRandomValues(new Uint32Array(4)).reduce((id, n) => id + n.toString(16).padStart(8, '0'), '');

export function createServer(recorded: Recorded) {
  const shift = Math.round((Date.parse(today()) - Date.parse(recorded.day)) / DAY);
  const moveDay = (day: string) => new Date(Date.parse(day) + shift * DAY).toISOString().slice(0, 10);
  const moveTime = (at: string) => new Date(Date.parse(at) + shift * DAY).toISOString().replace('.000Z', 'Z');
  const newsAge = Date.now() - Date.parse(recorded.news.updated_at!);

  const book = readBook(recorded, moveDay);
  let clock = recorded.movements.length;
  const alerts = structuredClone(recorded.alerts);
  for (const event of alerts.events) event.created_at = moveTime(event.created_at);

  /** Aplica la operación entera o, si algo no encaja, nada. */
  function write<T>(operation: () => T): T {
    const before = structuredClone(book);
    try {
      return operation();
    } catch (error) {
      Object.assign(book, before);
      throw error;
    }
  }

  const historySince = () => new Date(Date.parse(today()) - (recorded.snapshots.length - 1) * DAY).toISOString().slice(0, 10);
  const portfolio = () => portfolioOf(book, historySince());

  // -------------------------------------------------------------- compras y ventas

  function getLot(id: string): Lot {
    const lot = standing(book).find((l) => l.id === id);
    if (!lot) throw new Rejected(404, 'Esa compra ya no existe. Recarga la página.');
    return lot;
  }

  /** El activo con ese nombre. Uno que la demo no conoce vale siempre lo que costó. */
  function findQuote(type: Quote['type'], name: string, key: string, priceEur: number): Quote {
    const known = book.quotes.find((q) => q.type === type && q.name.toLowerCase() === name.toLowerCase());
    if (known) return known;
    const quote = { type, key, name, priceEur, previousEur: priceEur, steamEur: type === 'skin' ? priceEur : null, changes: {} };
    book.quotes.push(quote);
    return quote;
  }

  const skinName = (name: string, wear: string | null | undefined) =>
    wear && !/\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)/.test(name) ? `${name} (${wear})` : name;

  function buy(item: NuevaInversion) {
    const isCoin = item.tipo === 'crypto';
    const currency = isCoin ? (item.buy_currency ?? 'USD') : 'EUR';
    const marketName = item.market_hash_name?.trim() ?? null;
    const name = isCoin ? item.symbol!.trim().toUpperCase() : skinName(marketName!, item.wear);
    const priceEur = item.buy_price * (currency === 'USD' ? book.fx : 1);
    const lot: Lot = {
      id: newId(),
      at: clock++,
      type: item.tipo,
      key: findQuote(item.tipo, name, isCoin ? item.coin_id!.trim().toLowerCase() : name, priceEur).key,
      amount: item.amount,
      price: item.buy_price,
      currency,
      fee: item.fee_eur ?? 0,
      day: item.buy_date ?? null,
      newMoney: !!item.new_money,
      place: spelled(book, item.location?.trim()),
      wear: item.wear?.trim() || null,
      float: item.float_value ?? null,
      marketName,
      sales: [],
      lost: [],
      deletedAt: null,
    };
    book.lots.push(lot);
    if (item.balance) spend(item.balance.id, item.balance.amount);
    return { message: `Inversión de ${isCoin ? 'criptomoneda' : 'CS Skin'} registrada con éxito.`, warning: null, id: lot.id, tipo: lot.type };
  }

  function checkDates(lot: Lot) {
    const sold = lot.sales.find((sale) => lot.day && sale.day < lot.day);
    if (sold) throw new Rejected(400, `La fecha de compra no puede ser posterior a su venta del ${sold.day}.`);
  }

  const gains = (lot: Lot) => resolve(lot).sales.map((sale) => saleResult(lot, sale, book.fx).pnl);

  /** Aplica un cambio en unas compras y exige confirmarlo si altera el beneficio de sus ventas. */
  function correct(lots: Lot[], change: (lot: Lot) => void, isConfirmed: boolean | undefined) {
    const before = lots.map(gains);
    for (const lot of lots) {
      change(lot);
      checkDates(lot);
    }
    const after = lots.map(gains);
    const changed = lots.flatMap((_, i) => (before[i].some((pnl, j) => pnl.toFixed(2) !== after[i][j].toFixed(2)) ? [i] : []));
    if (isConfirmed || changed.length === 0) return;
    const total = (pnl: number[][]) => changed.flatMap((i) => pnl[i]).reduce((a, b) => a + b, 0);
    throw new Rejected(409, 'Este cambio modifica el beneficio de ventas ya registradas. No se ha guardado: hay que confirmarlo.', {
      code: 'confirm_sales_change',
      sales: changed.flatMap((i) => after[i]).length,
      pnl_before_eur: total(before),
      pnl_after_eur: total(after),
    });
  }

  function edit(id: string, changes: EditarInversion) {
    const lot = getLot(id);
    const shown = resolve(lot);
    const isCoin = lot.type === 'crypto';
    const change = () => {
      const cost = lot.currency === 'EUR' && isCoin ? lot.price / book.fx : lot.price;
      if (clean(cost) !== clean(changes.buy_price)) Object.assign(lot, { price: changes.buy_price, currency: isCoin ? 'USD' : 'EUR' });
      if (changes.buy_date !== undefined) lot.day = changes.buy_date;
      if (changes.new_money != null) lot.newMoney = changes.new_money;
      if (changes.wear !== undefined) lot.wear = changes.wear?.trim() || null;
      if (changes.float_value !== undefined) lot.float = changes.float_value;
      if (changes.market_hash_name?.trim()) lot.marketName = changes.market_hash_name.trim();
      const symbol = changes.symbol?.trim().toUpperCase() || quoteOf(book, lot.type, lot.key).name;
      const name = isCoin ? symbol : skinName(lot.marketName!, lot.wear);
      const { key } = findQuote(lot.type, name, isCoin ? changes.coin_id || lot.key : name, lot.price * (isCoin ? book.fx : 1));
      if (key !== lot.key && lot.lost.length > 0) {
        throw new Rejected(409, 'Un traspaso se llevó parte de esta compra como comisión: deshazlo antes de cambiar la moneda.');
      }
      lot.key = key;
      // El formulario enseña lo que queda de la compra; aquí se guarda entera
      const fee = changes.fee_eur === undefined ? shown.fee : (changes.fee_eur ?? 0);
      if (changes.amount === shown.amount && fee === shown.fee) return;
      lot.amount = clean(changes.amount + lot.amount - shown.amount);
      lot.fee = (fee * lot.amount) / resolve({ ...lot, fee: lot.amount }).fee;
    };
    correct([lot], change, changes.confirm_sales_change);
    return { message: `Inversión ${lot.type} actualizada correctamente.`, warning: null, id, tipo: lot.type };
  }

  function setDays({ fechas, confirm_sales_change }: FechasCompra) {
    const days = new Map(fechas.map((f) => [f.id, f.buy_date]));
    correct([...days.keys()].map(getLot), (lot) => void (lot.day = days.get(lot.id)!), confirm_sales_change);
    const message = days.size === 1 ? '1 fecha guardada.' : `${days.size} fechas guardadas.`;
    return { message, warning: null, cost_change_eur: 0 };
  }

  function sell(id: string, order: RegistrarVenta) {
    const lot = getLot(id);
    const held = resolve(lot).amount;
    const day = order.sold_on ?? today();
    if (order.amount_sold > held) {
      throw new Rejected(400, `La cantidad a vender (${written(order.amount_sold)}) supera la posición disponible (${written(held)}).`);
    }
    if (lot.day && day < lot.day) throw new Rejected(400, `La fecha de venta no puede ser anterior a la de compra (${lot.day}).`);
    const place = spelled(book, order.location);
    if (place) checkAmount(place, order.amount_sold, balancesOf(book, lot.key).get(place) ?? 0);
    const sale = {
      id: newId(),
      at: clock++,
      amount: order.amount_sold,
      price: order.sell_price,
      fee: order.fee_eur ?? 0,
      day,
      toBank: !!order.to_bank,
      place,
    };
    lot.sales.push(sale);
    const income = order.balance;
    if (income && 'id' in income) {
      const balance = getBalance(income.id);
      balance.amount = clean(balance.amount + income.amount);
    } else if (income) {
      addBalance(income.symbol, income.amount, income.location ?? null);
    }
    const { amount, sales } = resolve(lot);
    const { pnl, pct } = saleResult(lot, sales.find((s) => s.id === sale.id)!, book.fx);
    const label = lot.type === 'crypto' ? 'criptomoneda' : 'skin';
    return {
      message: `Venta de ${label} registrada con éxito.`,
      warning: null,
      trade_id: sale.id,
      pnl_eur: pnl,
      pnl_percentage: pct,
      remaining_amount: amount,
    };
  }

  function getSale(id: string) {
    const lot = book.lots.find((l) => l.sales.some((sale) => sale.id === id));
    if (!lot) throw new Rejected(404, 'Esa venta ya no existe. Puede que ya se haya deshecho o borrado.');
    return { lot, sale: resolve(lot).sales.find((sale) => sale.id === id)! };
  }

  function undoSale(id: string) {
    const { lot, sale } = getSale(id);
    lot.sales = lot.sales.filter((s) => s.id !== id);
    const { name } = quoteOf(book, lot.type, lot.key);
    return { message: `Venta deshecha: ${written(sale.amount)} u. de ${name}, de vuelta en su compra.`, id: lot.id, tipo: lot.type };
  }

  function forgetSale(id: string) {
    const { lot, sale } = getSale(id);
    if (sale.carried) {
      throw new Rejected(409, 'Esta venta carga con parte de la comisión de un traspaso y no se puede borrar sola: deshazla y corrige o elimina su compra.');
    }
    lot.sales = lot.sales.filter((s) => s.id !== id);
    lot.amount = clean(lot.amount - sale.amount);
    lot.fee -= sale.buyFee;
    if (!lot.amount) book.lots = book.lots.filter((l) => l !== lot);
    return { status: 'deleted', id };
  }

  function remove(id: string) {
    const lot = getLot(id);
    if (lot.sales.length > 0) {
      const count = lot.sales.length === 1 ? 'una venta' : `${lot.sales.length} ventas`;
      throw new Rejected(409, `Esta compra tiene ${count} y no se puede eliminar: deshaz antes las ventas en «Operaciones cerradas». Si solo tiene un dato mal, edítala.`);
    }
    lot.deletedAt = new Date().toISOString();
    return { message: 'Compra enviada a la papelera.', id, tipo: lot.type };
  }

  function fromTrash(id: string, isPurge: boolean) {
    const entry = [...book.lots, ...book.flows].find((e) => e.id === id && e.deletedAt);
    if (!entry) throw new Rejected(404, 'Ese registro ya no está en la papelera. Puede que se haya restaurado o eliminado.');
    const isFlow = 'kind' in entry;
    const name = isFlow
      ? `${entry.kind === 'deposit' ? 'Aportación' : 'Retirada'} en ${entry.symbol}`
      : `Compra de ${quoteOf(book, entry.type, entry.key).name}`;
    if (isPurge) {
      book.lots = book.lots.filter((l) => l !== entry);
      book.flows = book.flows.filter((f) => f !== entry);
    } else {
      entry.deletedAt = null;
    }
    const message = `${name} ${isPurge ? 'eliminada definitivamente' : 'restaurada'}.`;
    return { message, id, tipo: isFlow ? 'cash' : entry.type };
  }

  // -------------------------------------------------------------- monedas estables

  function getBalance(id: number) {
    const balance = book.balances.find((b) => b.id === id);
    if (!balance) throw new Rejected(404, 'Ese saldo de moneda estable ya no existe.');
    return balance;
  }

  function addBalance(symbol: StablecoinSymbol, amount: number, location: string | null) {
    const id = clock++;
    book.balances.push({ id, symbol, amount, location });
    return id;
  }

  function spend(id: number, amount: number) {
    const balance = getBalance(id);
    if (amount > balance.amount) {
      throw new Rejected(400, `El saldo de ${balance.symbol} es menor que lo que se quiere descontar. No se ha guardado nada.`);
    }
    balance.amount = clean(balance.amount - amount);
    book.balances = book.balances.filter((b) => b.amount > 0);
  }

  function recordDifference({ symbol, location }: { symbol: string; location?: string | null }, difference: number) {
    if (!difference) return;
    addFlow({
      kind: difference > 0 ? 'deposit' : 'withdrawal',
      day: today(),
      amount: Math.abs(clean(difference)),
      symbol,
      price: 1,
      price_currency: coinPrice(book, symbol) === 1 ? 'EUR' : 'USD',
      counterparty: 'bank',
      location,
    });
  }

  function newBalance(item: SaldoEstable) {
    const id = addBalance(item.symbol, item.amount, item.location ?? null);
    if (item.external) recordDifference(item, item.amount);
    return { id, message: `Saldo de ${item.symbol} guardado.` };
  }

  function editBalance(id: number, changes: EditarSaldoEstable) {
    const balance = getBalance(id);
    if (changes.external && changes.symbol !== balance.symbol) {
      throw new Rejected(400, 'Cambiar de moneda no es meter ni sacar dinero: guarda primero el cambio de moneda.');
    }
    if (changes.external) recordDifference(changes, changes.amount - balance.amount);
    Object.assign(balance, { symbol: changes.symbol, amount: changes.amount, location: changes.location ?? null });
    return { message: `Saldo de ${balance.symbol} actualizado.`, id };
  }

  function deleteBalance(id: number, isExternal: boolean) {
    const balance = getBalance(id);
    if (isExternal) recordDifference(balance, -balance.amount);
    book.balances = book.balances.filter((b) => b !== balance);
    return { message: `Saldo de ${balance.symbol} eliminado.`, id };
  }

  // -------------------------------------------------------------- aportaciones

  const flowFields = (item: Aportacion) => ({
    kind: item.kind,
    day: item.day ?? null,
    symbol: item.symbol ?? 'EUR',
    amount: item.amount,
    price: item.price ?? 1,
    price_currency: item.price_currency ?? ('EUR' as const),
    counterparty: item.counterparty,
    location: item.location ?? null,
    note: item.note ?? null,
  });
  const flowName = (item: Aportacion) => (item.kind === 'deposit' ? 'Aportación' : 'Retirada');

  function addFlow(item: Aportacion) {
    const flow: Flow = { ...flowFields(item), id: newId(), at: clock++, deletedAt: null };
    book.flows.push(flow);
    return { message: `${flowName(item)} guardada.`, id: flow.id, warning: null };
  }

  function getFlow(id: string) {
    const flow = book.flows.find((f) => f.id === id && !f.deletedAt);
    if (!flow) throw new Rejected(404, 'Esa aportación o retirada ya no existe.');
    return flow;
  }

  function editFlow(id: string, changes: EditarAportacion) {
    const flow = getFlow(id);
    if (flow.kind !== changes.kind) {
      throw new Rejected(400, 'Una aportación no se puede convertir en retirada, ni al revés: elimínala y apunta la otra.');
    }
    Object.assign(flow, flowFields(changes));
    return { message: `${flowName(changes)} actualizada.`, id, warning: null };
  }

  function deleteFlow(id: string) {
    getFlow(id).deletedAt = new Date().toISOString();
    return { message: 'Movimiento enviado a la papelera.', id };
  }

  // -------------------------------------------------------------- traspasos

  function checkAmount(place: string | null, amount: number, there: number) {
    if (amount > there) {
      throw new Rejected(400, `${place ? `En ${place}` : 'Sin ubicar'} solo hay ${written(there)}. No se ha guardado nada.`);
    }
  }

  const stableAt = (symbol: string, place: string | null) =>
    book.balances.filter((b) => b.symbol === symbol && samePlace(b.location, place));
  const totalOf = (balances: Portfolio['balances']) => clean(balances.reduce((total, b) => total + b.amount, 0));

  function takeStable(symbol: string, place: string | null, amount: number) {
    for (const balance of stableAt(symbol, place)) {
      const taken = Math.min(balance.amount, amount);
      balance.amount = clean(balance.amount - taken);
      amount = clean(amount - taken);
    }
    book.balances = book.balances.filter((b) => b.amount > 0);
  }

  function putStable(symbol: string, place: string | null, amount: number) {
    const [balance] = stableAt(symbol, place);
    if (balance) balance.amount = clean(balance.amount + amount);
    else addBalance(symbol as StablecoinSymbol, amount, place);
  }

  /** La comisión sale de la compra más antigua que puede pagarla y conservar algo o, si no, de todas. */
  function chargeFee(transfer: Move, fee: number) {
    const lots = standing(book)
      .filter((lot) => lot.type === 'crypto' && lot.key === transfer.key)
      .map((lot) => ({ lot, amount: resolve(lot).amount }))
      .filter(({ amount }) => amount > 0)
      .sort((a, b) => (a.lot.day ?? '9999').localeCompare(b.lot.day ?? '9999') || a.lot.at - b.lot.at);
    const held = lots.reduce((total, { amount }) => total + amount, 0);
    if (fee >= held) throw new Rejected(400, 'La comisión no puede llevarse todas las unidades.');
    const payer = lots.find(({ amount }) => amount > fee);
    for (const { lot, amount } of payer ? [payer] : lots) {
      lot.lost.push({ transfer: transfer.id, at: clock++, amount: payer ? fee : clean((fee * amount) / held) });
    }
  }

  function move(order: NuevoTraspaso) {
    const { asset_type: type, asset_key: key, sent, received } = order;
    const origin = spelled(book, order.origin);
    const destination = spelled(book, order.destination.trim())!;
    if (origin && samePlace(origin, destination)) throw new Rejected(400, 'Un traspaso va de un lugar a otro distinto.');
    if (received > sent) throw new Rejected(400, 'De un traspaso no puede llegar más de lo que ha salido, ni nada.');
    checkAmount(origin, sent, type === 'cash' ? totalOf(stableAt(key, origin)) : (balancesOf(book, key).get(origin) ?? 0));
    const transfer: Move = { id: newId(), at: clock++, type, key, day: order.day ?? today(), sent, received, origin, destination };
    const fee = clean(sent - received);
    if (type === 'cash') {
      takeStable(key, origin, sent);
      putStable(key, destination, received);
    } else if (fee > 0) {
      chargeFee(transfer, fee);
    }
    book.moves.push(transfer);
    return { id: transfer.id, message: origin ? 'Traspaso guardado.' : 'Lugar guardado.' };
  }

  function undoMove(id: string) {
    const transfer = book.moves.find((m) => m.id === id);
    if (!transfer) throw new Rejected(404, 'Ese traspaso ya no existe. Puede que ya se haya deshecho.');
    const { type, key, origin, destination, sent, received } = transfer;
    const movedSince = `Lo que llegó a ${destination} con este traspaso ya se ha movido o vendido: deshaz antes lo posterior.`;
    const drop = () => void (book.moves = book.moves.filter((m) => m.id !== id));
    if (type === 'cash') {
      if (totalOf(stableAt(key, destination)) < received) throw new Rejected(409, movedSince);
      takeStable(key, destination, received);
      putStable(key, origin, sent);
      drop();
      return { id, message: `Traspaso de ${key} deshecho.` };
    }
    const expected = balancesOf(book, key);
    const add = (place: string, amount: number) => expected.set(place, clean((expected.get(place) ?? 0) + amount));
    add(destination, -received);
    if (origin) add(origin, sent);
    for (const lot of book.lots.filter((l) => l.lost.some((lost) => lost.transfer === id))) {
      const before = gains(lot);
      lot.lost = lot.lost.filter((lost) => lost.transfer !== id);
      if (gains(lot).some((pnl, i) => pnl.toFixed(2) !== before[i].toFixed(2))) {
        throw new Rejected(409, 'La comisión de este traspaso ya cuenta en el beneficio de una venta posterior: deshaz antes la venta.');
      }
    }
    drop();
    const after = balancesOf(book, key);
    const names = [...new Set([...expected.keys(), ...after.keys()])].filter((name) => name !== null);
    if (names.some((name) => Math.abs((expected.get(name) ?? 0) - (after.get(name) ?? 0)) > 1e-9)) {
      throw new Rejected(409, movedSince);
    }
    return { id, message: `Traspaso de ${quoteOf(book, 'crypto', key).name} deshecho.` };
  }

  // -------------------------------------------------------------- lo demás

  function history(type: string, key: string): PriceHistoryResponse {
    if (!portfolio().assets.some((a) => a.asset_type === type && a.asset_key === key)) {
      throw new Rejected(404, 'Ese activo no está en tu cartera.');
    }
    const prices = recorded.histories[`${type}/${key}`] ?? [];
    const rate = NET[type === 'crypto' ? 'crypto' : 'csfloat'];
    return {
      points: prices.map((price, i) => {
        const day = new Date(Date.parse(today()) - (prices.length - 1 - i) * DAY).toISOString().slice(0, 10);
        return [day, price, price * rate];
      }),
      sources: prices.length > 0 ? ['app'] : [],
    };
  }

  /** El valor de cada día; el de hoy, con lo que se haya cambiado en la demo. */
  function snapshots(limit: number): PortfolioSnapshot[] {
    const days = recorded.snapshots.map((s) => ({ ...s, date: moveDay(s.date) }));
    const last = days.at(-1)!;
    const { gross, realized_pnl_eur } = portfolio().summary;
    Object.assign(last, {
      ...gross.total,
      min_value_eur: Math.min(last.min_value_eur, gross.total.total_value_eur),
      max_value_eur: Math.max(last.max_value_eur, gross.total.total_value_eur),
      crypto_value_eur: gross.crypto.total_value_eur,
      skins_value_eur: gross.skins.total_value_eur,
      realized_pnl_eur,
    });
    for (const [name, value] of Object.entries(last)) {
      if (typeof value === 'number' && name !== 'pnl_percentage') Object.assign(last, { [name]: Number(value.toFixed(2)) });
    }
    // Como en el servidor, de las cifras ya redondeadas
    last.pnl_eur = last.total_value_eur - last.total_invested_eur;
    last.pnl_percentage = percentage(last.pnl_eur, last.total_invested_eur);
    return days.slice(-limit);
  }

  function alertList(): AlertsResponse {
    const assets = portfolio()
      .assets.map(({ asset_type, asset_key, asset_name, gross }) => ({ asset_type, asset_key, asset_name, price_eur: gross.price_eur }))
      .sort((a, b) => a.asset_type.localeCompare(b.asset_type) || a.asset_name.toLowerCase().localeCompare(b.asset_name.toLowerCase()));
    const priceOf = (type: string, key: string) =>
      assets.find((a) => a.asset_type === type && a.asset_key === key)?.price_eur ?? null;
    return {
      ...alerts,
      unread: alerts.events.filter((e) => !e.is_read).length,
      alerts: alerts.alerts
        .map((a) => ({ ...a, price_eur: priceOf(a.asset_type, a.asset_key) }))
        .sort((a, b) => a.asset_name.localeCompare(b.asset_name) || a.target_eur - b.target_eur),
      assets,
    };
  }

  function addAlert(item: NuevaAlerta) {
    const asset = alertList().assets.find((a) => a.asset_type === item.asset_type && a.asset_key === item.asset_key);
    if (!asset) throw new Rejected(404, 'Ese activo no está en tu cartera o aún no tiene cotización.');
    if (item.target_eur === asset.price_eur) {
      throw new Rejected(400, 'Ese es el precio actual. Indica uno más alto o más bajo.');
    }
    if (alerts.alerts.some((a) => a.asset_key === item.asset_key && a.target_eur === item.target_eur)) {
      throw new Rejected(400, 'Ya tienes una alerta igual.');
    }
    const id = clock++;
    alerts.alerts.push({ ...asset, ...item, id, direction: item.target_eur > asset.price_eur ? 'up' : 'down' });
    return { message: `Alerta de ${asset.asset_name} creada.`, id };
  }

  function deleteAlert(id: number) {
    alerts.alerts = alerts.alerts.filter((a) => a.id !== id);
    return { message: 'Alerta eliminada.', id };
  }

  function news(): NewsResponse {
    const later = (at: string | null) => at && new Date(Date.parse(at) + newsAge).toISOString();
    return {
      ...recorded.news,
      updated_at: later(recorded.news.updated_at),
      items: recorded.news.items.map((item) => ({ ...item, published_at: later(item.published_at)! })),
      sources: recorded.news.sources.map((s) => ({ ...s, last_success_at: later(s.last_success_at), retry_at: null })),
    };
  }

  /** Cada operación con su ruta: lo que va entre paréntesis llega en args. */
  const routes: [method: string, path: RegExp, status: number, run: (args: string[], body: never, params: URLSearchParams) => unknown][] = [
    ['GET', /^inversiones$/, 200, portfolio],
    ['POST', /^inversiones$/, 201, (_, body: NuevaInversion) => buy(body)],
    ['PUT', /^inversiones\/fechas-compra$/, 200, (_, body: FechasCompra) => setDays(body)],
    ['PUT', /^inversiones\/\w+\/(\w+)$/, 200, ([id], body: EditarInversion) => edit(id, body)],
    ['DELETE', /^inversiones\/\w+\/(\w+)$/, 200, ([id]) => remove(id)],
    ['POST', /^inversiones\/\w+\/(\w+)\/vender$/, 200, ([id], body: RegistrarVenta) => sell(id, body)],
    ['POST', /^realized-trades\/(\w+)\/deshacer$/, 200, ([id]) => undoSale(id)],
    ['DELETE', /^realized-trades\/(\w+)$/, 200, ([id]) => forgetSale(id)],
    ['POST', /^papelera\/(\w+)\/restaurar$/, 200, ([id]) => fromTrash(id, false)],
    ['DELETE', /^papelera\/(\w+)$/, 200, ([id]) => fromTrash(id, true)],
    ['POST', /^estables$/, 201, (_, body: SaldoEstable) => newBalance(body)],
    ['PUT', /^estables\/(\d+)$/, 200, ([id], body: EditarSaldoEstable) => editBalance(Number(id), body)],
    ['DELETE', /^estables\/(\d+)$/, 200, ([id], _, params) => deleteBalance(Number(id), params.get('external') === 'true')],
    ['GET', /^aportaciones$/, 200, () => contributionsOf(book)],
    ['POST', /^aportaciones$/, 201, (_, body: Aportacion) => addFlow(body)],
    ['PUT', /^aportaciones\/(\w+)$/, 200, ([id], body: EditarAportacion) => editFlow(id, body)],
    ['DELETE', /^aportaciones\/(\w+)$/, 200, ([id]) => deleteFlow(id)],
    ['GET', /^traspasos$/, 200, () => ({ transfers: transfersOf(book) })],
    ['POST', /^traspasos$/, 201, (_, body: NuevoTraspaso) => move(body)],
    ['POST', /^traspasos\/(\w+)\/deshacer$/, 200, ([id]) => undoMove(id)],
    ['GET', /^alertas$/, 200, alertList],
    ['POST', /^alertas$/, 201, (_, body: NuevaAlerta) => addAlert(body)],
    ['DELETE', /^alertas\/(\d+)$/, 200, ([id]) => deleteAlert(Number(id))],
    ['PUT', /^alertas\/ajustes$/, 200, (_, body: AlertSettings) => {
      alerts.settings = body;
      return { message: 'Ajustes guardados.' };
    }],
    ['POST', /^alertas\/leidos$/, 200, () => {
      for (const event of alerts.events) event.is_read = true;
      return { message: 'Avisos leídos.' };
    }],
    ['GET', /^noticias$/, 200, news],
    ['GET', /^snapshots$/, 200, (_args, _body, params) => snapshots(Number(params.get('limit') ?? 365))],
    ['GET', /^historico$/, 200, (_args, _body, params) => history(params.get('asset_type')!, params.get('asset_key')!)],
  ];

  return function request(method: string, path: string, body: unknown, params: URLSearchParams): Reply {
    for (const [verb, pattern, status, run] of routes) {
      const match = verb === method && pattern.exec(path.replace(/^\/api\//, ''));
      if (!match) continue;
      try {
        return { status, data: write(() => run(match.slice(1), body as never, params)) };
      } catch (error) {
        if (error instanceof Rejected) return { status: error.status, data: { detail: error.message, ...error.extra } };
        throw error;
      }
    }
    return { status: 501, data: { detail: UNSUPPORTED } };
  };
}

/** La cartera tal como se grabó, con sus fechas acercadas a hoy. */
function readBook(recorded: Recorded, moveDay: (day: string) => string): Portfolio {
  const book: Portfolio = { fx: recorded.fx, quotes: [], lots: [], moves: [], flows: [], balances: structuredClone(recorded.balances) };
  book.quotes = recorded.quotes.map((q) => ({ ...q, previousEur: recorded.histories[`${q.type}/${q.key}`].at(-2)! }));
  const inOrder = [...recorded.movements].sort((a, b) => a.recorded_at.localeCompare(b.recorded_at));
  const lotOf = (m: Movement) => book.lots.find((lot) => lot.id === m.lot_id)!;
  inOrder.forEach((m, at) => {
    const day = m.operation_on ? moveDay(m.operation_on) : null;
    const base = { id: m.id, at, amount: m.quantity, price: m.unit_price ?? 0, fee: m.fee_eur ?? 0 };
    const key = () => book.quotes.find((q) => (m.coin_id ? q.name === m.symbol : q.name === m.market_hash_name || q.name === `${m.market_hash_name} (${m.wear})`))!.key;
    if (m.kind === 'purchase') {
      book.lots.push({
        ...base,
        type: m.asset_type as Lot['type'],
        key: key(),
        currency: m.currency!,
        day,
        newMoney: !!m.counterparty,
        place: m.location ?? null,
        wear: m.wear ?? null,
        float: null,
        marketName: m.market_hash_name ?? null,
        sales: [],
        lost: [],
        deletedAt: null,
      });
    } else if (m.kind === 'sale') {
      lotOf(m).sales.push({ ...base, day: day!, toBank: !!m.counterparty, place: m.location ?? null });
    } else if (m.kind === 'transfer' && m.lot_id === m.id) {
      const type = m.asset_type as Move['type'];
      const { id, quantity: sent, received, location, destination } = m;
      book.moves.push({ id, at, type, key: type === 'cash' ? m.symbol! : key(), day: day!, sent, received: received!, origin: location ?? null, destination: destination! });
    } else if (m.kind === 'transfer') {
      lotOf(m).lost.push({ transfer: m.group_id!, at, amount: m.quantity });
    } else {
      book.flows.push({
        id: m.id,
        at,
        amount: m.quantity,
        price: m.unit_price!,
        kind: m.kind as Flow['kind'],
        day,
        symbol: m.symbol!,
        price_currency: m.currency!,
        counterparty: m.counterparty!,
        location: m.location ?? null,
        note: m.note ?? null,
        deletedAt: null,
      });
    }
  });
  return book;
}
