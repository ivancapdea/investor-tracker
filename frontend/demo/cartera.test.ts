import { expect, test, vi } from 'vitest';
import type { ContributionsResponse, PortfolioResponse, TransfersResponse } from '../src/types/api';
import datos from './datos.json';
import esperado from './esperado.json';
import { createServer, type Recorded } from './servidor';

interface Step {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
  id: string | number | null;
  status: number;
  after: unknown;
}

const recorded = datos as unknown as Recorded;
const steps = esperado.steps as Step[];
/** Lo que cambia en cada grabación sin ser una cifra. */
const IGNORED = ['id', 'version', 'prices_updated_at', 'last_backup_at', 'float_value'];

/** Compara cifras con la precisión de los cienmilésimas: el servidor usa decimales exactos. */
function expectSame(actual: unknown, wanted: unknown, where: string): void {
  if (typeof wanted === 'number' && typeof actual === 'number') {
    if (Math.abs(actual - wanted) > 1e-5) throw new Error(`${where}: ${actual} en lugar de ${wanted}`);
  } else if (Array.isArray(wanted)) {
    expect((actual as unknown[])?.length, where).toBe(wanted.length);
    wanted.forEach((item, i) => expectSame((actual as unknown[])[i], item, `${where}[${i}]`));
  } else if (wanted && typeof wanted === 'object') {
    for (const [key, value] of Object.entries(wanted)) {
      if (!IGNORED.includes(key)) expectSame((actual as Record<string, unknown>)?.[key], value, `${where}.${key}`);
    }
  } else {
    expect(actual ?? null, where).toBe(wanted);
  }
}

function start() {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date(`${recorded.day}T12:00:00`) });
  const request = createServer(recorded);
  const get = <T>(path: string) => request('GET', path, null, new URLSearchParams()).data as T;
  /** Lo mismo que figures() en grabar.py. */
  const figures = () => {
    const data = get<PortfolioResponse>('/api/inversiones');
    return {
      summary: data.summary,
      real_return: data.real_return,
      places: data.places,
      known_places: data.known_places,
      lots: [...data.cryptos, ...data.skins].map((lot) => ({ name: lot.asset_name, ...lot })),
      stablecoins: data.stablecoins.map((c) => [c.symbol, c.location, c.amount]),
      trades: data.realized_trades.map((t) => [t.asset_name, t.amount_sold, t.pnl_eur, t.fees_eur]),
      trash: data.trash.map((t) => [t.asset_name, t.amount]),
      flows: get<ContributionsResponse>('/api/aportaciones').flows.map((f) => [f.kind, f.amount, f.value_eur]),
      transfers: get<TransfersResponse>('/api/traspasos').transfers.map((t) => [t.symbol, t.sent, t.fee, t.origin, t.destination]),
    };
  };
  return { request, get, figures };
}

test('la cartera es la misma que enseña el servidor', () => {
  const { get, figures } = start();
  expectSame(get('/api/inversiones'), esperado.portfolio, 'cartera');
  expectSame(figures(), esperado.start, 'inicio');
  expectSame(get('/api/alertas'), recorded.alerts, 'alertas');
  expectSame(get('/api/snapshots'), recorded.snapshots, 'días');
});

test('cada operación deja las mismas cifras que en el servidor', () => {
  const { request, figures } = start();
  const ids = new Map<string, string>();
  steps.forEach(({ method, path, body, id, status, after }, i) => {
    const where = `${i}. ${method} ${path}`;
    const ownPath = path.replace(/\w{32}/g, (found) => ids.get(found) ?? found);
    const params = new URLSearchParams(method === 'DELETE' ? (body as Record<string, string>) : {});
    const reply = request(method, ownPath, body, params);
    expect(reply.status, `${where}: ${JSON.stringify(reply.data)}`).toBe(status);
    const made = reply.data as { id?: string; trade_id?: string };
    if (id) ids.set(String(id), String(made.trade_id ?? made.id));
    expectSame(figures(), after, where);
  });
});

test('otro día, todas las fechas se acercan a hoy', () => {
  start();
  vi.setSystemTime(Date.now() + 40 * 864e5);
  const request = createServer(recorded);
  const { data } = request('GET', '/api/snapshots', null, new URLSearchParams());
  expect((data as { date: string }[]).at(-1)!.date).toBe(new Date().toISOString().slice(0, 10));
  const trades = (request('GET', '/api/inversiones', null, new URLSearchParams()).data as PortfolioResponse).realized_trades;
  const before = esperado.portfolio.realized_trades;
  expect(Date.parse(trades[0].sold_at!) - Date.parse(before[0].sold_at)).toBe(40 * 864e5);
});

test('lo que necesita la aplicación instalada lo dice', () => {
  const reply = start().request('GET', '/api/export/json', null, new URLSearchParams());
  expect(reply).toMatchObject({ status: 501, data: { detail: expect.stringContaining('demo') } });
});
