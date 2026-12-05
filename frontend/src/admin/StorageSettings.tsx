import { type FormEvent, useEffect, useState } from "react";
import type { SectionEditorProps } from "./ConfigurationSettings";
import { FormError, SettingsField } from "./SettingsFields";
import { storageFields, storageInputs, storageValues, type StorageKey, type StorageReport } from "./maintenance";

export default function StorageSettings({ configuration, editable, onDirty, onSave, report }: SectionEditorProps & {
  report: StorageReport | null;
}) {
  const saved = configuration.storage.preferences;
  const initial = saved ?? report?.effective;
  const [values, setValues] = useState(() => initial ? storageInputs(initial) : null);
  const [submitted, setSubmitted] = useState(false);
  const candidate = values ? storageValues(values) : undefined;
  const dirty = values !== null && (!candidate || storageFields.some(field => candidate[field.key] !== initial?.[field.key]));

  useEffect(() => onDirty(dirty), [dirty, onDirty]);

  if (!values) return <section className="admin-card">
    <h2>Storage preferences</h2>
    <p>Effective settings are unavailable. Reload the page before creating storage preferences.</p>
  </section>;

  const commercial = report?.stores.commercial;
  const payload = report?.manufacturing.bytes;
  const allocation = Math.max(commercial?.main_bytes ?? 0, commercial?.allocated_page_bytes ?? 0);
  const reducingBelowUsage = candidate && (candidate.commercial_database_bytes < allocation
    || (payload != null && candidate.manufacturing_bytes < payload));
  const exceedsRequestRetention = candidate && report && (candidate.estimate_retention_seconds > report.effective.request_retention_seconds
    || candidate.manufacturing_retention_seconds > report.effective.request_retention_seconds);
  const belowUpload = candidate && report && (candidate.manufacturing_bytes < report.manufacturing.max_upload_bytes
    || candidate.commercial_database_bytes < report.manufacturing.minimum_database_bytes);
  function update(key: StorageKey, value: string) {
    setValues(previous => previous && ({ ...previous, [key]: value }));
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitted(true);
    if (!editable || !candidate || (saved && !dirty)) return;
    onSave({ ...configuration, storage: { ...configuration.storage, preferences: candidate } });
  }

  return <section className="admin-card">
    <h2>Storage preferences</h2>
    <p>Save preferences to the shared draft. Apply an approved revision through a coordinated API and worker deployment.</p>
    <form onSubmit={save} noValidate>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Requested limits and retention</legend>
        <div className="settings-grid">
          {storageFields.map(field => <SettingsField label={field.name} key={field.key}
            invalid={submitted && field.parse(values[field.key]) === undefined}
            hint={field.key.endsWith("_seconds") ? "Use days, h, min or s." : "Use GiB, MiB, KiB or B."}>
            {props => <input {...props} required autoComplete="off" maxLength={48} value={values[field.key]}
              onChange={event => update(field.key, event.currentTarget.value)}
              onBlur={event => {
                const amount = field.parse(event.currentTarget.value);
                if (amount !== undefined) update(field.key, field.format(amount));
              }} />}
          </SettingsField>)}
        </div>
      </fieldset>
      {reducingBelowUsage && <p className="settings-demo">A proposed budget is below measured usage. Review a verified backup and the private reclamation procedure before deployment.</p>}
      {belowUpload && <p className="settings-demo">These budgets would disable manufacturing capture at the current upload limit.</p>}
      {exceedsRequestRetention && <p className="settings-demo">The deployment request retention must cover both proposed commercial retention periods.</p>}
      {submitted && !candidate && <FormError message="Check the highlighted values. Use whole seconds or bytes and allow at least 128 KiB for the commercial database." />}
      {editable && <div className="configuration-actions">
        <button type="submit" disabled={Boolean(saved) && !dirty}>Save storage preferences to draft</button>
      </div>}
    </form>
  </section>;
}
