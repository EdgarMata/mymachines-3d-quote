import type { CommercialConfig, Configuration, Machine, MachineCosts, Material } from "./configuration";

export type NumberRule = { positive?: boolean; maximum?: number; exclusiveMaximum?: boolean };

function decimalParts(raw: string) {
  const normalized = raw.trim().replace(",", ".");
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(normalized)) return null;
  const [coefficient, exponent = "0"] = normalized.toLowerCase().split("e");
  return { coefficient, exponent: Number(exponent) };
}

export function readNumber(raw: string, rule: NumberRule = {}, exponentShift = 0): number | undefined {
  const parts = decimalParts(raw);
  if (!parts) return undefined;
  const value = Number(`${parts.coefficient}e${parts.exponent + exponentShift}`);
  if (!Number.isFinite(value) || value < 0 || (value === 0 && (rule.positive || /[1-9]/.test(parts.coefficient)))) {
    return undefined;
  }
  if (rule.maximum !== undefined &&
      (rule.exclusiveMaximum ? value >= rule.maximum : value > rule.maximum)) return undefined;
  return value;
}

export const pricingPercentageRule = { maximum: 100, exclusiveMaximum: true };

export function pricingFieldValidation(fields: Record<"electricity" | "labour" | "failure" | "margin" | "minimum", string>,
  submitted: boolean) {
  const electricity = readNumber(fields.electricity);
  const labour = readNumber(fields.labour);
  const failure = readNumber(fields.failure, pricingPercentageRule);
  const margin = readNumber(fields.margin, pricingPercentageRule);
  const minimum = readNumber(fields.minimum);
  if (electricity === undefined || labour === undefined || failure === undefined || margin === undefined || minimum === undefined) {
    return { values: null, error: submitted ? "Complete each pricing field with a valid number." : "" };
  }
  return { values: { electricity, labour, failure, margin, minimum }, error: "" };
}

export function wattsFromKilowatts(value: number): string {
  const parts = decimalParts(String(value));
  if (!parts) return "";
  const [whole, fraction = ""] = parts.coefficient.split(".");
  const digits = whole + fraction;
  const position = whole.length + parts.exponent + 3;
  // Keep the decimal conversion exact even at the edges of the numeric range.
  if (position > 12 || position < -6) return `${parts.coefficient}e${parts.exponent + 3}`;
  if (position <= 0) return `0.${"0".repeat(-position)}${digits}`;
  if (position >= digits.length) return digits.padEnd(position, "0").replace(/^0+(?=\d)/, "");
  return `${digits.slice(0, position)}.${digits.slice(position)}`.replace(/^0+(?=\d)/, "");
}

export const machineKey = /^[a-z][a-z0-9_]{0,47}$/;
export function validLabel(value: string) {
  return value.trim().length > 0 && Array.from(value).length <= 100 && !/[\x00-\x1f\x7f]/.test(value);
}

export function quotingAvailable(machine: Machine) {
  return machine.operational && machine.profile_ready && machine.quoting_enabled && Boolean(machine.machine_profile);
}

export function usableMachineOrder(order: string[], machines: Record<string, Machine>) {
  return [...new Set([...order.filter(id => Object.hasOwn(machines, id)), ...Object.keys(machines)])];
}

export function moveMachine(order: string[], id: string, direction: -1 | 1) {
  const from = order.indexOf(id);
  const to = from + direction;
  if (from < 0 || to < 0 || to >= order.length) return order;
  const reordered = [...order];
  [reordered[from], reordered[to]] = [reordered[to], reordered[from]];
  return reordered;
}

export function withMachine(
  configuration: Configuration, id: string, machine: Machine, costs: MachineCosts, order: string[], defaultMachine: string,
): Configuration {
  return {
    ...configuration,
    catalogue: {
      ...configuration.catalogue,
      machines: { ...configuration.catalogue.machines, [id]: machine },
      default_machine: defaultMachine,
    },
    pricing: { ...configuration.pricing, machines: { ...configuration.pricing.machines, [id]: costs } },
    machine_order: order.includes(id) ? order : [...order, id],
  };
}

export function withMaterial(
  configuration: Configuration, id: string, material: Material, cost: number, defaults?: { material: string; quality: string },
): Configuration {
  return {
    ...configuration,
    catalogue: {
      ...configuration.catalogue,
      materials: { ...configuration.catalogue.materials, [id]: material },
      default_material: defaults?.material ?? configuration.catalogue.default_material,
      default_quality: defaults?.quality ?? configuration.catalogue.default_quality,
    },
    pricing: {
      ...configuration.pricing,
      materials: {
        ...configuration.pricing.materials,
        [id]: { ...configuration.pricing.materials[id], cost_per_kg_eur: cost },
      },
    },
  };
}

export function machineIndicators(costs: Partial<MachineCosts>, rates: Pick<CommercialConfig, "energy" | "labour">) {
  const { purchase_cost_eur: purchase, residual_value_eur: residual, lifetime_hours: lifetime,
    maintenance_cost_per_hour_eur: maintenance, average_power_kw: power, setup_minutes: setup,
    postprocess_minutes_per_piece: postprocess } = costs;
  const depreciation = purchase === undefined || residual === undefined || !lifetime
    ? undefined : Math.max(purchase - residual, 0) / lifetime;
  const electricity = power === undefined ? undefined : power * rates.energy.electricity_cost_per_kwh_eur;
  const labour = rates.labour.cost_per_hour_eur;
  return {
    depreciation,
    maintenance,
    electricity,
    operating: depreciation === undefined || maintenance === undefined || electricity === undefined
      ? undefined : depreciation + maintenance + electricity,
    setup: setup === undefined ? undefined : setup / 60 * labour,
    postprocess: postprocess === undefined ? undefined : postprocess / 60 * labour,
  };
}
