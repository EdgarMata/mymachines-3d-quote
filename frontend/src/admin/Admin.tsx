import { type FormEvent, useEffect, useRef, useState } from "react";
import AppearanceSelector from "../components/AppearanceSelector";
import LicenseFooter from "../components/LicenseFooter";
import ConfigurationHistory from "./ConfigurationHistory";
import ConfigurationSettings, { type SettingsSection } from "./ConfigurationSettings";
import type { ConfigurationRevision } from "./configuration";
import { AnalyticsReport, Dashboard, IntegrationsPage } from "./CommercialOperations";
import { SecurityPage, StoragePage } from "./Maintenance";
import type { Operations } from "./commercialOperations";
import "./admin.css";

const sections = [
  { path: "/admin", title: "Dashboard", purpose: "Review estimate and commercial activity." },
  { path: "/admin/machines", title: "Machines", purpose: "Manage printer availability, build volumes and machine costs." },
  { path: "/admin/materials", title: "Materials", purpose: "Manage material compatibility and purchase costs." },
  { path: "/admin/print-profiles", title: "Print Profiles", purpose: "Manage validated print profiles and process parameters." },
  { path: "/admin/pricing", title: "Pricing", purpose: "Manage pricing inputs, commercial margins and minimum order values." },
  { path: "/admin/integrations", title: "Integrations", purpose: "Review CRM and transactional email status and delivery queues." },
  { path: "/admin/analytics", title: "Analytics", purpose: "Review private activity reports and manage approved campaigns." },
  { path: "/admin/storage", title: "Storage", purpose: "Review private storage capacity, retention and cleanup." },
  { path: "/admin/configuration-history", title: "Configuration History", purpose: "Review, activate and roll back validated configuration revisions." },
  { path: "/admin/security", title: "Security", purpose: "Review operator access, administration controls and audit history." },
];

const settingsSections: Record<string, SettingsSection> = {
  "/admin/machines": "machines",
  "/admin/materials": "materials",
  "/admin/print-profiles": "print-profiles",
  "/admin/pricing": "pricing",
};

type AdminState = "checking" | "sign-in" | "active" | "disabled" | "unavailable";
const api = "/api/admin";

function Navigation({ path }: { path: string }) {
  return (
    <nav aria-label="Administration">
      {sections.map(section => (
        <a key={section.path} href={section.path} aria-current={section.path === path ? "page" : undefined}>
          {section.title}
        </a>
      ))}
    </nav>
  );
}

export default function Admin() {
  const path = window.location.pathname.replace(/\/+$/, "");
  const section = sections.find(item => item.path === path);
  const [state, setState] = useState<AdminState>("checking");
  const [csrf, setCsrf] = useState<string | null>(null);
  const [dashboard, setDashboard] = useState<Operations | null>(null);
  const [applicationOrigin, setApplicationOrigin] = useState("");
  const [revision, setRevision] = useState<ConfigurationRevision | null>(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [unsafeToLeave, setUnsafeToLeave] = useState(false);
  const passwordInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!unsafeToLeave) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsafeToLeave]);

  useEffect(() => {
    document.title = "MyMachines | Administration";
    const controller = new AbortController();
    async function checkSession() {
      try {
        const response = await fetch(`${api}/session`, { signal: controller.signal });
        if (response.ok) {
          const data = await response.json();
          setCsrf(data.csrf_token);
          setState("active");
        } else {
          setState(response.status === 401 ? "sign-in" : response.status === 404 ? "disabled" : "unavailable");
        }
      } catch {
        if (!controller.signal.aborted) setState("unavailable");
      }
    }
    void checkSession();
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!csrf || section?.path !== "/admin") return;
    const controller = new AbortController();
    async function loadDashboard() {
      try {
        const response = await fetch(`${api}/integrations`, { signal: controller.signal });
        if (response.ok) setDashboard(await response.json());
        if (response.status === 401 || response.status === 404) {
          setCsrf(null);
          setDashboard(null);
          setState(response.status === 401 ? "sign-in" : "disabled");
        }
      } catch {
        // The dashboard already shows unavailable states while data is missing.
      }
    }
    void loadDashboard();
    void fetch(`${api}/configuration/active`, { signal: controller.signal }).then(async response => {
      if (response.ok && !controller.signal.aborted) setRevision(await response.json());
    }).catch(() => { /* The card keeps its unavailable state. */ });
    return () => controller.abort();
  }, [csrf, section]);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = passwordInput.current?.value;
    if (busy || !password) return;
    const form = event.currentTarget;
    setBusy(true);
    setFeedback("");
    try {
      const response = await fetch(`${api}/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      if (response.ok) {
        const data = await response.json();
        form.reset();
        setCsrf(data.csrf_token);
        setState("active");
      } else if (response.status === 429) {
        setFeedback("Too many sign-in attempts. Try again shortly.");
      } else if (response.status === 404 || response.status >= 500) {
        form.reset();
        setState(response.status === 404 ? "disabled" : "unavailable");
      } else {
        setFeedback("Sign-in failed.");
      }
    } catch {
      setFeedback("Sign-in is temporarily unavailable.");
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    if (!csrf || busy) return;
    if (unsafeToLeave && !window.confirm("Sign out and discard your unsaved configuration edits?")) return;
    setBusy(true);
    setFeedback("");
    try {
      const response = await fetch(`${api}/logout`, {
        method: "POST",
        headers: { "X-Admin-CSRF": csrf },
      });
      if (response.ok || response.status === 401 || response.status === 404) {
        setCsrf(null);
        setDashboard(null);
        setRevision(null);
        setState(response.status === 404 ? "disabled" : "sign-in");
      } else {
        setFeedback("Sign-out failed. Try again.");
      }
    } catch {
      setFeedback("Sign-out failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="admin-page">
      <header className="admin-topbar">
        <a href="/admin" className="admin-brand">
          <strong>MYMACHINES</strong>
          <span>Administration</span>
        </a>
        <div className="admin-topbar-actions">
          <AppearanceSelector />
          {state === "active" && (
            <details className="admin-account">
              <summary>Administrator</summary>
              <div>
                <a href="/">Public quotation</a>
                <button type="button" disabled={busy} onClick={signOut}>Sign out</button>
              </div>
            </details>
          )}
        </div>
      </header>

      {state === "active" ? (
        <div className="admin-workspace">
          <aside className="admin-sidebar"><Navigation path={path} /></aside>
          <details className="admin-mobile-nav">
            <summary>Administration navigation</summary>
            <Navigation path={path} />
          </details>
          <main className="admin-content">
            <h1>{section?.title ?? "Page unavailable"}</h1>
            {section && <p className="admin-description">{section.purpose}</p>}
            {feedback && <p className="admin-error" role="alert">{feedback}</p>}
            {section?.path === "/admin" ? <Dashboard operations={dashboard} revision={revision} />
              : path === "/admin/configuration-history" && csrf
                ? <ConfigurationHistory csrf={csrf} onUnsafeToLeave={setUnsafeToLeave} />
              : path === "/admin/integrations" ? <IntegrationsPage />
              : path === "/admin/security" ? <SecurityPage />
              : path === "/admin/storage" && csrf ? <StoragePage csrf={csrf} onUnsafeToLeave={setUnsafeToLeave} />
              : path === "/admin/analytics" && csrf ? <div className="configuration-stack">
                <AnalyticsReport onOrigin={setApplicationOrigin} />
                <ConfigurationSettings section="analytics" csrf={csrf} onUnsafeToLeave={setUnsafeToLeave}
                  applicationOrigin={applicationOrigin} />
              </div>
              : settingsSections[path] && csrf
                ? <ConfigurationSettings section={settingsSections[path]} csrf={csrf} onUnsafeToLeave={setUnsafeToLeave} /> : (
              <section className="admin-card">
                <h2>{section ? "Planned functionality" : "Unknown administration section"}</h2>
                {section
                  ? <p>This section will be available in a later administration milestone.</p>
                  : <p><a href="/admin">Return to the dashboard</a></p>}
              </section>
            )}
          </main>
        </div>
      ) : (
        <main className="admin-entry">
          <section className="admin-card" aria-labelledby="admin-entry-title">
            <h1 id="admin-entry-title">{state === "sign-in" ? "Administrator sign-in" : "Administration"}</h1>
            {state === "sign-in" ? (
              <>
                <p>Sign in with the password set by your operator.</p>
                <form method="post" onSubmit={signIn}>
                  <label htmlFor="admin-password">Password</label>
                  <input id="admin-password" ref={passwordInput} type="password"
                    autoComplete="current-password" required maxLength={256} />
                  {feedback && <p className="admin-error" role="alert">{feedback}</p>}
                  <button type="submit" className="admin-primary" disabled={busy}>
                    {busy ? "Signing in…" : "Sign in"}
                  </button>
                </form>
              </>
            ) : (
              <p role="status">{state === "checking" ? "Checking administrator access…"
                : state === "disabled" ? "Administration is unavailable."
                : "Administration is temporarily unavailable."}</p>
            )}
            <a className="admin-return" href="/">Back to quotation</a>
          </section>
        </main>
      )}
      <LicenseFooter />
    </div>
  );
}
