import { type ChangeEvent, useEffect, useRef, useState } from "react";

const endpoint = "/api/admin/configuration";
const pageSize = 20;
const fileLimit = 96 * 1024;

export type ConfigurationRevision = {
  id: string;
  digest: string;
  description: string;
  created_at: number;
  activated_at: number;
  actor: string;
  source_revision: string | null;
  rollback_of: string | null;
};

type Draft = {
  id: string;
  token: string;
  source_revision: string;
  description: string;
  created_at: number;
  validated: boolean;
  configuration: object;
};

type ConfigurationState = { active: ConfigurationRevision; draft: Draft | null };
type Comparison = { changes: { path: string; active: unknown; draft: unknown }[]; truncated: boolean };
type Audit = { id: number; action: string; actor: string; at: number; revision_id: string | null; draft_id: string | null };
type History = {
  revisions: ConfigurationRevision[];
  audit: Audit[];
  next_offset: number | null;
  next_audit_offset: number | null;
};

class ConfigurationError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function call<T>(path: string, csrf?: string, payload?: object | string, method = "POST", signal?: AbortSignal): Promise<T> {
  const response = await fetch(endpoint + path, payload === undefined ? { signal } : {
    method,
    headers: { "Content-Type": "application/json", "X-Admin-CSRF": csrf ?? "" },
    body: typeof payload === "string" ? payload : JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ConfigurationError(response.status,
      typeof data?.detail === "string" ? data.detail : "Configuration request failed.");
  }
  return response.status === 204 ? undefined as T : response.json();
}

function date(timestamp: number) {
  return new Date(timestamp * 1000).toLocaleString();
}

function show(value: unknown) {
  return JSON.stringify(value);
}

function RevisionTable({ revisions, select, download, activeId, busy }: {
  revisions: ConfigurationRevision[];
  activeId: string;
  busy: boolean;
  select: (revision: ConfigurationRevision) => void;
  download: (revision: ConfigurationRevision) => void;
}) {
  return (
    <div className="configuration-table">
      <table>
        <caption>Activated revisions</caption>
        <thead><tr><th>Revision</th><th>Activated</th><th>Operator</th><th>Actions</th></tr></thead>
        <tbody>
          {revisions.map(revision => (
            <tr key={revision.id}>
              <td>
                <strong>{revision.description || "Configuration revision"}</strong>
                {revision.id === activeId && <span className="admin-status online">Active</span>}
                <code title={revision.id}>{revision.id.slice(0, 12)}</code>
                {revision.rollback_of && <small>Rollback of {revision.rollback_of.slice(0, 12)}</small>}
              </td>
              <td>{date(revision.activated_at)}</td>
              <td>{revision.actor}</td>
              <td>
                <div className="configuration-actions">
                  <button type="button" disabled={busy} onClick={() => download(revision)}>Export</button>
                  {revision.id !== activeId && <button type="button" disabled={busy}
                    onClick={() => select(revision)}>Restore</button>}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function ConfigurationHistory({ csrf }: { csrf: string }) {
  const [state, setState] = useState<ConfigurationState | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [editor, setEditor] = useState("");
  const [description, setDescription] = useState("");
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [confirmation, setConfirmation] = useState<"activate" | "discard" | ConfigurationRevision | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [offsets, setOffsets] = useState({ revisions: 0, audit: 0 });
  const draft = state?.draft;
  const confirmationPanel = useRef<HTMLElement>(null);

  useEffect(() => {
    if (confirmation) {
      confirmationPanel.current?.scrollIntoView({ block: "nearest" });
      confirmationPanel.current?.focus({ preventScroll: true });
    }
  }, [confirmation]);

  function showState(value: ConfigurationState) {
    setState(value);
    setEditor(value.draft ? JSON.stringify(value.draft.configuration, null, 2) : "");
    setDescription(value.draft?.description ?? "");
    setComparison(null);
    setConfirmation(null);
    setConflict(false);
  }

  async function load(signal?: AbortSignal) {
    const value = await call<ConfigurationState>("", undefined, undefined, "GET", signal);
    const page = await call<History>("/history", undefined, undefined, "GET", signal);
    if (!signal?.aborted) {
      showState(value);
      setHistory(page);
      setOffsets({ revisions: 0, audit: 0 });
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then(() => setLoading(false)).catch((reason: unknown) => {
      if (!controller.signal.aborted) {
        setError(reason instanceof Error ? reason.message : "Configuration is unavailable.");
        setLoading(false);
      }
    });
    return () => controller.abort();
  }, []);

  function fail(reason: unknown) {
    setError(reason instanceof Error ? reason.message : "Configuration request failed.");
    setConflict(reason instanceof ConfigurationError && reason.status === 409);
  }

  async function action(operation: () => Promise<void>, success = "") {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await operation();
      setNotice(success);
    } catch (reason) {
      fail(reason);
    } finally {
      setBusy(false);
    }
  }

  function updateDraft(value: Draft) {
    if (state) showState({ ...state, draft: value });
  }

  async function save() {
    if (!draft) return;
    try {
      JSON.parse(editor);
    } catch {
      throw new Error("The draft contains invalid JSON.");
    }
    const payload = JSON.stringify({ token: draft.token, description });
    updateDraft(await call<Draft>("/draft", csrf, `${payload.slice(0, -1)},"configuration":${editor}}`, "PUT"));
  }

  function importFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || !state) return;
    const activeId = state.active.id;
    void action(async () => {
      if (file.size > fileLimit) throw new Error("The import file exceeds the 96 KiB limit.");
      const content = await file.text();
      try {
        JSON.parse(content);
      } catch {
        throw new Error("The import file contains invalid JSON.");
      }
      // Preserve the original JSON for strict backend duplicate-key checks.
      const payload = JSON.stringify({ active_id: activeId, description: "Imported configuration" });
      updateDraft(await call<Draft>("/import", csrf, `${payload.slice(0, -1)},"document":${content}}`));
    }, "Imported as a draft. Validate it before activation.");
  }

  function download(revision: ConfigurationRevision) {
    void action(async () => {
      const data = await call<object>(`/export?revision=${encodeURIComponent(revision.id)}`);
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `mymachines-configuration-${revision.id.slice(0, 12)}.json`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  function paginate(revisions: number, audit: number) {
    void action(async () => {
      setHistory(await call<History>(`/history?offset=${revisions}&audit_offset=${audit}&limit=${pageSize}`));
      setOffsets({ revisions, audit });
    });
  }

  if (loading) return <p role="status">Loading configuration history…</p>;
  if (!state) return <section className="admin-card">
    <h2>Configuration unavailable</h2>
    <p role="status">{error}</p>
    <div className="configuration-actions"><button type="button" disabled={busy} onClick={() => void action(() => load())}>
      Retry</button></div>
  </section>;

  const dirty = Boolean(draft && (description !== draft.description || editor !== JSON.stringify(draft.configuration, null, 2)));
  const stale = Boolean(draft && draft.source_revision !== state.active.id);

  function confirm() {
    if (confirmation === "activate" && draft) {
      void action(async () => {
        await call("/activate", csrf, { token: draft.token });
        await load();
      }, "Configuration activated.");
    } else if (confirmation === "discard" && draft) {
      void action(async () => {
        await call("/discard", csrf, { token: draft.token });
        await load();
      }, "Draft discarded.");
    } else if (confirmation && typeof confirmation === "object" && state) {
      void action(async () => {
        await call("/rollback", csrf, { active_id: state.active.id, revision_id: confirmation.id,
                                        description: "Operator rollback" });
        await load();
      }, "Historical configuration restored as a new revision.");
    }
  }

  return (
    <div className="configuration-stack">
      {error && <p className="admin-error" role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {conflict && <div className="configuration-actions"><button type="button" disabled={busy}
        onClick={() => void action(() => load())}>Reload current revision and draft</button></div>}
      <section className="admin-card">
        <h2>Active revision</h2>
        <p>{state.active.description || "Configuration revision"} · {date(state.active.activated_at)}</p>
        <code className="configuration-id" title={state.active.digest}>{state.active.id}</code>
        <div className="configuration-actions">
          <button type="button" disabled={busy} onClick={() => download(state.active)}>Export active revision</button>
        </div>
      </section>

      <section className="admin-card">
        <h2>Draft</h2>
        {draft ? (
          <>
            <p>{stale ? "This draft is based on a previous active revision. Discard it to start again."
              : dirty ? "Unsaved changes." : draft.validated ? "Validated and ready for activation."
              : "Saved. Validation is required before activation."}</p>
            <div className="configuration-editor">
              <label htmlFor="configuration-description">Revision description</label>
              <input id="configuration-description" value={description} maxLength={240} disabled={stale || busy}
                onChange={event => setDescription(event.currentTarget.value)} />
              <label htmlFor="configuration-json">Configuration JSON</label>
              <textarea id="configuration-json" spellCheck={false} value={editor} maxLength={fileLimit} rows={13}
                disabled={stale || busy} onChange={event => setEditor(event.currentTarget.value)} />
            </div>
            <div className="configuration-actions">
              <button type="button" disabled={busy || stale || !dirty} onClick={() => void action(save, "Draft saved.")}>Save draft</button>
              <button type="button" disabled={busy || dirty || stale} onClick={() => void action(async () => {
                updateDraft(await call<Draft>("/validate", csrf, { token: draft.token }));
              }, "The entire configuration and its profiles passed validation.")}>Validate</button>
              <button type="button" disabled={busy || dirty || stale} onClick={() => void action(async () => {
                setComparison(await call<Comparison>(`/compare?draft=${encodeURIComponent(draft.token)}`));
              })}>Compare with active</button>
              <button type="button" disabled={busy || dirty || stale || !draft.validated}
                onClick={() => setConfirmation("activate")}>Activate…</button>
              <button type="button" disabled={busy} onClick={() => setConfirmation("discard")}>Discard…</button>
            </div>
          </>
        ) : (
          <>
            <p>Create a draft from the active revision or import a versioned configuration file.</p>
            <div className="configuration-actions">
              <button type="button" disabled={busy} onClick={() => void action(async () => {
                updateDraft(await call<Draft>("/draft", csrf, { active_id: state.active.id }));
              })}>Create draft</button>
              <label className="configuration-file">Import JSON <input type="file" accept=".json,application/json"
                disabled={busy} onChange={importFile} /></label>
            </div>
          </>
        )}
        {comparison && !dirty && (
          <section aria-label="Revision comparison" className="configuration-comparison">
            <h3>Changes from active revision</h3>
            {comparison.changes.length ? (
              <div className="configuration-table">
                <table>
                  <thead><tr><th>Field</th><th>Active</th><th>Draft</th></tr></thead>
                  <tbody>{comparison.changes.map(change => <tr key={change.path}>
                    <th scope="row">{change.path}</th><td><code>{show(change.active)}</code></td><td><code>{show(change.draft)}</code></td>
                  </tr>)}</tbody>
                </table>
              </div>
            ) : <p>The saved draft matches the active configuration.</p>}
            {comparison.truncated && <p>Showing the first 128 changes.</p>}
          </section>
        )}
      </section>

      {confirmation && (
        <section className="admin-card" ref={confirmationPanel} tabIndex={-1} aria-labelledby="configuration-confirm">
          <h2 id="configuration-confirm">{confirmation === "activate" ? "Activate validated draft?"
            : confirmation === "discard" ? "Discard this draft?" : "Restore historical revision?"}</h2>
          <p>{confirmation === "activate" ? "New estimates will use this revision. Estimates in progress keep their current inputs."
            : confirmation === "discard" ? "This removes the draft and keeps the activation history."
            : `Restore ${confirmation.description || confirmation.id.slice(0, 12)} as a new revision.`}</p>
          <div className="configuration-actions">
            <button type="button" disabled={busy || (confirmation === "activate" && (dirty || stale))} onClick={confirm}>Confirm</button>
            <button type="button" disabled={busy} onClick={() => setConfirmation(null)}>Cancel</button>
          </div>
        </section>
      )}

      {history && (
        <>
          <section className="admin-card">
            <h2>Revision history</h2>
            <RevisionTable revisions={history.revisions} activeId={state.active.id} busy={busy} select={setConfirmation} download={download} />
            <div className="configuration-actions">
              {offsets.revisions > 0 && <button type="button" disabled={busy} onClick={() => paginate(offsets.revisions - pageSize, offsets.audit)}>Previous revisions</button>}
              {history.next_offset !== null && <button type="button" disabled={busy} onClick={() => paginate(history.next_offset!, offsets.audit)}>Next revisions</button>}
            </div>
          </section>
          <section className="admin-card">
            <h2>Audit history</h2>
            <ul className="configuration-audit">
              {history.audit.map(entry => <li key={entry.id}>
                {entry.action.replaceAll("_", " ")} · {entry.actor} · {date(entry.at)}
                {(entry.revision_id || entry.draft_id) && <code>{(entry.revision_id ?? entry.draft_id)?.slice(0, 12)}</code>}
              </li>)}
            </ul>
            <div className="configuration-actions">
              {offsets.audit > 0 && <button type="button" disabled={busy} onClick={() => paginate(offsets.revisions, offsets.audit - pageSize)}>Previous audit entries</button>}
              {history.next_audit_offset !== null && <button type="button" disabled={busy} onClick={() => paginate(offsets.revisions, history.next_audit_offset!)}>Next audit entries</button>}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
