import { useEffect, useState } from "react";
import ConfigurationSettings from "./ConfigurationSettings";
import { FeatureAvailability } from "./CommercialOperations";
import { formatDatabaseBudget, formatRetention } from "./commercialOperations";
import { capacityStatus, getAudit, getSecurity, getStorage, storageFields, type AuditReport, type CountBudget, type SecurityReport, type StorageReport } from "./maintenance";
import { FormError } from "./SettingsFields";

const storeNames = {
  authentication: "Administration authentication", configuration: "Managed configuration",
  commercial: "Commercial records", analytics: "Analytics",
} as const;
const stateNames = { available: "Available", unavailable: "Unavailable", disabled: "Disabled" };
const temporaryNames = { uploads: "Uploads", analysis: "Analysis", slicer: "Slicer" } as const;
const captureStates = {
  gated: "Gated by deployment or release policy", incompatible: "Blocked by configured capacity",
  unavailable: "Storage unavailable", full: "Storage limit reached", eligible: "Available in development",
} as const;
const actions: Record<string, string> = {
  bootstrap: "Configuration bootstrapped", draft_create: "Draft created", draft_import: "Draft imported",
  draft_update: "Draft modified", draft_discard: "Draft discarded", draft_validate: "Draft validated",
  activate: "Revision activated", rollback: "Revision rolled back", profile_install: "Profile installed",
  profile_test: "Profile qualified", profile_retire: "Profile retired",
};
const count = new Intl.NumberFormat("en");
const sizes = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
const times = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
const timestamp = (at: number | null) => at === null ? "Unavailable" : `${times.format(at * 1000)} UTC`;

function MeasuredBytes({ value }: { value?: number | null }) {
  if (value == null) return <>Unavailable</>;
  const units = [[1024 ** 3, "GiB"], [1024 ** 2, "MiB"], [1024, "KiB"]] as const;
  const [factor, unit] = units.find(([size]) => value >= size) ?? [1, "B"];
  const amount = value / factor;
  const exact = Number.isInteger(amount * 100);
  return <span title={`${count.format(value)} bytes`}>{exact ? "" : "≈ "}{sizes.format(amount)} {unit}</span>;
}

function Capacity({ label, used, budget }: { label: string; used?: number | null; budget: number }) {
  if (used == null) return null;
  return <div className="storage-capacity">
    <meter aria-label={label} min={0} max={budget} value={Math.min(used, budget)} />
    <CapacityNotice used={used} limit={budget} />
  </div>;
}

function CapacityNotice({ used, limit }: CountBudget) {
  const status = capacityStatus(used, limit);
  return status && <small role="status" className="operations-feature-detail">{{
    over: "Usage exceeds the configured limit.", full: "Capacity limit reached.", near: "Approaching capacity limit.",
  }[status]}</small>;
}

function CapacityCount({ label, budget }: { label: string; budget?: CountBudget | null }) {
  return <div><dt>{label}</dt><dd>{budget ? <>
    {count.format(budget.used)} / {count.format(budget.limit)} <CapacityNotice {...budget} />
  </> : "Unavailable"}</dd></div>;
}

function CleanupEvidence({ report }: { report: StorageReport }) {
  const { commercial, temporary } = report.cleanup;
  const eligible = report.stores.commercial.eligible;
  return <section className="admin-card">
    <h2>Cleanup and recovery</h2>
    <dl className="admin-features operations-evidence">
      <div><dt>Expired estimate snapshots</dt><dd>{eligible ? count.format(eligible.snapshots) : "Unavailable"}</dd></div>
      <div><dt>Requests eligible for removal</dt><dd>{eligible ? count.format(eligible.requests) : "Unavailable"}</dd></div>
      <div><dt>Manufacturing files eligible for removal</dt><dd>{eligible ? count.format(eligible.manufacturing_files) : "Unavailable"}</dd></div>
      <div><dt>Expired analytics observations</dt><dd>{report.stores.analytics.expired_events ?? "Unavailable"}</dd></div>
      <div><dt>Last commercial cleanup in this process</dt><dd>{commercial
        ? `${timestamp(commercial.at)} · ${commercial.status}${commercial.removed_snapshots == null ? "" : ` · ${commercial.removed_snapshots} snapshots removed`}`
        : "Unknown"}</dd></div>
      <div><dt>Last workspace sweep in this process</dt><dd>{temporary
        ? `${timestamp(temporary.at)} · ${temporary.status} · ${temporary.removed_workspaces} recovered` : "Unknown"}</dd></div>
      <div><dt>Verified backup and recovery</dt><dd>Unknown</dd></div>
    </dl>
    <p>Active workspaces and unresolved delivery evidence remain protected. Backup and restore verification takes place through the private operator procedure.</p>
  </section>;
}

export function StorageOverview({ report }: { report: StorageReport }) {
  return <div className="configuration-stack">
    <section className="admin-card">
      <div className="settings-heading"><h2>Storage overview</h2>
        {report.environment === "development" && <span className="admin-status">Development preview</span>}
      </div>
      <p>Page budgets apply to SQLite main files. Journals and available filesystem space are measured separately.
        Filesystem views can share backing storage, so available space is shown individually.</p>
      {Object.keys(report.volumes).length ? <dl className="operations-counts">
        {Object.entries(report.volumes).map(([label, volume]) => <div key={label}>
          <dt>Filesystem view {label.split("-").at(-1)} available</dt><dd><MeasuredBytes value={volume.available_bytes} /></dd>
        </div>)}
      </dl> : <p>Filesystem availability is unknown.</p>}
    </section>
    <div className="admin-dashboard-grid operations-grid">
      {(Object.keys(storeNames) as (keyof typeof storeNames)[]).map(key => {
        const store = report.stores[key];
        const allocation = Math.max(store.main_bytes ?? 0, store.allocated_page_bytes ?? 0);
        const used = store.allocated_page_bytes === undefined ? undefined
          : Math.max(0, store.allocated_page_bytes - (store.free_page_bytes ?? 0));
        return <section key={key} className="admin-card">
          <div className="settings-heading"><h2>{storeNames[key]}</h2><span className="admin-status">{stateNames[store.status]}</span></div>
          <dl className="admin-features operations-evidence">
            <div><dt>Main file</dt><dd><MeasuredBytes value={store.main_bytes} /></dd></div>
            <div><dt>Allocated pages</dt><dd><MeasuredBytes value={store.allocated_page_bytes} /></dd></div>
            <div><dt>Reusable pages</dt><dd><MeasuredBytes value={store.free_page_bytes} /></dd></div>
            <div><dt>Journal, WAL and SHM</dt><dd><MeasuredBytes value={store.journal_bytes} /></dd></div>
            <div><dt>Configured page budget</dt><dd>{formatDatabaseBudget(store.budget_bytes)}</dd></div>
            {store.volume && <div><dt>Filesystem view</dt><dd>{store.volume.split("-").at(-1)}</dd></div>}
            {key === "configuration" && <>
              <CapacityCount label="Retained revisions" budget={store.revisions} />
              <CapacityCount label="Immutable audit entries" budget={store.audit} />
            </>}
          </dl>
          {allocation > store.budget_bytes && <p className="admin-error" role="status">Allocated storage exceeds the configured budget.</p>}
          <Capacity label={`${storeNames[key]} non-reusable SQLite page usage`} used={used} budget={store.budget_bytes} />
        </section>;
      })}
      <section className="admin-card">
        <h2>Manufacturing STL files</h2>
        <p>Payloads are included in the commercial database size.</p>
        <dl className="admin-features operations-evidence">
          <div><dt>Retained files</dt><dd>{report.manufacturing.files ?? "Unavailable"}</dd></div>
          <div><dt>Logical payload usage</dt><dd><MeasuredBytes value={report.manufacturing.bytes} /></dd></div>
          <div><dt>Aggregate payload budget</dt><dd>{formatDatabaseBudget(report.manufacturing.budget_bytes)}</dd></div>
          <div><dt>Maximum upload</dt><dd>{formatDatabaseBudget(report.manufacturing.max_upload_bytes)}</dd></div>
          <div><dt>Effective capture status</dt><dd>{captureStates[report.manufacturing.capture]}</dd></div>
        </dl>
        {!report.manufacturing.upload_compatible && <p className="admin-error" role="status">
          <strong>Manufacturing capture blocked.</strong> The configured budgets cannot retain an otherwise eligible maximum-size STL.
        </p>}
        <Capacity label="Manufacturing payload budget usage" used={report.manufacturing.bytes} budget={report.manufacturing.budget_bytes} />
      </section>
      <section className="admin-card">
        <div className="settings-heading"><h2>Immutable profile contents</h2><span className="admin-status">{stateNames[report.profiles.status]}</span></div>
        <p>Profile payloads are included in the managed configuration database size.</p>
        <dl className="admin-features operations-evidence">
          <div><dt>Logical payload usage</dt><dd><MeasuredBytes value={report.profiles.bytes} /></dd></div>
          <CapacityCount label="Profile versions" budget={report.profiles.versions} />
          <CapacityCount label="Profile qualifications" budget={report.profiles.qualifications} />
          <div><dt>Profile payload budget</dt><dd>{formatDatabaseBudget(report.profiles.budget_bytes)}</dd></div>
        </dl>
        <Capacity label="Immutable profile payload budget usage" used={report.profiles.bytes} budget={report.profiles.budget_bytes} />
      </section>
    </div>
    <section className="admin-card">
      <h2>Temporary processing</h2>
      <p>Workspace counts come from a bounded census. The census includes active and abandoned workspaces.</p>
      <dl className="operations-counts">
        {(Object.keys(temporaryNames) as (keyof typeof temporaryNames)[]).map(key => {
          const bucket = report.temporary[key];
          return <div key={key}><dt>{temporaryNames[key]}</dt><dd>{bucket.workspace_count == null ? stateNames[bucket.status]
            : `${bucket.workspace_count} observed${bucket.partial ? " · partial" : ""}`}</dd></div>;
        })}
      </dl>
    </section>
    <section className="admin-card">
      <h2>Effective deployed settings</h2>
      <dl className="operations-counts">
        {storageFields.map(field => <div key={field.key}><dt>{field.name}</dt><dd>{field.format(report.effective[field.key])}</dd></div>)}
        <div><dt>Commercial request retention</dt><dd>{formatRetention(report.effective.request_retention_seconds)}</dd></div>
        <div><dt>Commercial cleanup interval</dt><dd>{formatRetention(report.effective.commercial_cleanup_interval_seconds)}</dd></div>
        <div><dt>Commercial cleanup batch size</dt><dd>{report.effective.commercial_cleanup_batch_size}</dd></div>
        <div><dt>Analytics retention</dt><dd>{formatRetention(report.effective.analytics_retention_seconds)}</dd></div>
        <div><dt>Analytics database budget</dt><dd>{formatDatabaseBudget(report.effective.analytics_database_bytes)}</dd></div>
      </dl>
      <p><a href="/admin/analytics">Edit analytics preferences</a></p>
    </section>
    <CleanupEvidence report={report} />
  </div>;
}

function useReport<T>(get: (signal: AbortSignal) => Promise<T>) {
  const [report, setReport] = useState<T | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    get(controller.signal).then(setReport).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "The report is unavailable.");
    });
    return () => controller.abort();
  }, [get]);
  return { report, error };
}

export function StoragePage({ csrf, onUnsafeToLeave }: { csrf: string; onUnsafeToLeave: (value: boolean) => void }) {
  const { report, error } = useReport(getStorage);
  return <div className="configuration-stack">
    {report ? <StorageOverview report={report} /> : error ? <FormError message={error} /> : <p role="status">Loading storage overview…</p>}
    {(report || error) && <ConfigurationSettings section="storage" csrf={csrf} onUnsafeToLeave={onUnsafeToLeave} storageReport={report} />}
  </div>;
}

function AuditHistory() {
  const [page, setPage] = useState<AuditReport | null>(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    getAudit(offset, controller.signal).then(setPage).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Audit history is unavailable.");
    });
    return () => controller.abort();
  }, [offset]);

  function select(next: number) {
    setError("");
    setPage(null);
    setOffset(next);
  }

  return <section className="admin-card">
    <h2>Audit history</h2>
    <p>Retained configuration and profile operations. Operator attribution identifies the access channel.</p>
    {!page && (error ? <FormError message={error} /> : <p role="status">Loading audit history…</p>)}
    {page?.status === "disabled" && <p>Managed configuration is disabled.</p>}
    {page?.status === "unavailable" && <p>Audit storage is unavailable.</p>}
    {page?.status === "available" && (page.events.length ? <div className="configuration-table" role="region" aria-label="Recent audit operations" tabIndex={0}>
      <table className="operations-table">
        <thead><tr><th>Operation</th><th>Attribution</th><th>Time</th></tr></thead>
        <tbody>{page.events.map(row => <tr key={row.sequence}>
          <th scope="row">{actions[row.action] ?? "Unknown operation"}</th>
          <td>{row.actor === "administrator" ? "Administrator session" : row.actor === "operator" ? "Private operator" : "Unknown"}</td>
          <td>{timestamp(row.at)}</td>
        </tr>)}</tbody>
      </table>
    </div> : <p>No audit operations are recorded on this page.</p>)}
    <div className="configuration-actions">
      <button type="button" onClick={() => select(Math.max(0, offset - 20))} disabled={offset === 0 || !page}>Newer operations</button>
      <button type="button" onClick={() => page?.next_offset != null && select(page.next_offset)} disabled={page?.next_offset == null}>Older operations</button>
    </div>
  </section>;
}

export function SecurityOverview({ report }: { report: SecurityReport }) {
  const access = report.administration;
  const limits = report.limits;
  return <div className="configuration-stack">
    <div className="admin-dashboard-grid operations-grid">
      <section className="admin-card">
        <div className="settings-heading"><h2>Security overview</h2>
          {report.environment === "development" && <span className="admin-status">Development preview</span>}
        </div>
        <dl className="admin-features operations-evidence">
          <div><dt>Administration</dt><dd>Enabled · single operator password</dd></div>
          <div><dt>Session cookie</dt><dd>HttpOnly · SameSite Strict{access.secure_cookie ? " · Secure" : " · local HTTP preview"}</dd></div>
          <div><dt>Mutations</dt><dd>Session, trusted Origin and CSRF required</dd></div>
          <div><dt>Login limit</dt><dd>{access.login_attempts} attempts per {formatRetention(access.login_window_seconds)}</dd></div>
        </dl>
      </section>
      <section className="admin-card">
        <h2>Administrator sessions</h2>
        <dl className="operations-counts">
          <div><dt>Active</dt><dd>{access.sessions?.active ?? "Unavailable"}</dd></div>
          <div><dt>Expired and retained</dt><dd>{access.sessions?.expired ?? "Unavailable"}</dd></div>
          <div><dt>Absolute lifetime</dt><dd>{formatRetention(access.session_seconds)}</dd></div>
          <div><dt>Session limit</dt><dd>{access.session_limit}</dd></div>
        </dl>
        <p>Emergency revocation and password provisioning remain private operator procedures.</p>
      </section>
    </div>
    <section className="admin-card">
      <h2>Backend processing limits</h2>
      <dl className="operations-counts">
        <div><dt>STL upload</dt><dd>{formatDatabaseBudget(limits.upload_bytes)}</dd></div>
        <div><dt>Upload request body</dt><dd>{formatDatabaseBudget(limits.request_bytes)}</dd></div>
        <div><dt>STL triangles</dt><dd>{count.format(limits.triangles)}</dd></div>
        <div><dt>Quote quantity</dt><dd>{count.format(limits.quantity)}</dd></div>
        <div><dt>Concurrent heavy jobs per process</dt><dd>{limits.processing_slots}</dd></div>
        <div><dt>Slicer execution timeout</dt><dd>{formatRetention(limits.slicer_timeout_seconds)}</dd></div>
      </dl>
    </section>
    <FeatureAvailability features={report.features} />
    <section className="admin-card">
      <h2>Production qualification</h2>
      <p>Deployment verification is unknown to the application. Production and public activation require separate approval.</p>
      <ul className="maintenance-gates">
        <li>Qualify private administration, trusted HTTPS and proxy limits, storage capacity, SQLite contention, recovery and temporary processing.</li>
        <li>Review dependency security, licensing and distribution. Rotate the Odoo key before expiry and coordinate API and worker settings.</li>
        <li>Approve privacy disclosures, consent, withdrawal and erasure. Verify mailboxes, abuse controls and legitimate request admission.</li>
        <li>Verify relay privacy, controlled SMTP rejection and Gmail and Outlook rendering.</li>
        <li>Complete physical printing, real pricing and VAT qualification.</li>
      </ul>
    </section>
  </div>;
}

export function SecurityPage() {
  const { report, error } = useReport(getSecurity);
  return <div className="configuration-stack">
    {report ? <SecurityOverview report={report} /> : error ? <FormError message={error} /> : <p role="status">Loading security overview…</p>}
    {report && <AuditHistory />}
  </div>;
}
