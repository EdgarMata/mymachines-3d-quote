import { type ReactNode, useId, useState } from "react";
import { type NumberRule, readNumber } from "./configurationFields";

export function SettingsField({ label, unit, hint, invalid, children }: {
  label: string;
  unit?: string;
  hint?: string;
  invalid?: boolean;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode;
}) {
  const id = useId();
  const describedBy = [unit && `${id}-unit`, hint && `${id}-hint`].filter(Boolean).join(" ");
  return <div className="settings-field">
    <label htmlFor={id}>{label}</label>
    <div className="settings-input">
      {children({ id, "aria-describedby": describedBy || undefined, "aria-invalid": invalid || undefined })}
      {unit && <span className="settings-unit" id={`${id}-unit`}>{unit}</span>}
    </div>
    {hint && <small id={`${id}-hint`}>{hint}</small>}
  </div>;
}

export function NumberField({ label, unit, value, onChange, rule, exponentShift, showErrors, hint }: {
  label: string;
  unit: string;
  value: string;
  onChange: (value: string) => void;
  rule?: NumberRule;
  exponentShift?: number;
  showErrors: boolean;
  hint?: string;
}) {
  const [visited, setVisited] = useState(false);
  const invalid = (visited || showErrors) && readNumber(value, rule, exponentShift) === undefined;
  const range = rule?.exclusiveMaximum ? `from 0 to less than ${rule.maximum}`
    : rule?.maximum !== undefined ? `greater than 0 and at most ${rule.maximum}`
    : rule?.positive ? "greater than 0" : "of 0 or greater";
  return <SettingsField label={label} unit={unit} invalid={invalid}
    hint={invalid ? `Enter a finite number ${range}.` : hint}>
    {props => <input {...props} type="text" inputMode="decimal" autoComplete="off" required
      value={value} onBlur={() => setVisited(true)} onChange={event => onChange(event.currentTarget.value)} />}
  </SettingsField>;
}

const euro = new Intl.NumberFormat("en", { style: "currency", currency: "EUR", maximumFractionDigits: 4 });

export function euros(value: number | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? euro.format(value) : "Unavailable";
}

export function FormError({ message }: { message: string }) {
  return message ? <p className="admin-error" role="alert" tabIndex={-1}>{message}</p> : null;
}
