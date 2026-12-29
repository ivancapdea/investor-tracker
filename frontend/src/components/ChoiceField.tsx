import type { ReactNode } from 'react';

interface Choice<T extends string> {
  value: T;
  label: string;
  hint: string;
}

interface ChoiceFieldProps<T extends string> {
  id: string;
  question: string;
  choices: readonly Choice<T>[];
  /** Vacío mientras no se ha elegido: ninguna opción se da por supuesta. */
  value: T | '';
  onChange: (value: T) => void;
  /** Lo que depende de la respuesta. */
  children?: ReactNode;
}

/** Pregunta con pocas respuestas, todas a la vista. */
export function ChoiceField<T extends string>({
  id,
  question,
  choices,
  value,
  onChange,
  children,
}: ChoiceFieldProps<T>) {
  return (
    <fieldset className="p-3 rounded-xl border border-zinc-800 bg-zinc-950/60">
      <legend className="px-1 text-xs font-medium text-zinc-300">{question}</legend>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {choices.map((choice) => (
          <div
            key={choice.value}
            className="flex items-start gap-2 px-2.5 py-2 rounded-lg border border-zinc-800 has-checked:border-emerald-500/50 has-checked:bg-emerald-500/10 transition-colors"
          >
            <input
              id={`${id}-${choice.value}`}
              type="radio"
              name={id}
              checked={value === choice.value}
              onChange={() => onChange(choice.value)}
              className="mt-0.5 accent-emerald-500 cursor-pointer"
            />
            <label htmlFor={`${id}-${choice.value}`} className="flex-1 cursor-pointer">
              <span className="block text-xs font-semibold text-zinc-100">{choice.label}</span>
              <span className="block text-2xs text-zinc-400">{choice.hint}</span>
            </label>
          </div>
        ))}
      </div>
      {children}
    </fieldset>
  );
}
