import type { AnalyticsPreferences } from "./commercialOperations";
import type { StoragePreferences } from "./maintenance";

const endpoint = "/api/admin/configuration";

export type Machine = {
  label: string;
  pricing_name: string;
  nozzle_diameter_mm: number;
  build_volume_mm: { x: number; y: number; z: number };
  machine_profile?: string | null;
  operational: boolean;
  profile_ready: boolean;
  quoting_enabled: boolean;
};

export type Material = { label: string; filament_profile: string; qualities: string[] };
export type Quality = { label: string; layer_height_mm: number; process_profile: string };

export type Catalogue = {
  default_machine: string;
  default_material: string;
  default_quality: string;
  machines: Record<string, Machine>;
  materials: Record<string, Material>;
  qualities: Record<string, Quality>;
};

export type MachineCosts = {
  purchase_cost_eur: number;
  residual_value_eur: number;
  lifetime_hours: number;
  maintenance_cost_per_hour_eur: number;
  average_power_kw: number;
  setup_minutes: number;
  postprocess_minutes_per_piece: number;
};

export type CommercialConfig = {
  schema_version: 1;
  configuration_kind: "demonstration" | "private";
  currency: "EUR";
  energy: { electricity_cost_per_kwh_eur: number };
  labour: { cost_per_hour_eur: number };
  risk: { failure_rate_percent: number };
  commercial: { target_margin_percent: number; minimum_order_eur: number };
  machines: Record<string, MachineCosts>;
  materials: Record<string, { cost_per_kg_eur: number }>;
};

export type Configuration = {
  schema_version: 1;
  pricing: CommercialConfig;
  catalogue: Catalogue;
  machine_order: string[];
  integrations: { schema_version: 1 };
  analytics: { schema_version: 1; preferences?: AnalyticsPreferences | null };
  storage: { schema_version: 1; preferences?: StoragePreferences | null };
};

export type ConfigurationRevision = {
  id: string;
  digest: string;
  description: string;
  created_at: number;
  activated_at: number;
  actor: string;
  source_revision: string | null;
  rollback_of: string | null;
  profiles_available?: boolean | null;
};

export type Draft = {
  id: string;
  token: string;
  source_revision: string;
  description: string;
  created_at: number;
  validated: boolean;
  configuration: Configuration;
};

export type ConfigurationState = { active: ConfigurationRevision; draft: Draft | null };
export type FilamentProfile = { name: string; material_id: string; label?: string };
export type ConfigurationEditorState = ConfigurationState & {
  active_configuration: Configuration;
  filament_profiles: FilamentProfile[];
  managed_profiles: boolean;
  printer_profiles: Record<string, string>;
};
export type Comparison = { changes: { path: string; active: unknown; draft: unknown }[]; truncated: boolean };

export class ConfigurationError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function configurationRequest<T>(
  path: string, csrf?: string, payload?: object | string, method = "POST", signal?: AbortSignal,
): Promise<T> {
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
