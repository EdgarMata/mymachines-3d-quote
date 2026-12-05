import { formatDatabaseBudget, formatRetention, parseStorageCapacity, parseStorageDuration, type Operations,
  readOperation } from "./commercialOperations.ts";

const maxCommercialSetting = 999_999_999_999;
const fixedDuration = (value: string) => parseStorageDuration(value, maxCommercialSetting);
const temporaryDuration = (value: string) => parseStorageDuration(value, Number.MAX_SAFE_INTEGER);
const temporaryInterval = (value: string) => parseStorageDuration(value, 9_223_372_036);
const payloadBudget = (value: string) => parseStorageCapacity(value, 1, maxCommercialSetting);
const databaseBudget = (value: string) => parseStorageCapacity(value, 128 * 1024, maxCommercialSetting);

export const storageFields = [
  { key: "estimate_retention_seconds", name: "Anonymous estimate retention", format: formatRetention, parse: fixedDuration },
  { key: "manufacturing_retention_seconds", name: "Manufacturing file retention", format: formatRetention, parse: fixedDuration },
  { key: "manufacturing_bytes", name: "Manufacturing payload budget", format: formatDatabaseBudget, parse: payloadBudget },
  { key: "commercial_database_bytes", name: "Commercial database budget", format: formatDatabaseBudget, parse: databaseBudget },
  { key: "temporary_retention_seconds", name: "Abandoned workspace retention", format: formatRetention, parse: temporaryDuration },
  { key: "temporary_cleanup_interval_seconds", name: "Workspace recovery interval", format: formatRetention, parse: temporaryInterval },
] as const;

export type StorageKey = typeof storageFields[number]["key"];
export type StoragePreferences = Record<StorageKey, number>;

export function storageInputs(preferences: StoragePreferences) {
  return Object.fromEntries(storageFields.map(field => [field.key, field.format(preferences[field.key])])) as Record<StorageKey, string>;
}

export function storageValues(inputs: Record<StorageKey, string>): StoragePreferences | undefined {
  const values = storageFields.map(field => field.parse(inputs[field.key]));
  if (values.some(value => value === undefined)) return undefined;
  return Object.fromEntries(storageFields.map((field, index) => [field.key, values[index]])) as StoragePreferences;
}

export function capacityStatus(used: number, limit: number) {
  if (used > limit) return "over";
  if (used === limit) return "full";
  if (used >= limit * 0.9) return "near";
  return null;
}

type State = "available" | "unavailable" | "disabled";
type Cleanup = { at: number; status: string; removed_snapshots?: number | null; removed_workspaces?: number };
export type CountBudget = { used: number; limit: number };
type SqliteReport = {
  status: State; budget_bytes: number; volume?: string | null;
  main_bytes?: number | null; journal_bytes?: number; allocated_page_bytes?: number; free_page_bytes?: number;
  eligible?: { snapshots: number; requests: number; manufacturing_files: number }; expired_events?: number;
  revisions?: CountBudget; audit?: CountBudget;
};

export type StorageReport = {
  environment: string;
  stores: Record<"authentication" | "configuration" | "commercial" | "analytics", SqliteReport>;
  volumes: Record<string, { available_bytes: number }>;
  profiles: { status: State; budget_bytes: number; bytes: number | null;
    versions: CountBudget | null; qualifications: CountBudget | null };
  manufacturing: {
    status: State; bytes: number | null; files: number | null; budget_bytes: number; max_upload_bytes: number;
    minimum_database_bytes: number; upload_compatible: boolean; capture: "gated" | "incompatible" | "unavailable" | "full" | "eligible";
  };
  temporary: Record<"uploads" | "analysis" | "slicer", { status: State; volume?: string; workspace_count?: number; partial?: boolean }>;
  effective: StoragePreferences & {
    request_retention_seconds: number; commercial_cleanup_interval_seconds: number; commercial_cleanup_batch_size: number;
    analytics_retention_seconds: number; analytics_database_bytes: number;
  };
  cleanup: { commercial: Cleanup | null; temporary: Cleanup | null };
  backup: "unknown";
};

export type SecurityReport = {
  environment: string;
  administration: {
    enabled: boolean; mechanism: "single_operator_password"; secure_cookie: boolean; http_only: boolean;
    same_site: string; csrf: boolean; mutation_origin_check: boolean; session_seconds: number; session_limit: number;
    login_attempts: number; login_window_seconds: number; sessions: { active: number; expired: number } | null;
  };
  limits: {
    upload_bytes: number; request_bytes: number; triangles: number; quantity: number; processing_slots: number;
    slicer_timeout_seconds: number;
  };
  features: Operations["features"];
  deployment_verification: "unknown";
};

export type AuditReport = {
  status: State; next_offset: number | null;
  events: { sequence: number; action: string; actor: string; at: number | null }[];
};

export const getStorage = (signal: AbortSignal) => readOperation<StorageReport>("/storage", signal);
export const getSecurity = (signal: AbortSignal) => readOperation<SecurityReport>("/security", signal);
export const getAudit = (offset: number, signal: AbortSignal) => readOperation<AuditReport>(`/security/audit?offset=${offset}`, signal);
