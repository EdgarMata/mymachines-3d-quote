import type { Configuration } from "./configuration";

export const profileCategories = [
  ["printers", "Printers"], ["filaments", "Filaments"], ["processes", "Processes"],
] as const;
export type ProfileCategory = typeof profileCategories[number][0];
export type Engine = { name: string; version: string; architecture: string; dependencies: Record<string, string> };
export type ProfilePreview = {
  filename: string;
  category: ProfileCategory;
  name: string;
  sha256: string;
  size: number;
  metadata: {
    inherits?: string;
    nozzle_mm?: number;
    height_mm?: number;
    printable_area?: string[];
    material_id?: string;
    diameter_mm?: number;
    density?: number;
    layer_height_mm?: number;
    compatible_printers?: string[];
  };
  verification: "structural";
};
export type ProfileVersion = ProfilePreview & {
  id: string;
  identity: string;
  reference: string;
  created_at: number;
  actor: string;
  legacy: boolean;
  retired: boolean;
  revisions: string[];
  test_count: number;
};
export type ProfileInventory = {
  engine: Engine;
  versions: ProfileVersion[];
  storage: { bytes: number; max_bytes: number; versions: number; max_versions: number; tests: number; max_tests: number };
};
export type ProfileUpload = { category: ProfileCategory; filename: string; contents: string };
export type Calibration = {
  outcome: "passed";
  engine: Engine;
  calibration: string;
  profiles: Record<ProfileCategory, string>;
  print_time_seconds: number;
  filament_g: number;
  layers: number;
  cached: boolean;
};

export function associateProfile(configuration: Configuration, profile: ProfileVersion, id: string, newQualityLabel?: string): Configuration {
  if (profile.retired) throw new Error("The selected profile version is retired.");
  const catalogue = configuration.catalogue;
  if (profile.category === "printers" && Object.hasOwn(catalogue.machines, id)) {
    return { ...configuration, catalogue: { ...catalogue, machines: {
      ...catalogue.machines,
      [id]: { ...catalogue.machines[id], machine_profile: profile.reference },
    } } };
  }
  if (profile.category === "filaments" && id === profile.metadata.material_id && Object.hasOwn(catalogue.materials, id)) {
    return { ...configuration, catalogue: { ...catalogue, materials: {
      ...catalogue.materials,
      [id]: { ...catalogue.materials[id], filament_profile: profile.reference },
    } } };
  }
  if (profile.category === "processes" && profile.metadata.layer_height_mm !== undefined) {
    const quality = Object.hasOwn(catalogue.qualities, id) ? catalogue.qualities[id] : undefined;
    const label = quality?.label ?? newQualityLabel;
    if (label) return { ...configuration, catalogue: { ...catalogue, qualities: {
      ...catalogue.qualities,
      [id]: { ...quality, label, layer_height_mm: profile.metadata.layer_height_mm,
        process_profile: profile.reference },
    } } };
  }
  throw new Error("Select a compatible draft target.");
}

export function profileTargets(configuration: Configuration, profile: ProfileVersion) {
  const catalogue = configuration.catalogue;
  if (profile.category === "printers") return Object.entries(catalogue.machines).map(([id, machine]) => [id, machine.label]);
  if (profile.category === "filaments") return Object.entries(catalogue.materials)
    .filter(([id]) => id === profile.metadata.material_id).map(([id, material]) => [id, material.label]);
  return Object.entries(catalogue.qualities).map(([id, quality]) => [id, quality.label]);
}
