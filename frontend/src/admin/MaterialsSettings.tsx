import { type FormEvent, useEffect, useRef, useState } from "react";
import type { FilamentProfile, Material } from "./configuration";
import type { SectionEditorProps } from "./ConfigurationSettings";
import { readNumber, validLabel, withMaterial } from "./configurationFields";
import { euros, FormError, NumberField, SettingsField } from "./SettingsFields";

type Editor = { existingId: string | null; material: Material; cost: string };

export default function MaterialsSettings({ configuration, editable, onDirty, onSave, profiles }: SectionEditorProps & {
  profiles: FilamentProfile[];
}) {
  const { catalogue, pricing } = configuration;
  const [editor, setEditor] = useState<Editor | null>(null);
  const [defaultMaterial, setDefaultMaterial] = useState(catalogue.default_material);
  const [defaultQuality, setDefaultQuality] = useState(catalogue.default_quality);
  const [modified, setModified] = useState(false);
  const [error, setError] = useState("");
  const detail = useRef<HTMLHeadingElement>(null);
  const dirty = modified || defaultMaterial !== catalogue.default_material || defaultQuality !== catalogue.default_quality;

  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  const editing = editor !== null;
  const editorKey = editor?.existingId;
  useEffect(() => {
    if (editing) detail.current?.focus();
  }, [editing, editorKey]);

  const newProfiles = profiles.filter(profile => !Object.hasOwn(catalogue.materials, profile.material_id));
  const canAdd = editable && newProfiles.length > 0 && Object.keys(catalogue.materials).length < 32;
  const profileChoices: FilamentProfile[] = editor?.existingId
    ? [...new Map([{ name: catalogue.materials[editor.existingId].filament_profile, material_id: editor.existingId },
      ...profiles.filter(profile => profile.material_id === editor.existingId)].map(profile => [profile.name, profile])).values()]
    : newProfiles;
  const availableQualities = (ids: string[]) => [...new Set(ids.filter(id => Object.hasOwn(catalogue.qualities, id)))];
  const selectionQualities = (id: string) => availableQualities(
    id === editor?.existingId ? editor.material.qualities : catalogue.materials[id]?.qualities ?? [],
  );
  const validDefault = Object.hasOwn(catalogue.materials, defaultMaterial);
  const defaultChoices = selectionQualities(defaultMaterial);
  const selectableQualities = availableQualities(editor?.material.qualities ?? []);

  function select(kind: "edit" | "add" | "duplicate" | "close", id?: string) {
    if (modified && !window.confirm("Discard the unsaved changes in this material editor?")) return;
    if (kind === "close") setEditor(null);
    else if (id) {
      const current = catalogue.materials[id];
      setEditor({
        existingId: kind === "edit" ? id : null,
        material: kind === "edit" ? current : { ...current, label: "", filament_profile: "" },
        cost: String(pricing.materials[id]?.cost_per_kg_eur ?? ""),
      });
    } else {
      setEditor({ existingId: null, material: { label: "", filament_profile: "", qualities: [] }, cost: "" });
    }
    setModified(false);
    setError("");
  }

  function edit(changes: Partial<Editor>) {
    setEditor(current => current && { ...current, ...changes });
    setModified(true);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editable || !dirty) return;
    if (!validDefault || !defaultChoices.includes(defaultQuality)) {
      setError("Choose a default material and one of its supported qualities.");
      return;
    }
    if (!editor || (!modified && editor.existingId)) {
      onSave({ ...configuration, catalogue: { ...catalogue, default_material: defaultMaterial, default_quality: defaultQuality } });
      return;
    }
    const { material } = editor;
    const id = editor.existingId ?? newProfiles.find(profile => profile.name === material.filament_profile)?.material_id;
    if (!id || !material.filament_profile) {
      setError("Select an installed filament profile for the material.");
      return;
    }
    const cost = readNumber(editor.cost);
    if (selectableQualities.length !== material.qualities.length) {
      setError("Remove unknown or duplicate printing qualities before saving.");
      return;
    }
    if (!validLabel(material.label) || cost === undefined || !material.qualities.length) {
      setError("Enter a label and valid purchase cost, and select at least one supported quality.");
      return;
    }
    setError("");
    onSave(withMaterial(configuration, id, material, cost, { material: defaultMaterial, quality: defaultQuality }));
  }

  return <form className="configuration-stack" onSubmit={submit} noValidate autoComplete="off">
    <section className="admin-card">
      <div className="settings-heading">
        <h2>Material catalogue</h2>
        <div className="configuration-actions">
          <button type="button" disabled={!canAdd} onClick={() => select("add")}>Add material</button>
        </div>
      </div>
      {editable && !newProfiles.length && <p>Every installed filament profile matches an existing material. A new material needs a profile for its own ID.</p>}
      <div className="settings-records configuration-table">
        <table aria-label="Configured materials">
          <thead><tr><th scope="col">Material</th><th scope="col">Purchase cost (EUR/kg)</th><th scope="col">Filament profile</th>
            <th scope="col">Printing qualities</th><th scope="col">Actions</th></tr></thead>
          <tbody>{Object.entries(catalogue.materials).map(([id, material]) => (
            <tr key={id} className={editor?.existingId === id ? "settings-selected" : undefined}>
              <th scope="row"><strong>{material.label}</strong><code>{id}</code>
                {id === defaultMaterial && <span className="admin-status">Default</span>}</th>
              <td data-label="Purchase cost">{euros(pricing.materials[id]?.cost_per_kg_eur)}/kg</td>
              <td data-label="Filament profile"><code>{material.filament_profile}</code></td>
              <td data-label="Qualities">{material.qualities.map(key => catalogue.qualities[key]?.label ?? key).join(", ")}</td>
              <td data-label="Actions"><div className="configuration-actions">
                <button type="button" aria-label={`${editable ? "Edit" : "View"} ${id}`}
                  onClick={() => select("edit", id)}>{editable ? "Edit" : "View"}</button>
                {editable && <button type="button" aria-label={`Duplicate ${id}`} disabled={!canAdd}
                  onClick={() => select("duplicate", id)}>Duplicate</button>}
              </div></td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <div className="settings-defaults settings-grid">
        <SettingsField label="Default material" invalid={!validDefault}>
          {props => <select {...props} disabled={!editable} value={validDefault ? defaultMaterial : ""} onChange={event => {
            const id = event.currentTarget.value;
            setDefaultMaterial(id);
            if (!selectionQualities(id).includes(defaultQuality)) setDefaultQuality("");
          }}>
            <option value="" disabled>Choose a material</option>
            {Object.entries(catalogue.materials).map(([id, material]) => <option key={id} value={id}>{material.label} ({id})</option>)}
          </select>}
        </SettingsField>
        <SettingsField label="Default quality" invalid={!defaultChoices.includes(defaultQuality)}
          hint={!defaultChoices.includes(defaultQuality) ? "Select a quality supported by the default material." : undefined}>
          {props => <select {...props} disabled={!editable} value={defaultChoices.includes(defaultQuality) ? defaultQuality : ""}
            onChange={event => setDefaultQuality(event.currentTarget.value)}>
            <option value="" disabled>Choose a quality</option>
            {defaultChoices.map(id => <option key={id} value={id}>{catalogue.qualities[id]?.label ?? id}</option>)}
          </select>}
        </SettingsField>
      </div>
    </section>

    {editor && <section className="admin-card" aria-labelledby="material-editor-heading">
      <div className="settings-heading">
        <h2 id="material-editor-heading" tabIndex={-1} ref={detail}>
          {editor.existingId ? `${editable ? "Edit" : "Material details ·"} ${editor.existingId}` : "New material"}
        </h2>
        <div className="configuration-actions"><button type="button" onClick={() => select("close")}>Close details</button></div>
      </div>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Material definition</legend>
        <div className="settings-grid">
          <SettingsField label="Material ID" hint="The ID comes from the approved filament profile.">
            {props => <input {...props} readOnly
              value={editor.existingId ?? newProfiles.find(profile => profile.name === editor.material.filament_profile)?.material_id ?? ""} />}
          </SettingsField>
          <SettingsField label="Customer-facing label">
            {props => <input {...props} value={editor.material.label} maxLength={100}
              onChange={event => edit({ material: { ...editor.material, label: event.currentTarget.value } })} />}
          </SettingsField>
          <NumberField label="Purchase cost" unit="EUR/kg" value={editor.cost} onChange={cost => edit({ cost })}
            showErrors={Boolean(error)} />
          <SettingsField label="Filament profile" hint="Installed profiles must match the material ID and be compatible with ready machines.">
            {props => <select {...props} value={editor.material.filament_profile}
              onChange={event => edit({ material: { ...editor.material, filament_profile: event.currentTarget.value } })}>
              <option value="" disabled>Choose a profile</option>
              {profileChoices.map(profile => <option key={profile.name} value={profile.name}>
                {editor.existingId ? "" : `${profile.material_id} · `}
                {profile.label ? `${profile.label} · ${profile.name.slice(8, 16)}` : profile.name}
              </option>)}
            </select>}
          </SettingsField>
        </div>
      </fieldset>
      <fieldset className="settings-fields" disabled={!editable}>
        <legend>Supported printing qualities</legend>
        {selectableQualities.length !== editor.material.qualities.length &&
          <div className="configuration-actions">
            <button type="button" onClick={() => edit({ material: { ...editor.material, qualities: selectableQualities } })}>
              Remove unknown or duplicate qualities
            </button>
          </div>}
        <div className="settings-toggles">
          {Object.entries(catalogue.qualities).map(([id, quality]) => <label key={id}>
            <input type="checkbox" checked={editor.material.qualities.includes(id)} onChange={event => edit({
              material: {
                ...editor.material,
                qualities: event.currentTarget.checked ? [...editor.material.qualities, id] : editor.material.qualities.filter(key => key !== id),
              },
            })} /> {quality.label} ({quality.layer_height_mm} mm)
          </label>)}
        </div>
      </fieldset>
    </section>}
    <FormError message={error} />
    {editable && <div className="settings-save"><button className="admin-primary" type="submit" disabled={!dirty}>Save to draft</button></div>}
  </form>;
}
