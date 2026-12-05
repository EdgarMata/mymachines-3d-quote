import { type FormEvent, useEffect, useState } from "react";
import type { ConfigurationRevision } from "./configuration";
import {
  type EventCounts, type EventKey, type Operations, type Queue, type Report, type ReportFrame,
  eventLabels, featureLabels, formatDatabaseBudget, formatRetention, getOperations, getReport, queueLabels, ratioLabels, weekRange,
} from "./commercialOperations";
import { FormError } from "./SettingsFields";

const outcomeEvents = ["estimate_succeeded", "estimate_manual_review", "estimate_failed"] as const;
const activityEvents = ["email_estimate_requested", "manufacturing_quote_requested", "crm_lead_confirmed",
  "crm_opportunity_confirmed", "email_accepted_by_odoo"] as const;

const date = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
const number = new Intl.NumberFormat("en");
const percent = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 });
const time = (timestamp: number) => `${date.format(timestamp * 1000)} UTC`;

const featureInfo: Record<string, string> = {
  development_preview: "Local development preview",
  consent_preview: "Optional prompt in the development forms. Marketing delivery is outside this control.",
  production_gate: "Public production gate",
  deployment_disabled: "Disabled in deployment settings",
  prerequisites_unavailable: "Deployment prerequisites unavailable",
  private_worker: "Controlled through the private worker. Effective availability is unknown to the application.",
  release_gate: "Pending privacy and public activation requirements",
};

export function FeatureAvailability({ features }: { features: Operations["features"] }) {
  return <section className="admin-card">
    <h2>Commercial feature availability</h2>
    <div className="configuration-table">
      <table className="operations-table">
        <thead><tr><th>Feature</th><th>Deployment request</th><th>Effective availability</th></tr></thead>
        <tbody>{(Object.keys(featureLabels) as (keyof typeof featureLabels)[]).map(key => {
          const value = features[key];
          return <tr key={key}><th scope="row">{featureLabels[key]}</th>
            <td>{value.requested === null ? "Unavailable" : value.requested ? "On" : "Off"}</td>
            <td><span className={value.effective ? "admin-status online" : "admin-status"}>{value.effective === null
              ? "Unknown" : value.effective ? "Development preview" : "Unavailable"}</span>
              <small className="operations-feature-detail">{featureInfo[value.reason] ?? "Unavailable"}</small></td>
          </tr>;
        })}</tbody>
      </table>
    </div>
  </section>;
}

function QueueStatus({ queue, email, title }: { queue: Queue; email?: boolean; title?: string }) {
  const keys = (Object.keys(queueLabels) as (keyof typeof queueLabels)[])
    .filter(key => email || (key !== "held" && key !== "suppressed"));
  return <section className="operations-queue" aria-label={title ?? "CRM delivery queue"}>
    {title && <h3>{title}</h3>}
    <dl className="operations-counts">
      {keys.map(key => <div key={key}><dt>{key === "delivered" && email ? "Accepted by Odoo" : queueLabels[key]}</dt>
        <dd>{number.format(queue.counts[key])}</dd></div>)}
    </dl>
    <dl className="admin-features operations-evidence">
      <div><dt>Recorded destination binding</dt><dd>{queue.binding === "recorded" ? "Present" : "Unknown"}</dd></div>
      <div><dt>{email ? "Last recorded Odoo acceptance" : "Last recorded delivery"}</dt>
        <dd>{queue.last_success_at === null ? "Unknown" : `${time(queue.last_success_at)} · ${queue.evidence}`}</dd></div>
      <div><dt>Earliest retry</dt><dd>{queue.next_retry_at === null ? "None scheduled" : time(queue.next_retry_at)}</dd></div>
    </dl>
    {Object.keys(queue.failure_categories).length > 0 && <div className="operations-evidence">
      <h4>Recorded failure categories</h4>
      <ul>{Object.entries(queue.failure_categories).map(([category, count]) =>
        <li key={category}>{category.replaceAll("_", " ")} · {number.format(count)}</li>)}</ul>
    </div>}
  </section>;
}

export function IntegrationsPage() {
  const [operations, setOperations] = useState<Operations | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    getOperations(controller.signal).then(setOperations).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Operational data is unavailable.");
    });
    return () => controller.abort();
  }, []);
  if (!operations) return error ? <FormError message={error} /> : <p role="status">Loading integration status…</p>;
  return <div className="configuration-stack">
    <section className="admin-card">
      <div className="settings-heading"><h2>Integration status</h2>
        <span className="admin-status">{operations.environment === "development" ? "Development preview" : "Protected operations"}</span>
      </div>
      <dl className="admin-features operations-evidence">
        <div><dt>Quote API</dt><dd>Responding</dd></div>
        <div><dt>Delivery worker</dt><dd>Unknown · no heartbeat available</dd></div>
        <div><dt>Odoo API credential provisioning</dt><dd>Unknown · private worker only</dd></div>
        <div><dt>Destination and installation settings</dt><dd>Private worker binding</dd></div>
      </dl>
      <p>Recorded receipts may be recent or stale. Live connectivity is checked through the scoped private worker procedure.</p>
    </section>
    <div className="admin-dashboard-grid operations-grid">
      <section className="admin-card">
        <h2>Odoo CRM</h2>
        <p>Durable receipts confirm requests processed by the bound Odoo installation.</p>
        {operations.queues ? <QueueStatus queue={operations.queues.odoo} /> : <p>Commercial queue storage is unavailable.</p>}
      </section>
      <section className="admin-card">
        <h2>Transactional email</h2>
        <p>Odoo owns the sender, Reply-To, recipient policy, template version and native mail queue. These settings are unavailable here.</p>
        <p>Odoo acceptance confirms placement in its queue. SMTP submission and delivery are tracked separately in Odoo.</p>
        {operations.queues ? <>
          <QueueStatus queue={operations.queues.email} title="Customer notifications" email />
          <QueueStatus queue={operations.queues.email_internal} title="Internal notifications" email />
        </> : <p>Commercial queue storage is unavailable.</p>}
        <p>Private activation requires relay privacy and controlled rejection checks, template verification and explicit approval.</p>
      </section>
    </div>
    <FeatureAvailability features={operations.features} />
  </div>;
}

export function useDefaultReport() {
  const [frame, setFrame] = useState<ReportFrame | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    getReport({ ...weekRange(), byCampaign: false }, controller.signal).then(setFrame).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Activity reporting is unavailable.");
    });
    return () => controller.abort();
  }, []);
  return { frame, error };
}

export function ActivityCards({ frame, dashboard = false }: { frame: ReportFrame | null; dashboard?: boolean }) {
  const counts = frame?.report?.counts;
  const values = dashboard ? [
    ["Successful estimates", counts?.estimate_succeeded], ["Commercial requests", counts &&
      counts.email_estimate_requested + counts.manufacturing_quote_requested],
    ["CRM leads", counts?.crm_lead_confirmed], ["CRM opportunities", counts?.crm_opportunity_confirmed],
  ] : (["estimate_succeeded", ...activityEvents] as const).map(key => [eventLabels[key], counts?.[key]] as const);
  return <dl className={dashboard ? "admin-summary" : "admin-summary operations-metrics"}>
    {values.map(([label, count]) => <div className="admin-card admin-metric" key={label}>
      <dt>{label}</dt><dd>{typeof count === "number" ? number.format(count) : "Unavailable"}</dd>
    </div>)}
  </dl>;
}

export function ActivityStatus({ frame, error = "" }: { frame: ReportFrame | null; error?: string }) {
  if (error) return <FormError message={error} />;
  if (!frame) return <p role="status">Loading activity report…</p>;
  return <div className="operations-status" role="status">
    <span className={frame.runtime.measurement ? "admin-status online" : "admin-status"}>
      {frame.runtime.measurement ? "Measurement preview enabled" : "Collection disabled"}
    </span>
    {frame.status === "unavailable" && <p>{frame.environment === "production"
      ? "Production analytics reporting remains gated."
      : "Analytics storage is unavailable. Counts have not been estimated."}</p>}
    {frame.status === "failed" && <p>The report failed. Try again with a shorter interval.</p>}
    {frame.status === "empty" && <p>No events are recorded in the retained portion of this interval.</p>}
    {frame.report && frame.report.from < frame.report.retained_from && <p>
      Retention excludes events before {time(frame.report.retained_from)}.
    </p>}
  </div>;
}

export function EventBars({ title, events, counts }: { title: string; events: readonly EventKey[]; counts: EventCounts }) {
  const max = Math.max(...events.map(key => counts[key]), 1);
  return <section className="admin-card">
    <h2>{title}</h2>
    <dl className="operations-bars">
      {events.map(key => <div key={key}>
        <dt>{eventLabels[key]}</dt><dd>{number.format(counts[key])}</dd>
        <span aria-hidden="true" className="operations-bar"><span style={{ width: `${100 * counts[key] / max}%` }} /></span>
      </div>)}
    </dl>
  </section>;
}

function ReportBreakdowns({ report }: { report: Report }) {
  const groups = report.campaigns;
  return <>
    <div className="admin-dashboard-grid operations-grid">
      <EventBars title="Estimate outcomes" events={outcomeEvents} counts={report.counts} />
      <EventBars title="Commercial activity" events={activityEvents} counts={report.counts} />
    </div>
    <section className="admin-card">
      <h2>Activity ratios</h2>
      <dl className="operations-counts">
        {(Object.keys(ratioLabels) as (keyof typeof ratioLabels)[]).map(key => <div key={key}>
          <dt>{ratioLabels[key]}</dt><dd>{report.ratios[key] === null ? "Unavailable" : percent.format(report.ratios[key])}</dd>
        </div>)}
      </dl>
      <p>A missing denominator leaves the ratio unavailable. Ratios compare event totals in this interval. Delayed requests and confirmations can fall in later intervals.</p>
      <dl className="admin-features operations-evidence">
        {(["application_visit", "model_upload_started", "analysis_completed", "estimate_requested"] as const).map(key =>
          <div key={key}><dt>{eventLabels[key]}</dt><dd>{number.format(report.counts[key])}</dd></div>)}
      </dl>
      <p>Page observations count browser reports. Model selections count selected files. Estimate requests count handled terminal outcomes. CRM leads and opportunities count observed receipt states.</p>
    </section>
    {groups && <section className="admin-card">
      <h2>Campaign breakdown</h2>
      {groups.length ? <div className="configuration-table" role="region" aria-label="Campaign breakdown" tabIndex={0}><table className="operations-table">
        <thead><tr><th>Source</th><th>Medium</th><th>Campaign</th><th>Estimates</th><th>Email requests</th>
          <th>Manufacturing</th><th>CRM leads</th><th>CRM opportunities</th><th>Odoo email acceptances</th></tr></thead>
        <tbody>{groups.map(({ source, medium, campaign, counts }) => <tr key={JSON.stringify([source, medium, campaign])}>
          <th scope="row">{source ?? "Unattributed"}</th><td>{medium ?? "—"}</td><td>{campaign ?? "—"}</td>
          {(["estimate_succeeded", ...activityEvents] as const).map(key => <td key={key}>{number.format(counts[key])}</td>)}
        </tr>)}</tbody>
      </table></div> : <p>No campaign groups are recorded for this interval.</p>}
      {report.campaigns_truncated && <p>Some campaign groups are omitted. Totals include all retained events.</p>}
    </section>}
  </>;
}

export function AnalyticsReport({ onOrigin }: { onOrigin: (origin: string) => void }) {
  const [range, setRange] = useState(weekRange);
  const [frame, setFrame] = useState<ReportFrame | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    getReport(weekRange(), controller.signal).then(value => {
      setFrame(value);
      onOrigin(value.application_origin);
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "The activity report is unavailable.");
    }).finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [onOrigin]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const value = await getReport(range);
      setFrame(value);
      onOrigin(value.application_origin);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The activity report is unavailable.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="configuration-stack">
    <section className="admin-card">
      <div className="settings-heading"><h2>Activity report</h2>
        {frame?.environment === "development" && <span className="admin-status">Development preview · use synthetic data</span>}
      </div>
      <form className="operations-range" onSubmit={submit}>
        <label>Start date (UTC)<input type="date" required value={range.from}
          onChange={event => setRange({ ...range, from: event.currentTarget.value })} /></label>
        <label>End date (UTC, inclusive)<input type="date" required value={range.through}
          onChange={event => setRange({ ...range, through: event.currentTarget.value })} /></label>
        <label className="operations-checkbox"><input type="checkbox" checked={range.byCampaign}
          onChange={event => setRange({ ...range, byCampaign: event.currentTarget.checked })} /> Group by campaign</label>
        <div className="configuration-actions"><button type="submit" disabled={busy}>{busy ? "Loading…" : "Run report"}</button></div>
      </form>
      {frame?.report && <p>Recorded activity from {time(frame.report.from)} to {time(frame.report.to_exclusive)} (exclusive).</p>}
      <ActivityStatus frame={frame} error={error} />
      {frame && <dl className="operations-counts">
        <div><dt>Effective campaign attribution</dt><dd>{frame.runtime.campaign_attribution ? "Enabled in preview" : "Disabled"}</dd></div>
        <div><dt>Deployed campaign combinations</dt><dd>{number.format(frame.runtime.campaign_count)}</dd></div>
        <div><dt>Deployed retention</dt><dd>{formatRetention(frame.runtime.retention_seconds)}</dd></div>
        <div><dt>Deployed database budget</dt><dd>{formatDatabaseBudget(frame.runtime.database_bytes)}</dd></div>
      </dl>}
    </section>
    {!error && <ActivityCards frame={frame} />}
    {!error && frame?.report && <ReportBreakdowns report={frame.report} />}
  </div>;
}

export function Dashboard({ operations, revision }: { operations: Operations | null; revision: ConfigurationRevision | null }) {
  const { frame, error } = useDefaultReport();
  return <div className="configuration-stack">
    <ActivityCards frame={frame} dashboard />
    <div className="admin-dashboard-grid operations-grid">
      {frame?.report ? <EventBars title="Estimate activity" events={outcomeEvents} counts={frame.report.counts} />
        : <section className="admin-card"><h2>Estimate activity</h2><ActivityStatus frame={frame} error={error} /></section>}
      <section className="admin-card">
        <h2>System status</h2>
        <p>Quotation API · {operations?.quote_api === "responding" ? "Responding" : "Unavailable"}</p>
        <p>Delivery worker · no live status available</p>
        {frame?.report && <><p>Development preview · recorded activity over seven UTC calendar days.</p><ActivityStatus frame={frame} /></>}
        <p><a href="/admin/analytics">View the activity report</a> · <a href="/admin/integrations">View delivery queues</a></p>
      </section>
      <section className="admin-card">
        <h2>Active configuration revision</h2>
        {revision ? <p><a href="/admin/configuration-history">{revision.description || revision.id.slice(0, 12)}</a></p> : <p>Unavailable.</p>}
      </section>
    </div>
    {operations && <FeatureAvailability features={operations.features} />}
  </div>;
}
