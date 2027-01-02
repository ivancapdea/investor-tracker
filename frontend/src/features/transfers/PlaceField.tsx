import { NEW_PLACE } from './usePlaceField';

interface PlaceFieldProps {
  id: string;
  label: string;
  names: string[];
  optional?: string;
  choice: string;
  typed: string;
  onChoose: (choice: string) => void;
  onType: (name: string) => void;
}

export function PlaceField({ id, label, names, optional, choice, typed, onChoose, onType }: PlaceFieldProps) {
  return (
    <>
      <div>
        <label htmlFor={id} className="field-label">
          {label}
        </label>
        <select id={id} className="field cursor-pointer" value={choice} onChange={(e) => onChoose(e.target.value)}>
          {optional !== undefined && <option value="">{optional}</option>}
          {names.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
          <option value={NEW_PLACE}>Lugar nuevo…</option>
        </select>
      </div>
      {choice === NEW_PLACE && (
        <div>
          <label htmlFor={`${id}-new`} className="field-label">
            Nombre del lugar
          </label>
          <input
            id={`${id}-new`}
            type="text"
            maxLength={40}
            placeholder="KuCoin, Ledger…"
            value={typed}
            onChange={(e) => onType(e.target.value)}
            className="field"
          />
        </div>
      )}
    </>
  );
}
