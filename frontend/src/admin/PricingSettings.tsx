import { type FormEvent, useEffect, useState } from "react";
import type { SectionEditorProps } from "./ConfigurationSettings";
import { pricingFieldValidation, pricingPercentageRule } from "./configurationFields";
import { FormError, NumberField } from "./SettingsFields";

export default function PricingSettings({ configuration, editable, onDirty, onSave }: SectionEditorProps) {
  const { pricing } = configuration;
  const original = {
    electricity: String(pricing.energy.electricity_cost_per_kwh_eur),
    labour: String(pricing.labour.cost_per_hour_eur),
    failure: String(pricing.risk.failure_rate_percent),
    margin: String(pricing.commercial.target_margin_percent),
    minimum: String(pricing.commercial.minimum_order_eur),
  };
  const [fields, setFields] = useState(original);
  const [submitted, setSubmitted] = useState(false);
  const { values, error } = pricingFieldValidation(fields, submitted);
  const dirty = (Object.keys(original) as (keyof typeof original)[]).some(key => fields[key] !== original[key]);

  useEffect(() => onDirty(dirty), [dirty, onDirty]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editable || !dirty) return;
    if (!values) {
      setSubmitted(true);
      return;
    }
    const { electricity, labour, failure, margin, minimum } = values;
    onSave({
      ...configuration,
      pricing: {
        ...pricing,
        energy: { ...pricing.energy, electricity_cost_per_kwh_eur: electricity },
        labour: { ...pricing.labour, cost_per_hour_eur: labour },
        risk: { ...pricing.risk, failure_rate_percent: failure },
        commercial: { ...pricing.commercial, target_margin_percent: margin, minimum_order_eur: minimum },
      },
    });
  }

  return <form className="configuration-stack" onSubmit={submit} noValidate autoComplete="off">
    <section className="admin-card">
      <div className="settings-heading"><h2>Global commercial settings</h2><span className="admin-status">EUR only</span></div>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Shared operating rates</legend>
        <div className="settings-grid">
          <NumberField label="Electricity cost" unit="EUR/kWh" hint="Used with each machine’s average operating power."
            value={fields.electricity} showErrors={submitted} onChange={electricity => setFields({ ...fields, electricity })} />
          <NumberField label="Labour cost" unit="EUR/h" hint="Used for setup and post-processing."
            value={fields.labour} showErrors={submitted} onChange={labour => setFields({ ...fields, labour })} />
        </div>
      </fieldset>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Failure, margin and minimum order</legend>
        <div className="settings-grid settings-pricing">
          <NumberField label="Failure rate" unit="%" rule={pricingPercentageRule}
            hint="Materials and machine operating costs are divided by the expected success rate. At 10% failure they are divided by 0.90. Setup and post-processing labour are added once."
            value={fields.failure} showErrors={submitted} onChange={failure => setFields({ ...fields, failure })} />
          <NumberField label="Target margin" unit="%" rule={pricingPercentageRule}
            hint="Margin is the share of the selling price left after expected costs. A 20% margin divides expected cost by 0.80. A 20% markup would multiply cost by 1.20."
            value={fields.margin} showErrors={submitted} onChange={margin => setFields({ ...fields, margin })} />
          <NumberField label="Minimum order value" unit="EUR" hint="The order total is raised to this amount if pricing with margin comes out lower."
            value={fields.minimum} showErrors={submitted} onChange={minimum => setFields({ ...fields, minimum })} />
        </div>
      </fieldset>
    </section>
    <FormError message={error} />
    {editable && <div className="settings-save"><button className="admin-primary" type="submit" disabled={!dirty}>Save to draft</button></div>}
  </form>;
}
