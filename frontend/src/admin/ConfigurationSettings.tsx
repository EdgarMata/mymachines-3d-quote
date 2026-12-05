import { useEffect, useRef, useState } from "react";
import {
  type Configuration, type ConfigurationEditorState, type Draft, ConfigurationError, configurationRequest as call,
} from "./configuration";
import MachinesSettings from "./MachinesSettings";
import MaterialsSettings from "./MaterialsSettings";
import PricingSettings from "./PricingSettings";
import PrintProfiles from "./PrintProfiles";
import AnalyticsSettings from "./AnalyticsSettings";
import StorageSettings from "./StorageSettings";
import type { StorageReport } from "./maintenance";
import { FormError } from "./SettingsFields";

export type SettingsSection = "machines" | "materials" | "pricing" | "print-profiles" | "analytics" | "storage";
export type SectionEditorProps = {
  configuration: Configuration;
  editable: boolean;
  onDirty: (dirty: boolean) => void;
  onSave: (configuration: Configuration) => void;
};

function getEditorState(signal?: AbortSignal) {
  return call<ConfigurationEditorState>("?editor=true", undefined, undefined, "GET", signal);
}

export default function ConfigurationSettings({ section, csrf, onUnsafeToLeave, applicationOrigin = "", storageReport = null }: {
  section: SettingsSection;
  csrf: string;
  onUnsafeToLeave: (value: boolean) => void;
  applicationOrigin?: string;
  storageReport?: StorageReport | null;
}) {
  const [state, setState] = useState<ConfigurationEditorState | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [reloadCount, setReloadCount] = useState(0);
  const workflow = useRef<HTMLElement>(null);
  const draft = state?.draft;

  useEffect(() => {
    const controller = new AbortController();
    getEditorState(controller.signal).then(result => {
      if (!controller.signal.aborted) {
        setState(result);
        setLoading(false);
      }
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) {
        setError(reason instanceof Error ? reason.message : "Configuration is unavailable.");
        setLoading(false);
      }
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    onUnsafeToLeave(dirty);
    return () => onUnsafeToLeave(false);
  }, [dirty, onUnsafeToLeave]);

  useEffect(() => {
    if (error || notice) workflow.current?.querySelector<HTMLElement>("[role=alert], .settings-notice")?.focus();
  }, [error, notice]);

  async function perform(operation: () => Promise<void>, success = "") {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await operation();
      setNotice(success);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Configuration request failed.");
      if (reason instanceof ConfigurationError && reason.status === 409) setConflict(true);
    } finally {
      setBusy(false);
    }
  }

  function reload() {
    if (dirty && !window.confirm("Discard your unsaved edits and load the latest shared draft?")) return;
    void perform(async () => {
      setState(await getEditorState());
      setReloadCount(count => count + 1);
      setDirty(false);
      setConflict(false);
    });
  }

  function updateDraft(value: Draft) {
    setState(current => current && { ...current, draft: value });
    setDirty(false);
  }

  if (loading) return <p role="status">Loading configuration…</p>;
  if (!state) return <section className="admin-card">
    <h2>Configuration unavailable</h2>
    <FormError message={error} />
    <div className="configuration-actions"><button type="button" disabled={busy} onClick={reload}>Retry</button></div>
  </section>;

  const stale = Boolean(draft && draft.source_revision !== state.active.id);
  const configuration = draft?.configuration ?? state.active_configuration;
  const editorKey = `${draft?.token ?? state.active.id}-${reloadCount}`;
  const editorProps: SectionEditorProps = {
    configuration, editable: Boolean(draft && !busy && !stale && !conflict),
    onDirty: setDirty,
    onSave: candidate => {
      if (!draft || conflict || stale) return;
      void perform(async () => updateDraft(await call<Draft>("/draft", csrf, {
        token: draft.token, description: draft.description, configuration: candidate, structured: true,
      }, "PUT")), "Saved to the shared draft. The active configuration is unchanged.");
    },
  };

  return <div className="configuration-stack">
    <section className="admin-card settings-workflow" aria-label="Configuration status" ref={workflow}>
      <div className="settings-heading">
        <div>
          <h2>{draft ? "Shared configuration draft" : "Active configuration"}</h2>
          <p>Active revision <code title={state.active.id}>{state.active.id.slice(0, 12)}</code>
            {state.active.description && <> · {state.active.description}</>}
          </p>
        </div>
        <span className={draft?.validated && !dirty && !stale && !conflict ? "admin-status online" : "admin-status"} role="status">
          {conflict || stale ? "Draft conflict" : dirty ? "Unsaved local edits" : draft?.validated
            ? "Validated · pending activation" : draft ? "Saved draft · validation required" : "Active · read-only"}
        </span>
      </div>
      {configuration.pricing.configuration_kind === "demonstration"
        ? <p className="settings-demo">Demonstration configuration. These prices are for testing and preview.</p>
        : <p>Private configuration · EUR</p>}
      {conflict && <p>Your local edits are still on this page. Reload the latest draft before applying changes again.</p>}
      {stale && <p>This draft is based on a previous active revision. Resolve it in Configuration History.</p>}
      <FormError message={error} />
      {notice && <p className="settings-notice" role="status" tabIndex={-1}>{notice}</p>}
      <div className="configuration-actions">
        {!draft && !conflict && <button type="button" disabled={busy} onClick={() => void perform(async () =>
          updateDraft(await call<Draft>("/draft", csrf, { active_id: state.active.id })),
        "Shared draft created.")}>Create shared draft</button>}
        {draft && <button type="button" disabled={busy || dirty || stale || conflict || draft.validated}
          onClick={() => void perform(async () => updateDraft(await call<Draft>("/validate", csrf, { token: draft.token })),
          "Configuration and profiles validated.")}>Validate configuration</button>}
        {conflict && <button type="button" disabled={busy} onClick={reload}>Reload shared draft</button>}
        <a href="/admin/configuration-history">{draft ? "Review draft in Configuration History" : "Configuration History"}</a>
      </div>
    </section>
    {section === "machines" && <MachinesSettings key={editorKey} {...editorProps}
      activeMachines={state.active_configuration.catalogue.machines} profileLabels={state.printer_profiles}
      verified={!draft || draft.validated} />}
    {section === "materials" && <MaterialsSettings key={editorKey} {...editorProps}
      profiles={state.filament_profiles} />}
    {section === "pricing" && <PricingSettings key={editorKey} {...editorProps} />}
    {section === "analytics" && <AnalyticsSettings key={editorKey} {...editorProps} applicationOrigin={applicationOrigin}
      activePreferences={state.active_configuration.analytics.preferences} />}
    {section === "storage" && <StorageSettings key={editorKey} {...editorProps} report={storageReport} />}
    {section === "print-profiles" && (state.managed_profiles
      ? <PrintProfiles key={editorKey} {...editorProps} csrf={csrf} draftToken={draft?.token} />
      : <section className="admin-card"><h2>Managed profiles are disabled</h2>
        <p>Profile installation requires an initialized private profile store.</p></section>)}
  </div>;
}
