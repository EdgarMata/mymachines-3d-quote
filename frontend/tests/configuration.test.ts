import assert from "node:assert/strict";
import { test } from "node:test";
import type { Configuration, Machine, MachineCosts } from "../src/admin/configuration.ts";
import {
  machineIndicators, machineKey, moveMachine, pricingFieldValidation, quotingAvailable, readNumber, usableMachineOrder, validLabel,
  wattsFromKilowatts, withMachine, withMaterial,
} from "../src/admin/configurationFields.ts";
import { type ProfileVersion, associateProfile, profileTargets } from "../src/admin/profileConfiguration.ts";

const machine: Machine = {
  label: "Synthetic machine", pricing_name: "Synthetic", nozzle_diameter_mm: 0.4,
  build_volume_mm: { x: 200, y: 200, z: 200 }, operational: true, profile_ready: false, quoting_enabled: false,
};
const machineCosts: MachineCosts = {
  purchase_cost_eur: 1800, residual_value_eur: 300, lifetime_hours: 3000, maintenance_cost_per_hour_eur: 0.1875,
  average_power_kw: 0.3125, setup_minutes: 7.5, postprocess_minutes_per_piece: 2.5,
};
const rates = { energy: { electricity_cost_per_kwh_eur: 0.28 }, labour: { cost_per_hour_eur: 24 } };

test("numeric controls preserve units and reject incomplete or out-of-range values", () => {
  for (const raw of ["", " ", ".", "1e", "1.2.3", "Infinity", "NaN", "1e500", "0x12", "-1", "-0.01", "1e-500"]) {
    assert.equal(readNumber(raw), undefined, raw);
  }
  assert.equal(readNumber("0"), 0);
  assert.equal(readNumber("0", { positive: true }), undefined);
  assert.equal(readNumber("10.1", { maximum: 10 }), undefined);
  assert.equal(readNumber("100", { maximum: 100, exclusiveMaximum: true }), undefined);
  assert.equal(readNumber("99,99", { maximum: 100, exclusiveMaximum: true }), 99.99);
  assert.equal(readNumber("312.5", {}, -3), 0.3125);
  assert.equal(wattsFromKilowatts(0.3125), "312.5");
  assert.equal(wattsFromKilowatts(0.00005), "0.05");
  for (const power of [0, 0.12345678901234567, 1.7e-308, Number.MIN_VALUE, Number.MAX_VALUE]) {
    assert.equal(readNumber(wattsFromKilowatts(power), {}, -3), power);
  }
});

test("derived costs match the synthetic reference case in the authoritative pricing tests", () => {
  const values = machineIndicators(machineCosts, rates);
  assert.deepEqual(values, { depreciation: 0.5, maintenance: 0.1875, electricity: 0.08750000000000001,
    operating: 0.775, setup: 3, postprocess: 1 });
  assert.equal(machineIndicators({ ...machineCosts, residual_value_eur: 2000 }, rates).depreciation, 0);
  assert.equal(machineIndicators({ ...machineCosts, lifetime_hours: undefined }, rates).operating, undefined);
});

test("the pricing summary clears as soon as the last invalid field is corrected", () => {
  const fields = { electricity: "0.28", labour: "24", failure: "100", margin: "", minimum: "27.50" };
  const message = "Complete each pricing field with a valid number.";
  assert.deepEqual(pricingFieldValidation(fields, false), { values: null, error: "" });
  assert.deepEqual(pricingFieldValidation(fields, true), { values: null, error: message });
  assert.deepEqual(pricingFieldValidation({ ...fields, failure: "9.5" }, true), { values: null, error: message });
  assert.deepEqual(pricingFieldValidation({ ...fields, failure: "9.5", margin: "20" }, true), {
    values: { electricity: 0.28, labour: 24, failure: 9.5, margin: 20, minimum: 27.5 }, error: "",
  });
});

test("machine availability combines profile readiness and operational flags", () => {
  const ready = { ...machine, profile_ready: true, quoting_enabled: true, machine_profile: "approved.json" };
  assert(quotingAvailable(ready));
  assert(!quotingAvailable({ ...ready, operational: false }));
  assert(!quotingAvailable({ ...ready, machine_profile: undefined }));
  assert(!quotingAvailable({ ...ready, profile_ready: false }));
  assert(!quotingAvailable({ ...ready, quoting_enabled: false }));
  assert(machineKey.test("synthetic_02"));
  assert(!machineKey.test("synthetic-02"));
  assert(validLabel("Synthetic prototype"));
  assert(!validLabel(" \n"));
});

function configurationFixture(): Configuration {
  return {
    schema_version: 1, integrations: { schema_version: 1 }, analytics: { schema_version: 1 }, storage: { schema_version: 1 },
    machine_order: ["first", "second"],
    catalogue: {
      default_machine: "first", default_material: "PLA", default_quality: "standard",
      machines: { first: machine, second: machine },
      materials: { PLA: { label: "PLA", filament_profile: "pla.json", qualities: ["standard"] } },
      qualities: { standard: { label: "Standard", layer_height_mm: 0.2, process_profile: "standard.json" } },
    },
    pricing: {
      ...rates, schema_version: 1, configuration_kind: "demonstration", currency: "EUR", risk: { failure_rate_percent: 8 },
      commercial: { target_margin_percent: 20, minimum_order_eur: 27 },
      machines: { first: machineCosts, second: machineCosts }, materials: { PLA: { cost_per_kg_eur: 16 } },
    },
  };
}

test("catalogue edits preserve other sections and add their matching price records", () => {
  const original = configurationFixture();
  const order = moveMachine(original.machine_order, "second", -1);
  assert.deepEqual(order, ["second", "first"]);
  assert.deepEqual(usableMachineOrder(["unknown", "constructor", "second", "second"], original.catalogue.machines), order);
  assert.strictEqual(moveMachine(order, "second", -1), order);
  const expanded = withMachine(original, "new_machine", machine, machineCosts, order, "second");
  const combined = withMaterial(expanded, "PETG", { label: "PETG", filament_profile: "petg.json", qualities: ["standard"] },
    21.75, { material: "PETG", quality: "standard" });
  assert.deepEqual(combined.machine_order, ["second", "first", "new_machine"]);
  assert.equal(combined.catalogue.default_machine, "second");
  assert.deepEqual(Object.keys(combined.catalogue.machines), Object.keys(combined.pricing.machines));
  assert.deepEqual(Object.keys(combined.catalogue.materials), Object.keys(combined.pricing.materials));
  assert.equal(combined.pricing.materials.PETG.cost_per_kg_eur, 21.75);
  assert.equal(combined.catalogue.default_material, "PETG");
  assert.equal(combined.catalogue.default_quality, "standard");
  assert.equal(combined.pricing.configuration_kind, "demonstration");
  assert.strictEqual(combined.pricing.commercial, original.pricing.commercial);
  assert.strictEqual(combined.storage, original.storage);
  assert.strictEqual(combined.catalogue.qualities, original.catalogue.qualities);
  assert.deepEqual(original.machine_order, ["first", "second"]);
  assert.equal(original.pricing.materials.PETG, undefined);
});

test("managed profile associations update only the selected draft catalogue entries", () => {
  const original = configurationFixture();
  const version: ProfileVersion = {
    id: "synthetic", identity: "processes/standard.json", filename: "standard.json", name: "Synthetic profile",
    category: "processes", reference: "managed-synthetic.json", sha256: "synthetic", size: 10,
    metadata: { layer_height_mm: 0.28 }, verification: "structural", created_at: 1, actor: "administrator",
    legacy: false, retired: false, revisions: [], test_count: 0,
  };
  const configured = associateProfile(original, version, "standard");
  assert.equal(configured.catalogue.qualities.standard.process_profile, version.reference);
  assert.equal(configured.catalogue.qualities.standard.layer_height_mm, 0.28);
  assert.equal(configured.catalogue.default_quality, "standard");
  assert.strictEqual(configured.pricing, original.pricing);
  assert.strictEqual(configured.catalogue.machines, original.catalogue.machines);
  const additional = associateProfile(configured, version, "synthetic", "Synthetic quality");
  assert.equal(additional.catalogue.qualities.synthetic.label, "Synthetic quality");
  assert.deepEqual(additional.catalogue.materials.PLA.qualities, ["standard"]);
  const filament = { ...version, category: "filaments" as const, metadata: { material_id: "PLA" } };
  assert.deepEqual(profileTargets(original, filament), [["PLA", "PLA"]]);
  assert.throws(() => associateProfile(original, filament, "PETG"));
  assert.throws(() => associateProfile(original, { ...version, retired: true }, "standard"));
});
