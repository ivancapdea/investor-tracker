import { useState } from 'react';

/** Valor de la opción para escribir otro: ningún lugar se puede llamar así. */
export const NEW_PLACE = ' ';

/** El lugar elegido de una lista o uno nuevo. Con `optional` se puede dejar sin indicar. */
export function usePlaceField(names: string[], initial: string, optional?: string) {
  const [chosen, setChosen] = useState<string | null>(null);
  const [typed, setTyped] = useState('');
  const isOffered = (name: string) => name === NEW_PLACE || names.includes(name) || (optional !== undefined && name === '');
  const wanted = chosen ?? initial;
  const choice = isOffered(wanted) ? wanted : optional !== undefined ? '' : (names[0] ?? NEW_PLACE);
  return {
    place: (choice === NEW_PLACE ? typed.trim() : choice) || null,
    isMissing: choice === NEW_PLACE && !typed.trim(),
    reset: () => {
      setChosen(null);
      setTyped('');
    },
    fields: { names, optional, choice, typed, onChoose: setChosen, onType: setTyped },
  };
}
