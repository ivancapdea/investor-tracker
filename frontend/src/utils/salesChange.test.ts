import { AxiosError, type AxiosResponse } from 'axios';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { salesChangeQuestion, saveConfirmingSales } from './salesChange';

const change = { sales: 2, pnl_before_eur: 88, pnl_after_eur: 133.5 };
const rejection = (data: object) =>
  new AxiosError('409', undefined, undefined, undefined, { status: 409, data } as AxiosResponse);

afterEach(() => vi.unstubAllGlobals());

const answer = (value: boolean) => {
  const confirm = vi.fn(() => value);
  vi.stubGlobal('window', { confirm });
  return confirm;
};

describe('cambio en ventas ya registradas', () => {
  it('enseña el antes y el después', () => {
    const text = salesChangeQuestion(change, false).replace(/\s/g, ' ');
    expect(text).toContain('de 2 ventas ya registradas: pasa de 88,00 € a 133,50 €.');
    expect(salesChangeQuestion({ ...change, sales: 1 }, false)).toContain('de 1 venta ya registrada:');
  });

  it('no enseña los importes en modo privado', () => {
    expect(salesChangeQuestion(change, true)).not.toMatch(/88|133/);
  });

  it('solo lo repite confirmado si el usuario acepta', async () => {
    const save = (confirmed: boolean) =>
      confirmed
        ? Promise.resolve('guardado')
        : Promise.reject(rejection({ code: 'confirm_sales_change', ...change }));
    answer(true);
    expect(await saveConfirmingSales(save, false)).toBe('guardado');
    answer(false);
    expect(await saveConfirmingSales(save, false)).toBeNull();
  });

  it('no pregunta por ningún otro error', async () => {
    const confirm = answer(true);
    const other = rejection({ detail: 'Los datos han cambiado.' });
    await expect(saveConfirmingSales(() => Promise.reject(other), false)).rejects.toBe(other);
    expect(confirm).not.toHaveBeenCalled();
  });
});
