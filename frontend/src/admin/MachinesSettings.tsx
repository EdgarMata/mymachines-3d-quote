import { type FormEvent, useEffect, useRef, useState } from "react";
import type { Machine, MachineCosts } from "./configuration";
import { type SectionEditorProps } from "./ConfigurationSettings";
import { machineIndicators, machineKey, moveMachine, quotingAvailable, readNumber, validLabel,
  usableMachineOrder, wattsFromKilowatts, withMachine } from "./configurationFields";
import { euros, FormError, NumberField, SettingsField } from "./SettingsFields";

const dimensions = [["x", "Width (X)"], ["y", "Depth (Y)"], ["z", "Height (Z)"]] as const;
const economicFields = [
  ["purchase_cost_eur", "Purchase cost", "EUR"],
  ["residual_value_eur", "Residual value", "EUR"],
  ["lifetime_hours", "Expected lifetime", "h"],
  ["maintenance_cost_per_hour_eur", "Maintenance cost", "EUR/h"],
  ["average_power_kw", "Average operating power", "W"],
  ["setup_minutes", "Setup time per job", "min"],
  ["postprocess_minutes_per_piece", "Post-processing time per piece", "min"],
] as const satisfies readonly [keyof MachineCosts, string, string][];
const blankMachine: Machine = {
  label: "", pricing_name: "", build_volume_mm: { x: 0, y: 0, z: 0 }, nozzle_diameter_mm: 0,
  operational: false, profile_ready: false, quoting_enabled: false,
};
type Editor = {
  existingId: string | null;
  id: string;
  machine: Machine;
  axes: Record<"x" | "y" | "z", string>;
  nozzle: string;
  costs: Record<keyof MachineCosts, string>;
};

function openMachine(id: string | null, machine: Machine, costs?: MachineCosts): Editor {
  const values = Object.fromEntries(economicFields.map(([field]) => [
    field, costs ? field === "average_power_kw" ? wattsFromKilowatts(costs[field]) : String(costs[field]) : "",
  ])) as Editor["costs"];
  const { x, y, z } = machine.build_volume_mm;
  return {
    existingId: id, id: id ?? "", machine, costs: values,
    axes: { x: x ? String(x) : "", y: y ? String(y) : "", z: z ? String(z) : "" },
    nozzle: machine.nozzle_diameter_mm ? String(machine.nozzle_diameter_mm) : "",
  };
}

export default function MachinesSettings({ configuration, editable, onDirty, onSave, activeMachines, profileLabels, verified }: SectionEditorProps & {
  activeMachines: Record<string, Machine>;
  profileLabels: Record<string, string>;
  verified: boolean;
}) {
  const { catalogue, pricing } = configuration;
  const [order, setOrder] = useState(() => usableMachineOrder(configuration.machine_order, catalogue.machines));
  const [defaultMachine, setDefaultMachine] = useState(catalogue.default_machine);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [modified, setModified] = useState(false);
  const [error, setError] = useState("");
  const detail = useRef<HTMLHeadingElement>(null);
  const orderChanged = order.length !== configuration.machine_order.length
    || order.some((id, index) => id !== configuration.machine_order[index]);
  const invalidOrder = configuration.machine_order.length !== Object.keys(catalogue.machines).length
    || new Set(configuration.machine_order).size !== configuration.machine_order.length
    || configuration.machine_order.some(id => !Object.hasOwn(catalogue.machines, id));
  const validDefault = Object.hasOwn(catalogue.machines, defaultMachine);
  const dirty = modified || orderChanged || defaultMachine !== catalogue.default_machine;

  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  const editing = editor !== null;
  const editorKey = editor?.existingId;
  useEffect(() => {
    if (editing) detail.current?.focus();
  }, [editing, editorKey]);

  function select(kind: "edit" | "add" | "duplicate" | "close", id?: string) {
    if (modified && !window.confirm("Discard the unsaved changes in this machine editor?")) return;
    if (kind === "close") setEditor(null);
    else if (!id) setEditor(openMachine(null, blankMachine));
    else {
      const machine = catalogue.machines[id];
      const costs = Object.hasOwn(pricing.machines, id) ? pricing.machines[id] : undefined;
      setEditor(kind === "edit" ? openMachine(id, machine, costs) : openMachine(null, {
        ...machine, label: "", operational: false, profile_ready: false, quoting_enabled: false,
      }, costs));
    }
    setModified(false);
    setError("");
  }

  function edit(changes: Partial<Editor>) {
    setEditor(current => current && { ...current, ...changes });
    setModified(true);
  }

  const profileNames = [...new Set(
    [...Object.values(activeMachines), ...Object.values(catalogue.machines)]
      .flatMap(machine => machine.machine_profile ? [machine.machine_profile] : []).concat(Object.keys(profileLabels)),
  )].sort();
  const costs = editor && Object.fromEntries(economicFields.map(([key]) => [
    key, readNumber(editor.costs[key], { positive: key === "lifetime_hours" }, key === "average_power_kw" ? -3 : 0),
  ])) as { [Key in keyof MachineCosts]: number | undefined } | null;
  const indicators = costs ? machineIndicators(costs, pricing) : null;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editable || !dirty) return;
    if (!validDefault) {
      setError("Choose a default machine from the catalogue.");
      return;
    }
    if (!editor || (!modified && editor.existingId)) {
      onSave({ ...configuration, catalogue: { ...catalogue, default_machine: defaultMachine }, machine_order: order });
      return;
    }
    if (!machineKey.test(editor.id) || (!editor.existingId && Object.hasOwn(catalogue.machines, editor.id))) {
      setError("Enter a unique machine ID of up to 48 lowercase letters, digits or underscores, starting with a letter.");
      return;
    }
    const { machine, axes } = editor;
    if (!validLabel(machine.label) || !validLabel(machine.pricing_name)) {
      setError("Enter both the machine label and public pricing name.");
      return;
    }
    const x = readNumber(axes.x, { positive: true, maximum: 10000 });
    const y = readNumber(axes.y, { positive: true, maximum: 10000 });
    const z = readNumber(axes.z, { positive: true, maximum: 10000 });
    const nozzle = readNumber(editor.nozzle, { positive: true, maximum: 10 });
    if (x === undefined || y === undefined || z === undefined || nozzle === undefined
        || !costs || Object.values(costs).some(value => value === undefined)) {
      setError("Complete the technical and cost fields with valid numbers.");
      return;
    }
    const updated = { ...machine, nozzle_diameter_mm: nozzle, build_volume_mm: { ...machine.build_volume_mm, x, y, z } };
    setError("");
    onSave(withMachine(configuration, editor.id, updated, costs as MachineCosts, order, defaultMachine));
  }

  return <form className="configuration-stack" onSubmit={submit} noValidate autoComplete="off">
    <section className="admin-card">
      <div className="settings-heading">
        <h2>Machine catalogue</h2>
        <div className="configuration-actions">
          <button type="button" disabled={!editable || order.length >= 32} onClick={() => select("add")}>Add machine</button>
        </div>
      </div>
      <p>The default is tried first when eligible. Priority sets the fallback order.</p>
      {invalidOrder && <p>The saved priority is invalid. Review the proposed order before saving.</p>}
      <div className="settings-records configuration-table">
        <table aria-label="Configured machines">
          <thead><tr><th scope="col">Machine</th><th scope="col">Build volume</th><th scope="col">Nozzle</th>
            <th scope="col">Operation</th><th scope="col">Automatic quotes</th><th scope="col">Profile readiness</th>
            <th scope="col">Priority</th><th scope="col">Actions</th></tr></thead>
          <tbody>{order.map((id, index) => {
            const machine = catalogue.machines[id];
            const volume = machine.build_volume_mm;
            const canQuote = quotingAvailable(machine);
            return <tr key={id} className={editor?.existingId === id ? "settings-selected" : undefined}>
              <th scope="row"><strong>{machine.label}</strong><code>{id}</code>
                {id === defaultMachine && <span className="admin-status">Default</span>}</th>
              <td data-label="Build volume">{volume.x} × {volume.y} × {volume.z} mm</td>
              <td data-label="Nozzle">{machine.nozzle_diameter_mm} mm</td>
              <td data-label="Operation">{machine.operational ? "Operational" : "Offline"}</td>
              <td data-label="Automatic quotes"><span className={canQuote && verified ? "admin-status online" : "admin-status"}>
                {canQuote ? verified ? "Eligible" : "Configured" : "Unavailable"}</span></td>
              <td data-label="Profile readiness">{machine.profile_ready ? verified ? "Verified" : "Awaiting validation"
                : machine.machine_profile ? "Not ready" : "No profile"}</td>
              <td data-label="Priority">
                <div className="settings-order">
                  <span>{index + 1}</span>
                  <button type="button" aria-label={`Move ${id} up`} disabled={!editable || index === 0}
                    onClick={() => setOrder(moveMachine(order, id, -1))}>↑</button>
                  <button type="button" aria-label={`Move ${id} down`} disabled={!editable || index === order.length - 1}
                    onClick={() => setOrder(moveMachine(order, id, 1))}>↓</button>
                </div>
              </td>
              <td data-label="Actions"><div className="configuration-actions">
                <button type="button" aria-label={`${editable ? "Edit" : "View"} ${id}`}
                  onClick={() => select("edit", id)}>{editable ? "Edit" : "View"}</button>
                {editable && <button type="button" aria-label={`Duplicate ${id}`} disabled={order.length >= 32}
                  onClick={() => select("duplicate", id)}>Duplicate</button>}
              </div></td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      <div className="settings-defaults">
        <SettingsField label="Default machine" invalid={!validDefault}
          hint={!validDefault ? "Choose a machine from the catalogue." : undefined}>
          {props => <select {...props} disabled={!editable} value={validDefault ? defaultMachine : ""}
            onChange={event => setDefaultMachine(event.currentTarget.value)}>
            <option value="" disabled>Choose a machine</option>
            {order.map(id => <option key={id} value={id}>{catalogue.machines[id].label} ({id})</option>)}
          </select>}
        </SettingsField>
      </div>
    </section>

    {editor && <section className="admin-card" aria-labelledby="machine-editor-heading">
      <div className="settings-heading">
        <h2 id="machine-editor-heading" tabIndex={-1} ref={detail}>
          {editor.existingId ? `${editable ? "Edit" : "Machine details ·"} ${catalogue.machines[editor.existingId].label}` : "New machine"}
        </h2>
        <div className="configuration-actions"><button type="button" onClick={() => select("close")}>Close details</button></div>
      </div>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Machine definition</legend>
        <div className="settings-grid">
          <SettingsField label="Machine ID" hint={editor.existingId ? "Stable catalogue identifier." : "Lowercase letters, digits and underscores."}>
            {props => <input {...props} value={editor.id} readOnly={Boolean(editor.existingId)} maxLength={48}
              onChange={event => edit({ id: event.currentTarget.value })} />}
          </SettingsField>
          <SettingsField label="Machine label">
            {props => <input {...props} value={editor.machine.label} maxLength={100}
              onChange={event => edit({ machine: { ...editor.machine, label: event.currentTarget.value } })} />}
          </SettingsField>
          <SettingsField label="Public pricing name">
            {props => <input {...props} value={editor.machine.pricing_name} maxLength={100}
              onChange={event => edit({ machine: { ...editor.machine, pricing_name: event.currentTarget.value } })} />}
          </SettingsField>
          <NumberField label="Nozzle diameter" unit="mm" value={editor.nozzle} rule={{ positive: true, maximum: 10 }}
            showErrors={Boolean(error)} onChange={nozzle => edit({ nozzle })} />
          {dimensions.map(([axis, label]) => <NumberField key={axis} label={label} unit="mm" value={editor.axes[axis]}
            rule={{ positive: true, maximum: 10000 }} showErrors={Boolean(error)}
            onChange={value => edit({ axes: { ...editor.axes, [axis]: value } })} />)}
          <SettingsField label="Printer profile" hint="Use an existing configuration reference or an installed managed version.">
            {props => <select {...props} value={editor.machine.machine_profile ?? ""} onChange={event => edit({
              machine: { ...editor.machine, machine_profile: event.currentTarget.value || null, profile_ready: false, quoting_enabled: false },
            })}>
              <option value="">No profile</option>
              {profileNames.map(name => <option key={name} value={name}>{profileLabels[name] ? `${profileLabels[name]} · ${name.slice(8, 16)}` : name}</option>)}
            </select>}
          </SettingsField>
        </div>
        <div className="settings-toggles">
          <label><input type="checkbox" checked={editor.machine.operational}
            onChange={event => edit({ machine: { ...editor.machine, operational: event.currentTarget.checked } })} /> Operational</label>
          <label><input type="checkbox" checked={editor.machine.profile_ready} disabled={!editor.machine.machine_profile}
            onChange={event => edit({ machine: {
              ...editor.machine, profile_ready: event.currentTarget.checked,
              quoting_enabled: event.currentTarget.checked && editor.machine.quoting_enabled,
            } })} /> Request profile readiness</label>
          <label><input type="checkbox" checked={editor.machine.quoting_enabled}
            disabled={!editor.machine.profile_ready || !editor.machine.machine_profile}
            onChange={event => edit({ machine: { ...editor.machine, quoting_enabled: event.currentTarget.checked } })} /> Allow automatic quotes</label>
        </div>
        <p>Automatic quoting requires an operational machine, approved compatible profiles and permission to quote.</p>
      </fieldset>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Machine costs</legend>
        <div className="settings-grid">
          {economicFields.map(([key, label, unit]) => <NumberField key={key} label={label} unit={unit} value={editor.costs[key]}
            rule={{ positive: key === "lifetime_hours" }} exponentShift={key === "average_power_kw" ? -3 : 0}
            showErrors={Boolean(error)} onChange={value => edit({ costs: { ...editor.costs, [key]: value } })} />)}
        </div>
      </fieldset>
      {indicators && <section className="settings-indicators" aria-label="Calculated costs">
        <h3>Calculated costs</h3>
        <p>Shared rates · Electricity {euros(pricing.energy.electricity_cost_per_kwh_eur)}/kWh · Labour {euros(pricing.labour.cost_per_hour_eur)}/h</p>
        <dl>{([
          ["Depreciation / machine hour", indicators.depreciation],
          ["Maintenance / machine hour", indicators.maintenance],
          ["Electricity / machine hour", indicators.electricity],
          ["Machine operating cost / hour", indicators.operating],
          ["Setup labour / job", indicators.setup],
          ["Post-processing labour / piece", indicators.postprocess],
        ] as const).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{euros(value)}</dd></div>)}</dl>
        <p>Machine operating cost covers depreciation, maintenance and electricity. Materials, labour, failure allowance, margin and minimum order are excluded.</p>
      </section>}
    </section>}
    <FormError message={error} />
    {editable && <div className="settings-save"><button className="admin-primary" type="submit" disabled={!dirty}>Save to draft</button></div>}
  </form>;
}
