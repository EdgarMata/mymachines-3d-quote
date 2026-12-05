import { type FormEvent, useEffect, useRef, useState } from "react";
import type { SectionEditorProps } from "./ConfigurationSettings";
import {
  type AnalyticsPreferences, type CampaignInputs, approvedCampaigns, campaignFields, campaignInputs,
  campaignLanding, deploymentValues, formatDatabaseBudget, formatRetention, parseDatabaseBudget, parseRetention,
} from "./commercialOperations";
import { FormError, SettingsField } from "./SettingsFields";

const defaults: AnalyticsPreferences = {
  measurement: false, campaign_attribution: false, campaigns: [],
  retention_seconds: 30 * 86400, database_bytes: 8 * 1024 * 1024,
};
const labels = ["Source", "Medium", "Campaign", "Content", "Term"];

export default function AnalyticsSettings({ configuration, editable, onDirty, onSave, applicationOrigin, activePreferences }: SectionEditorProps & {
  applicationOrigin: string;
  activePreferences?: AnalyticsPreferences | null;
}) {
  const configured = configuration.analytics.preferences;
  const original = configured ?? defaults;
  const [measurement, setMeasurement] = useState(original.measurement);
  const [attribution, setAttribution] = useState(original.campaign_attribution);
  const [retention, setRetention] = useState(() => formatRetention(original.retention_seconds));
  const [budget, setBudget] = useState(() => formatDatabaseBudget(original.database_bytes));
  const [campaigns, setCampaigns] = useState(() => original.campaigns.map((campaign, id) => ({ id, values: campaignInputs(campaign) })));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const nextId = useRef(original.campaigns.length);
  const seconds = parseRetention(retention);
  const bytes = parseDatabaseBudget(budget);
  const dirty = measurement !== original.measurement || attribution !== original.campaign_attribution
    || seconds !== original.retention_seconds || bytes !== original.database_bytes
    || JSON.stringify(campaigns.map(row => row.values)) !== JSON.stringify(original.campaigns.map(campaignInputs));

  useEffect(() => onDirty(dirty), [dirty, onDirty]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editable || (configured && !dirty)) return;
    setSubmitted(true);
    setError("");
    setNotice("");
    if (seconds === undefined || bytes === undefined) return;
    try {
      const preferences = { measurement, campaign_attribution: attribution, retention_seconds: seconds, database_bytes: bytes,
        campaigns: approvedCampaigns(campaigns.map(row => row.values)) };
      onSave({ ...configuration, analytics: { ...configuration.analytics, preferences } });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The analytics preferences could not be saved.");
    }
  }

  function preview(values: CampaignInputs) {
    if (!applicationOrigin) return "";
    try {
      return campaignLanding(applicationOrigin, values);
    } catch {
      return "";
    }
  }

  async function copy(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice(label);
      setError("");
    } catch {
      setError("Clipboard access is unavailable. Select and copy the displayed value.");
    }
  }

  return <form className="configuration-stack" onSubmit={submit} noValidate>
    <section className="admin-card">
      <h2>Analytics preferences</h2>
      <p>Saving and activating a revision records the requested policy. Effective settings come from the deployment shared by the API and worker.</p>
      {!configured && <p>No preferences have been saved in this revision.</p>}
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Independent preferences</legend>
        <div className="settings-toggles">
          <label><input type="checkbox" checked={measurement} onChange={event => setMeasurement(event.currentTarget.checked)} />
            Request first-party measurement</label>
          <label><input type="checkbox" checked={attribution} onChange={event => setAttribution(event.currentTarget.checked)} />
            Request campaign attribution</label>
        </div>
        <p>Production collection remains gated. Development measurement and attribution each require their own deployment setting and visitor choice.</p>
      </fieldset>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Retention and storage budget</legend>
        <div className="settings-grid">
          <SettingsField label="Retention period" invalid={submitted && seconds === undefined}
            hint="60 s to 90 days. Use days, h, min or s for an exact number of seconds.">
            {props => <input {...props} type="text" maxLength={48} autoComplete="off" required
              value={retention} onChange={event => setRetention(event.currentTarget.value)} />}
          </SettingsField>
          <SettingsField label="Analytics database budget" invalid={submitted && bytes === undefined}
            hint="128 KiB to 64 MiB. Use MiB, KiB or B for an exact number of bytes. Journals are excluded.">
            {props => <input {...props} type="text" maxLength={48} autoComplete="off" required
              value={budget} onChange={event => setBudget(event.currentTarget.value)} />}
          </SettingsField>
        </div>
        {submitted && (seconds === undefined || bytes === undefined) && <FormError message="Check the range and units of the highlighted settings." />}
      </fieldset>
      {activePreferences && <details className="operations-deployment">
        <summary>Active preference values for private deployment</summary>
        <p>Apply the same reviewed values to both processes during an approved deployment. Runtime paths remain privately provisioned.</p>
        <pre>{deploymentValues(activePreferences)}</pre>
        <div className="configuration-actions"><button type="button" onClick={() =>
          void copy(deploymentValues(activePreferences), "Deployment values copied.")}>Copy deployment values</button></div>
      </details>}
    </section>
    <section className="admin-card">
      <div className="settings-heading"><h2>Approved campaign catalogue</h2>
        <span className="admin-status">{campaigns.length} / 32 combinations</span>
      </div>
      <p>Use non-identifying slugs. Each complete combination is matched independently. Removing a combination affects future eligibility when deployed.</p>
      {campaigns.length === 0 && <p>No campaign combinations are stored.</p>}
      {campaigns.map(({ id, values }) => {
        const url = preview(values);
        return <fieldset key={id} className="settings-fields operations-campaign">
          <legend>{values.utm_campaign || values.utm_source || "New campaign combination"}</legend>
          <div className="settings-grid">
            {campaignFields.map((key, index) => <SettingsField key={key} label={labels[index]}
              hint={index === 0 ? "Required · utm_source" : key}>
              {props => <input {...props} type="text" value={values[key]} maxLength={48} autoComplete="off"
                disabled={!editable} onChange={event => {
                  const value = event.currentTarget.value;
                  setCampaigns(items => items.map(row => row.id === id ? { id, values: { ...row.values, [key]: value } } : row));
                }} />}
            </SettingsField>)}
          </div>
          {url && <div className="operations-landing">
            <SettingsField label="Landing URL">{props => <input {...props} readOnly value={url} />}</SettingsField>
            <div className="configuration-actions"><button type="button" onClick={() => void copy(url, "Landing URL copied.")}>Copy URL</button></div>
          </div>}
          {editable && <div className="configuration-actions"><button type="button" onClick={() =>
            setCampaigns(items => items.filter(row => row.id !== id))}>Remove combination</button></div>}
        </fieldset>;
      })}
      <div className="configuration-actions">
        {editable && <>
          <button type="button" disabled={campaigns.length >= 32} onClick={() => {
            const id = nextId.current++;
            setCampaigns(items => [...items, { id, values: campaignInputs() }]);
          }}>Add campaign combination</button>
          <button type="submit" disabled={Boolean(configured) && !dirty}>Save analytics preferences to draft</button>
        </>}
      </div>
      <FormError message={error} />
      {notice && <p role="status">{notice}</p>}
    </section>
  </form>;
}
