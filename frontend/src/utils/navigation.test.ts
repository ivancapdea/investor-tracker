import { beforeEach, describe, expect, test } from 'vitest';
import { createNavigation, type AssetRef } from './navigation';

const BTC: AssetRef = { type: 'crypto', key: 'bitcoin' };
const CASE: AssetRef = { type: 'skin', key: 'AK-47 | Redline (Field-Tested)' };

/** Una pestaña del navegador: su historial, su dirección y hasta dónde se ha bajado. */
function fakeTab(hash = '') {
  const listeners = new Set<() => void>();
  let entries: { hash: string; state: unknown }[] = [{ hash, state: null }];
  let index = 0;
  let pendingBack = 0;
  const entry = (state: unknown, url: string) => ({ hash: url.startsWith('#') ? url : '', state });
  const tab = {
    scrollY: 0,
    location: {
      pathname: '/',
      search: '',
      get hash() {
        return entries[index].hash;
      },
    },
    history: {
      scrollRestoration: 'auto',
      get state() {
        return entries[index].state;
      },
      pushState(state: unknown, _: string, url: string) {
        entries = [...entries.slice(0, index + 1), entry(state, url)];
        index += 1;
      },
      replaceState(state: unknown, _: string, url: string) {
        entries[index] = entry(state, url);
      },
      back: () => void (pendingBack += 1),
    },
    addEventListener: (_: string, listener: () => void) => void listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) => void listeners.delete(listener),
    scrollTo: (_: number, y: number) => void (tab.scrollY = y),
  };
  return {
    window: tab as unknown as Window,
    tab,
    listeners,
    hashes: () => entries.map((e) => e.hash),
    /** El navegador va atrás después, no dentro de history.back(). */
    settle() {
      for (; pendingBack > 0; pendingBack -= 1) this.pressBack();
    },
    pressBack() {
      if (index === 0) throw new Error('Se ha salido de la aplicación');
      index -= 1;
      listeners.forEach((notify) => notify());
    },
  };
}

let browser: ReturnType<typeof fakeTab>;
let nav: ReturnType<typeof createNavigation>;

function open(hash = '') {
  browser = fakeTab(hash);
  nav = createNavigation(browser.window);
  // Como en la página: al cambiar de vista se recoloca
  nav.subscribe(nav.restoreScroll);
}
const view = () => {
  const { asset, isNews } = nav.getRoute();
  return [asset?.key ?? null, isNews];
};

beforeEach(() => open());

describe('la dirección dice qué se ve', () => {
  test.each([
    ['', null, false],
    ['#/noticias', null, true],
    ['#/activo/crypto/bitcoin', 'bitcoin', false],
    ['#/activo/skin/AK-47%20%7C%20Redline%20(Field-Tested)', 'AK-47 | Redline (Field-Tested)', false],
    ['#/activo/otro/bitcoin', null, false],
    ['#/activo/skin/%E0%A4%A', null, false],
  ])('«%s»', (hash, key, isNews) => {
    open(hash);
    expect(view()).toEqual([key, isNews]);
  });

  test('un nombre con espacios y barras se recupera entero al recargar', () => {
    nav.openAsset(CASE);
    expect(createNavigation(browser.window).getRoute().asset).toEqual(CASE);
  });
});

describe('fichas', () => {
  test('Atrás cierra la ficha y vuelve al mismo punto de la lista', () => {
    browser.tab.scrollY = 700;
    nav.openAsset(BTC);
    expect([view(), browser.tab.scrollY]).toEqual([['bitcoin', false], 0]);
    browser.pressBack();
    expect([view(), browser.tab.scrollY]).toEqual([[null, false], 700]);
  });

  test('de una ficha a otra, Atrás sigue llevando a la lista', () => {
    nav.openAsset(BTC);
    nav.openAsset(CASE);
    expect(view()).toEqual([CASE.key, false]);
    browser.pressBack();
    expect(view()).toEqual([null, false]);
  });

  test('cerrar dos veces seguidas no sale de la aplicación', () => {
    nav.openAsset(BTC);
    nav.closeAsset();
    nav.closeAsset();
    browser.settle();
    expect(view()).toEqual([null, false]);
  });

  test('una ficha abierta por su dirección se cierra sin salir', () => {
    open('#/activo/crypto/bitcoin');
    nav.closeAsset();
    browser.settle();
    expect([view(), browser.hashes()]).toEqual([[null, false], ['']]);
  });
});

describe('noticias', () => {
  test('se abren desde arriba y Atrás vuelve a la lista donde estaba', () => {
    browser.tab.scrollY = 300;
    nav.openNews();
    expect([view(), browser.tab.scrollY]).toEqual([[null, true], 0]);
    browser.pressBack();
    expect([view(), browser.tab.scrollY]).toEqual([[null, false], 300]);
  });

  test('una ficha abierta desde Noticias vuelve a Noticias, al mismo punto', () => {
    nav.openNews();
    browser.tab.scrollY = 450;
    nav.openAsset(BTC);
    expect(view()).toEqual(['bitcoin', true]);
    nav.closeAsset();
    browser.settle();
    expect([view(), browser.tab.scrollY]).toEqual([[null, true], 450]);
  });

  test('pulsar Noticias con su ficha abierta la cierra', () => {
    nav.openNews();
    nav.openAsset(BTC);
    nav.openNews();
    browser.settle();
    expect([view(), browser.hashes().length]).toEqual([[null, true], 3]);
  });

  test('desde una ficha de la lista, Atrás lleva a la lista y no a la ficha', () => {
    nav.openAsset(BTC);
    nav.openNews();
    browser.pressBack();
    expect(view()).toEqual([null, false]);
  });

  test('desde una ficha abierta por su dirección, también', () => {
    open('#/activo/crypto/bitcoin');
    nav.openNews();
    browser.pressBack();
    expect(view()).toEqual([null, false]);
  });
});

describe('pestañas de la cartera', () => {
  test('desde Noticias se ven desde arriba', () => {
    browser.tab.scrollY = 300;
    nav.openNews();
    nav.showList();
    browser.settle();
    expect([view(), browser.tab.scrollY]).toEqual([[null, false], 0]);
  });

  test('desde una ficha de Noticias también se llega a la lista', () => {
    nav.openNews();
    nav.openAsset(BTC);
    nav.showList();
    browser.settle();
    expect(view()).toEqual([null, false]);
  });

  test('en la lista no tocan el historial ni la posición', () => {
    browser.tab.scrollY = 300;
    nav.showList();
    expect([browser.hashes(), browser.tab.scrollY]).toEqual([[''], 300]);
  });
});

test('al dejar de usarla no queda escuchando', () => {
  const other = createNavigation(browser.window);
  const stops = [other.subscribe(() => {}), other.subscribe(() => {})];
  const before = browser.listeners.size;
  stops.forEach((stop) => stop());
  expect([before, browser.listeners.size]).toEqual([2, 1]); // la de open() sigue
});
