export const campaignFields = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"] as const;
export type CampaignField = typeof campaignFields[number];
export type Campaign = { utm_source: string } & Partial<Record<Exclude<CampaignField, "utm_source">, string>>;
export type CampaignInputs = Record<CampaignField, string>;
export type AnalyticsPreferences = {
  measurement: boolean;
  campaign_attribution: boolean;
  campaigns: Campaign[];
  retention_seconds: number;
  database_bytes: number;
};

const retentionUnits = [["days", 86400], ["h", 3600], ["min", 60], ["s", 1]] as const;
const storageUnits = [["GiB", 1024 ** 3], ["MiB", 1024 ** 2], ["KiB", 1024], ["B", 1]] as const;
type Units = readonly (readonly [string, number])[];

function formatQuantity(value: number, units: Units) {
  // Use smaller units when a short decimal would lose precision.
  const scaled = BigInt(value) * 1000n;
  const [unit, factor] = units.find(([, size]) => value >= size && scaled % BigInt(size) === 0n) ?? units[units.length - 1];
  return `${value / factor} ${unit === "days" && value === factor ? "day" : unit}`;
}

function parseQuantity(text: string, units: Units, min: number, max: number) {
  if (text.length > 48) return undefined;
  const parts = /^(\d+)(?:[.,](\d+))? *([a-z]+)$/i.exec(text.trim());
  if (!parts) return undefined;
  const [, whole, fraction = "", suffix] = parts;
  const unit = suffix.toLowerCase();
  const factor = units.find(([label]) => label.toLowerCase() === (unit === "day" ? "days" : unit))?.[1];
  if (factor === undefined) return undefined;
  // Test exact divisibility before converting to the integer API representation.
  const numerator = BigInt(whole + fraction) * BigInt(factor);
  const denominator = 10n ** BigInt(fraction.length);
  if (numerator % denominator !== 0n) return undefined;
  const result = Number(numerator / denominator);
  return result >= min && result <= max ? result : undefined;
}

export const formatRetention = (seconds: number) => formatQuantity(seconds, retentionUnits);
export const formatDatabaseBudget = (bytes: number) => formatQuantity(bytes, storageUnits);
export const parseRetention = (text: string) => parseQuantity(text, retentionUnits, 60, 90 * 86400);
export const parseDatabaseBudget = (text: string) => parseQuantity(text, storageUnits, 128 * 1024, 64 * 1024 ** 2);
export const parseStorageDuration = (text: string, maximum: number) => parseQuantity(text, retentionUnits, 1, maximum);
export const parseStorageCapacity = (text: string, minimum: number, maximum: number) => parseQuantity(text, storageUnits, minimum, maximum);

export const eventLabels = {
  application_visit: "Page observations",
  model_upload_started: "Model selections",
  analysis_completed: "Analyses completed",
  estimate_requested: "Handled estimate outcomes",
  estimate_succeeded: "Successful estimates",
  estimate_failed: "Failed estimates",
  estimate_manual_review: "Estimates needing review",
  email_estimate_requested: "Estimate email requests",
  manufacturing_quote_requested: "Manufacturing requests",
  crm_lead_confirmed: "CRM leads",
  crm_opportunity_confirmed: "CRM opportunities",
  email_accepted_by_odoo: "Emails accepted by Odoo",
} as const;
export type EventKey = keyof typeof eventLabels;
export type EventCounts = Record<EventKey, number>;

export const ratioLabels = {
  successful_estimates_per_request: "Successful estimates per handled outcome",
  email_estimate_requests_per_success: "Email requests per successful estimate",
  manufacturing_requests_per_success: "Manufacturing requests per successful estimate",
} as const;
export type Ratios = Record<keyof typeof ratioLabels, number | null>;
export type CampaignGroup = {
  source: string | null;
  medium: string | null;
  campaign: string | null;
  counts: EventCounts;
  ratios: Ratios;
};

export type Report = {
  version: 1;
  from: number;
  to_exclusive: number;
  retained_from: number;
  counts: EventCounts;
  ratios: Ratios;
  campaigns?: CampaignGroup[];
  campaigns_truncated?: boolean;
};

export type ReportFrame = {
  status: "unavailable" | "failed" | "empty" | "ready";
  environment: string;
  application_origin: string;
  runtime: {
    measurement: boolean;
    campaign_attribution: boolean;
    retention_seconds: number;
    database_bytes: number;
    campaign_count: number;
  };
  report: Report | null;
};

export const featureLabels = {
  email_estimate: "Estimate email request form",
  manufacturing_quote: "Manufacturing quote request form",
  crm_delivery: "CRM delivery",
  transactional_email: "Transactional email delivery",
  analytics: "First-party measurement",
  campaign_attribution: "Campaign attribution",
  marketing: "Marketing consent prompt",
} as const;
type Feature = { requested: boolean | null; effective: boolean | null; reason: string };

export const queueLabels = {
  pending: "Pending delivery",
  retry: "Retry scheduled",
  retry_due: "Retry due now",
  active_lease: "Active lease",
  expired_lease: "Expired lease",
  delivered: "Delivered",
  held: "Held for admission",
  suppressed: "Suppressed",
  manual_review: "Needs operator review",
  permanent_failure: "Terminal failure",
} as const;
export type Queue = {
  counts: Record<keyof typeof queueLabels, number>;
  failure_categories: Record<string, number>;
  next_retry_at: number | null;
  binding: "recorded" | "unknown";
  last_success_at: number | null;
  evidence: "recent" | "stale" | "unknown";
};

export type Operations = {
  quote_api: "responding";
  environment: string;
  features: Record<keyof typeof featureLabels, Feature>;
  queue_status: "ready" | "unavailable";
  queues: Record<"odoo" | "email" | "email_internal", Queue> | null;
  worker: "unknown";
  credentials: "worker_only";
  destination: "private_binding";
  email_profile: "odoo_only";
};

export type DateRange = { from: string; through: string; byCampaign: boolean };
const oneDay = 86400;

export function weekRange(now = new Date()): DateRange {
  const end = now.toISOString().slice(0, 10);
  const beginning = new Date(Date.parse(end) - 6 * oneDay * 1000).toISOString().slice(0, 10);
  return { from: beginning, through: end, byCampaign: true };
}

export function reportQuery(range: DateRange, now = new Date()) {
  const start = Date.parse(range.from) / 1000;
  const end = Date.parse(range.through) / 1000 + oneDay;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(range.from) || !/^\d{4}-\d{2}-\d{2}$/.test(range.through)
      || !Number.isInteger(start) || !Number.isInteger(end) || start < 0
      || new Date(start * 1000).toISOString().slice(0, 10) !== range.from
      || new Date((end - oneDay) * 1000).toISOString().slice(0, 10) !== range.through
      || end <= start || end - start > 90 * oneDay || range.through > now.toISOString().slice(0, 10)) {
    throw new Error("Choose an ordered UTC date range of up to 90 days ending today or earlier.");
  }
  return new URLSearchParams({ from: String(start), to: String(end), by_campaign: String(range.byCampaign) });
}

export async function readOperation<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/admin${path}`, { signal });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === "string" ? data.detail : "Operational data is temporarily unavailable.");
  }
  return response.json();
}

export const getOperations = (signal?: AbortSignal) => readOperation<Operations>("/integrations", signal);

export const getReport = (range: DateRange, signal?: AbortSignal) =>
  readOperation<ReportFrame>(`/analytics/report?${reportQuery(range)}`, signal);

export function campaignInputs(campaign?: Campaign): CampaignInputs {
  return Object.fromEntries(campaignFields.map(key => [key, campaign?.[key] ?? ""])) as CampaignInputs;
}

export function campaignTuple(values: CampaignInputs): Campaign {
  const pairs = campaignFields.map(key => [key, values[key]] as const).filter(([, value]) => value !== "");
  if (!values.utm_source || pairs.some(([, value]) => !/^[a-z0-9][a-z0-9_-]{0,47}$/.test(value))) {
    throw new Error("Use a source and lowercase non-identifying slugs of up to 48 characters.");
  }
  return Object.fromEntries(pairs) as Campaign;
}

export function approvedCampaigns(drafts: CampaignInputs[]) {
  if (drafts.length > 32) throw new Error("A catalogue can contain up to 32 campaign combinations.");
  const campaigns = drafts.map(campaignTuple);
  if (new Set(campaigns.map(campaign => JSON.stringify(campaign))).size !== campaigns.length) {
    throw new Error("Campaign combinations must be unique.");
  }
  return campaigns;
}

export function campaignLanding(origin: string, values: CampaignInputs) {
  const landing = new URL("/", origin);
  for (const [key, value] of Object.entries(campaignTuple(values))) landing.searchParams.set(key, value);
  return landing.href;
}

export function deploymentValues(preferences: AnalyticsPreferences) {
  const campaigns = preferences.campaigns.map(campaign => campaignTuple(campaignInputs(campaign)));
  return [
    `COMMERCIAL_ANALYTICS_ENABLED=${preferences.measurement}`,
    `COMMERCIAL_CAMPAIGN_ATTRIBUTION_ENABLED=${preferences.campaign_attribution}`,
    `COMMERCIAL_CAMPAIGN_CATALOG='${JSON.stringify(campaigns)}'`,
    `COMMERCIAL_ANALYTICS_RETENTION_SECONDS=${preferences.retention_seconds}`,
    `COMMERCIAL_ANALYTICS_MAX_DATABASE_BYTES=${preferences.database_bytes}`,
  ].join("\n");
}
