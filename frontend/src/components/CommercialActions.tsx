import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { authorizationFresh, submitLead } from "../commercial";
import type { CommercialOptions, Contact, EstimateAuthorization, LeadKind } from "../commercial";

export default function CommercialActions({ auth, file, measurement }: {
  auth: EstimateAuthorization; file: File | null; measurement: () => Record<string, string>;
}) {
  const [options, setOptions] = useState<CommercialOptions | null>(null);
  const [kind, setKind] = useState<LeadKind | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [expired, setExpired] = useState(() => !authorizationFresh(auth));
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/commercial/options", { signal: controller.signal, cache: "no-store" })
      .then(async response => {
        if (response.ok && !controller.signal.aborted) setOptions(await response.json());
      }).catch(() => { /* An optional integration must never interrupt the estimate. */ });
    let timer: ReturnType<typeof setTimeout>;
    function checkExpiration() {
      const remaining = auth.expires_at * 1000 - Date.now();
      if (remaining <= 0) setExpired(true);
      else timer = setTimeout(checkExpiration, Math.min(remaining, 2147483647));
    }
    timer = setTimeout(checkExpiration, 0);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [auth.expires_at, refresh]);
  if (expired) return <p>Estimate authorization has expired. Calculate a new estimate to make a request.</p>;
  if (!options?.development_preview || !options.privacy_notice
    || (!options.email_estimate && !options.manufacturing_quote)) return null;
  return <section className="commercial-actions" aria-label="Optional commercial requests">
    <h3>Would you like to take the next step?</h3>
    <p>Local development preview: requests are saved locally. No email or CRM delivery is active.</p>
    <div className="commercial-buttons">
      {options.email_estimate && <button type="button" onClick={() => setKind("email_estimate")}>Email Me This Estimate</button>}
      {options.manufacturing_quote && file && <button type="button" onClick={() => setKind("manufacturing_quote")}>Request a Manufacturing Quote</button>}
    </div>
    {kind && <CommercialForm key={kind} kind={kind} auth={auth} file={file}
      notice={options.privacy_notice} measurement={measurement} close={() => setKind(null)}
      refresh={() => { setOptions(null); setKind(null); setRefresh(value => value + 1); }} />}
  </section>;
}

function CommercialForm({ kind, auth, file, notice, close, refresh, measurement }: {
  kind: LeadKind; auth: EstimateAuthorization; file: File | null;
  notice: NonNullable<CommercialOptions["privacy_notice"]>; close: () => void; refresh: () => void;
  measurement: () => Record<string, string>;
}) {
  const manufacturing = kind === "manufacturing_quote";
  const [contact, setContact] = useState<Contact>({ email: "", full_name: "", privacy_notice_version: notice.version,
    privacy_acknowledged: false, marketing_consent: false,
    ...(manufacturing ? { company: "", phone: "", additional_requirements: "" } : {}) });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [receipt, setReceipt] = useState("");
  const key = useRef<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const busy = useRef(false);
  useEffect(() => () => controller.current?.abort(), []);
  function update(field: keyof Contact, value: string | boolean) {
    key.current = null;
    setContact(current => ({ ...current, [field]: value }));
    setError("");
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setPending(true); setError("");
    controller.current = new AbortController();
    key.current ??= crypto.randomUUID();
    try {
      const result = await submitLead(kind, auth, contact, key.current, file, controller.current.signal, fetch, measurement());
      if (!controller.current.signal.aborted) setReceipt(result.message);
    } catch (reason) {
      if (!controller.current.signal.aborted) setError(reason instanceof Error ? reason.message : "Unable to save the request.");
    } finally { busy.current = false; setPending(false); }
  }
  if (receipt) return <div role="status"><p>{receipt}</p><button type="button" onClick={close}>Close</button></div>;
  return <form className="commercial-form" onSubmit={submit}>
    <h4>{manufacturing ? "Manufacturing request" : "Estimate email request"}</h4>
    <p>Optional: no account, billing address or tax identification is required.</p>
    <fieldset disabled={pending}>
      <label>Email address<input type="email" required maxLength={254} autoComplete="email" value={contact.email}
        onChange={event => update("email", event.target.value)} /></label>
      <label>{manufacturing ? "Full name" : "Name (optional)"}<input required={manufacturing} maxLength={120}
        autoComplete="name" value={contact.full_name} onChange={event => update("full_name", event.target.value)} /></label>
      {manufacturing && <>
        <label>Company (optional)<input maxLength={160} autoComplete="organization" value={contact.company}
          onChange={event => update("company", event.target.value)} /></label>
        <label>Phone (optional)<input type="tel" maxLength={40} autoComplete="tel" value={contact.phone}
          onChange={event => update("phone", event.target.value)} /></label>
        <label>Additional requirements (optional)<textarea maxLength={2000} value={contact.additional_requirements}
          onChange={event => update("additional_requirements", event.target.value)} /></label>
        <p>Original STL: {file?.name}. Stored privately and eligible for deletion after {notice.manufacturing_retention_days} days. Cleanup and backups may delay removal.</p>
      </>}
      {!manufacturing && <p>Your STL will not be retained for this action.</p>}
      <aside className="commercial-privacy"><h4>Privacy information</h4><p>{notice.text}</p>
        <p>Request retention: {notice.request_retention_days} days. Expired data may remain until cleanup or backup expiry.</p></aside>
      <label className="commercial-check"><input type="checkbox" required checked={contact.privacy_acknowledged}
        onChange={event => update("privacy_acknowledged", event.target.checked)} />I have read the privacy information above.</label>
      <label className="commercial-check"><input type="checkbox" checked={contact.marketing_consent}
        onChange={event => update("marketing_consent", event.target.checked)} />I would like to receive marketing communications (optional).</label>
      <button type="submit">{pending ? "Saving request..." : "Save request"}</button>
      <button type="button" onClick={close}>Cancel</button>
    </fieldset>
    {pending && <p role="status">Saving your request...</p>}
    {error && <div><p role="alert">{error}</p><button type="button" onClick={refresh}>Refresh request options</button></div>}
  </form>;
}
