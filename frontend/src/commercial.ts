import { responseError } from "./apiErrors.ts";

export type EstimateAuthorization = {
  estimate_reference: string;
  authorization_token: string;
  expires_at: number;
};
export type CommercialOptions = {
  email_estimate: boolean;
  manufacturing_quote: boolean;
  analytics?: boolean;
  campaign_attribution?: boolean;
  development_preview?: boolean;
  privacy_notice?: {
    version: string;
    text: string;
    request_retention_days: number;
    manufacturing_retention_days: number;
  };
};
export type LeadKind = "email_estimate" | "manufacturing_quote";
export type Contact = {
  email: string;
  full_name: string;
  privacy_notice_version: string;
  privacy_acknowledged: boolean;
  marketing_consent: boolean;
  company?: string;
  phone?: string;
  additional_requirements?: string;
};

export function authorizationFresh(auth: EstimateAuthorization, now = Date.now()) {
  return Number.isFinite(auth.expires_at) && auth.expires_at * 1000 > now;
}

export function estimateGate() {
  let generation = 0;
  return { invalidate: () => ++generation, current: () => generation,
    accepts: (version: number) => version === generation };
}

export async function submitLead(kind: LeadKind, auth: EstimateAuthorization,
  contact: Contact, key: string, file: File | null, signal?: AbortSignal,
  transport: typeof fetch = fetch, measurement: Record<string, string> = {}) {
  if (!authorizationFresh(auth)) throw new Error("This estimate has expired. Please calculate a new estimate.");
  const headers: Record<string, string> = {
    ...measurement, Authorization: `Bearer ${auth.authorization_token}`, "Idempotency-Key": key,
  };
  const metadata = { ...contact, estimate_reference: auth.estimate_reference };
  let body: BodyInit;
  if (kind === "manufacturing_quote") {
    if (!file) throw new Error("The original STL is required. Please calculate a new estimate.");
    const form = new FormData();
    form.append("metadata", JSON.stringify(metadata));
    form.append("file", file);
    body = form;
  } else {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(metadata);
  }
  const path = kind === "email_estimate" ? "email-estimate" : "manufacturing-quote";
  const response = await transport(`/api/commercial/requests/${path}`, { method: "POST", headers, body, signal });
  if (response.status === 503) throw new Error("Commercial requests are temporarily unavailable. Your estimate is still available. Please try again later.");
  if (!response.ok) throw new Error(await responseError(response, "Unable to save the request. Please try again."));
  const receipt = await response.json();
  if (receipt.status !== "recorded" || !/^[0-9a-f]{32}$/.test(receipt.request_reference)
    || typeof receipt.message !== "string") throw new Error("Request status could not be confirmed. Please retry with the same details.");
  return receipt as { request_reference: string; status: "recorded"; message: string };
}
