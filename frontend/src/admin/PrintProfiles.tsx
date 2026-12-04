import { type ChangeEvent, type FormEvent, useEffect, useRef, useState } from "react";
import { configurationRequest as call } from "./configuration";
import type { SectionEditorProps } from "./ConfigurationSettings";
import { machineKey, quotingAvailable, validLabel } from "./configurationFields";
import {
  type Calibration, type Engine, type ProfileCategory, type ProfileInventory, type ProfilePreview,
  type ProfileUpload, type ProfileVersion, associateProfile, profileCategories, profileTargets,
} from "./profileConfiguration";
import { FormError, SettingsField } from "./SettingsFields";

const path = "/profiles";
const byteLimit = 256 * 1024;

function profileInventory(signal?: AbortSignal) {
  return call<ProfileInventory>(path, undefined, undefined, "GET", signal);
}

function bytes(value: number) {
  return value >= 1024 ? `${(value / 1024).toFixed(1)} KiB` : `${value} B`;
}

function engineName(engine: Engine) {
  return `${engine.name} ${engine.version} · ${engine.architecture}`;
}

function ProfileMetadata({ profile }: { profile: ProfilePreview }) {
  const { metadata } = profile;
  const details = [
    ["Source filename", profile.filename],
    ["Size", bytes(profile.size)],
    ["Structure", "Verified"],
    ["Printer dependency", metadata.inherits],
    ["Nozzle", metadata.nozzle_mm && `${metadata.nozzle_mm} mm`],
    ["Printable height", metadata.height_mm && `${metadata.height_mm} mm`],
    ["Printable area", metadata.printable_area?.join(" · ")],
    ["Material", metadata.material_id],
    ["Filament diameter", metadata.diameter_mm && `${metadata.diameter_mm} mm`],
    ["Filament density", metadata.density && `${metadata.density} g/cm³`],
    ["Layer height", metadata.layer_height_mm && `${metadata.layer_height_mm} mm`],
    ["Compatible printers", metadata.compatible_printers?.join(", ")],
  ];
  return <dl className="profile-facts">
    {details.filter(([, value]) => value).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    <div><dt>Source SHA-256</dt><dd><code>{profile.sha256}</code></dd></div>
  </dl>;
}

export default function PrintProfiles({ configuration, editable, onDirty, onSave, csrf, draftToken }: SectionEditorProps & {
  csrf: string;
  draftToken?: string;
}) {
  const [inventory, setInventory] = useState<ProfileInventory | null>(null);
  const [category, setCategory] = useState<ProfileCategory>("printers");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [upload, setUpload] = useState<ProfileUpload | null>(null);
  const [preview, setPreview] = useState<(ProfilePreview & { duplicate: boolean; engine: Engine }) | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState("");
  const [qualityId, setQualityId] = useState("");
  const [qualityLabel, setQualityLabel] = useState("");
  const [machine, setMachine] = useState("");
  const [material, setMaterial] = useState(configuration.catalogue.default_material);
  const [quality, setQuality] = useState(configuration.catalogue.default_quality);
  const [calibration, setCalibration] = useState<Calibration | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const associationDirty = Boolean(target);

  useEffect(() => onDirty(associationDirty), [associationDirty, onDirty]);
  useEffect(() => {
    const controller = new AbortController();
    profileInventory(controller.signal).then(result => {
      if (!controller.signal.aborted) setInventory(result);
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Profile inventory is unavailable.");
    });
    return () => controller.abort();
  }, []);

  async function action(operation: () => Promise<void>, success = "") {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await operation();
      setNotice(success);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The profile operation could not be completed.");
    } finally {
      setBusy(false);
    }
  }

  function allowChange() {
    if (associationDirty && !window.confirm("Discard the unsaved profile association?")) return false;
    setTarget("");
    setQualityId("");
    setQualityLabel("");
    return true;
  }

  function changeCategory(value: ProfileCategory) {
    if (!allowChange()) return;
    setCategory(value);
    setSelectedId("");
    setUpload(null);
    setPreview(null);
    if (fileInput.current) fileInput.current.value = "";
  }

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    setUpload(null);
    setPreview(null);
    if (!file) return;
    void action(async () => {
      if (file.size === 0 || file.size > byteLimit) throw new Error("Select a JSON file no larger than 256 KiB.");
      const data = new Uint8Array(await file.arrayBuffer());
      let raw = "";
      for (let position = 0; position < data.length; position += 8192) {
        raw += String.fromCharCode(...data.subarray(position, position + 8192));
      }
      setUpload({ category, filename: file.name, contents: btoa(raw) });
    });
  }

  function associate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !target || !editable || selected.retired) return;
    const creating = target === ":new";
    if (creating && (!machineKey.test(qualityId) || !validLabel(qualityLabel)
        || Object.hasOwn(configuration.catalogue.qualities, qualityId))) {
      setError("Enter a unique quality ID and a valid label.");
      return;
    }
    try {
      onSave(associateProfile(configuration, selected, creating ? qualityId : target, creating ? qualityLabel : undefined));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The profile association is invalid.");
    }
  }

  const catalogue = configuration.catalogue;
  const filtered = inventory?.versions.filter(version => version.category === category &&
    `${version.name} ${version.filename}`.toLowerCase().includes(search.trim().toLowerCase())) ?? [];
  const selected = inventory?.versions.find(version => version.id === selectedId);
  const group = selected ? inventory?.versions.filter(version => version.identity === selected.identity) ?? [] : [];
  const qualityOptions = catalogue.materials[material]?.qualities ?? [];

  return <div className="configuration-stack">
    <FormError message={error} />
    {notice && <p role="status">{notice}</p>}
    <section className="admin-card">
      <div className="settings-heading">
        <h2>Profile catalogue</h2>
        {inventory && <span className="admin-status">{engineName(inventory.engine)}</span>}
      </div>
      <div className="configuration-actions profile-category" role="group" aria-label="Profile category">
        {profileCategories.map(([id, label]) => <button key={id} type="button" aria-pressed={category === id}
          disabled={busy} onClick={() => changeCategory(id)}>{label}</button>)}
      </div>
      {inventory ? <>
        <div className="profile-search"><SettingsField label="Filter profiles">
          {props => <input {...props} type="search" value={search} onChange={event => setSearch(event.currentTarget.value)} />}
        </SettingsField></div>
        <div className="profile-versions">
          {filtered.length ? filtered.map(version => <button type="button" key={version.id}
            aria-pressed={selectedId === version.id} disabled={busy} onClick={() => {
              if (allowChange()) setSelectedId(version.id);
            }}>
            <strong>{version.name}</strong>
            <span>{version.filename} · {version.sha256.slice(0, 10)}</span>
            <small>{version.retired ? "Retired" : version.legacy ? "Original approved profile" : "Managed version"} · {version.test_count} test combinations</small>
          </button>) : <p>No profiles match this view.</p>}
        </div>
        <p>{inventory.storage.versions} / {inventory.storage.max_versions} versions · {bytes(inventory.storage.bytes)} / {bytes(inventory.storage.max_bytes)} · {inventory.storage.tests} recorded tests</p>
      </> : error ? <div className="configuration-actions"><button type="button" disabled={busy}
        onClick={() => void action(async () => setInventory(await profileInventory()))}>Retry inventory</button></div>
        : <p role="status">Loading profile inventory…</p>}
    </section>

    {selected && <section className="admin-card">
      <div className="settings-heading"><h2>{selected.name}</h2><span className="admin-status">{selected.retired ? "Retired" : "Immutable profile version"}</span></div>
      <ProfileMetadata profile={selected} />
      <h3>Version history</h3>
      <ul className="configuration-audit">{group.map(version => <li key={version.id}>
        <code>{version.sha256.slice(0, 12)}</code> · {new Date(version.created_at * 1000).toLocaleString()}
        {" · "}{version.actor} · {version.retired ? "Retired" : `${version.test_count} test combinations`}
      </li>)}</ul>
      <p>{selected.revisions.length ? `Referenced by ${selected.revisions.length} retained configuration revisions.`
        : "This content is unused by retained configuration revisions."}</p>
      {selected.revisions.length > 0 && <p className="profile-references">{selected.revisions.slice(0, 8).map(id => id.slice(0, 12)).join(" · ")}</p>}
      <div className="configuration-actions">
        <a href={`/api/admin/configuration${path}/${selected.id}/export`}>Export original JSON</a>
        <button type="button" disabled={busy || selected.retired || Boolean(selected.revisions.length)} onClick={() => {
          if (!window.confirm("Retire this version from new draft selections? Its original bytes will be retained.")) return;
          void action(async () => {
            await call(`${path}/${selected.id}/retire`, csrf, {});
            setInventory(await profileInventory());
          }, "Profile version retired.");
        }}>Retire version</button>
      </div>
      {!selected.retired && editable && <form className="profile-association" onSubmit={associate}>
        <h3>Associate with the shared draft</h3>
        <div className="settings-grid">
          <SettingsField label="Configuration target">{props => <select {...props} value={target} disabled={busy}
            onChange={event => setTarget(event.currentTarget.value)}>
            <option value="">Choose a target</option>
            {profileTargets(configuration, selected).map(([id, label]) => <option key={id} value={id}>{label} ({id})</option>)}
            {selected.category === "processes" && Object.keys(catalogue.qualities).length < 32 && <option value=":new">New printing quality</option>}
          </select>}</SettingsField>
          {target === ":new" && <>
            <SettingsField label="Quality ID">{props => <input {...props} maxLength={48} value={qualityId}
              onChange={event => setQualityId(event.currentTarget.value)} />}</SettingsField>
            <SettingsField label="Quality label">{props => <input {...props} maxLength={100} value={qualityLabel}
              onChange={event => setQualityLabel(event.currentTarget.value)} />}</SettingsField>
          </>}
        </div>
        <div className="configuration-actions"><button type="submit" disabled={!target || busy}>Save association to draft</button></div>
      </form>}
    </section>}

    <section className="admin-card">
      <h2>Import profile JSON</h2>
      <p>Use a supported single OrcaSlicer preset. The selected catalogue category determines the profile type.</p>
      <div className="configuration-actions profile-import-controls">
        <SettingsField label="Preset file">{props => <input {...props} ref={fileInput} type="file" accept=".json,application/json"
          disabled={busy} onChange={chooseFile} />}</SettingsField>
        {upload && <button type="button" disabled={busy} onClick={() => void action(async () => {
          setPreview(await call(`${path}/preview`, csrf, upload));
        })}>Preview profile</button>}
      </div>
      {preview && <section className="profile-association" aria-label="Import validation">
        <h3>{preview.name}</h3>
        <p>{engineName(preview.engine)} · {preview.duplicate ? "Identical content already stored" : "Ready to install as a new version"}</p>
        <ProfileMetadata profile={preview} />
        <p>Structure verified. Associate the version and run a test slice to qualify a combination.</p>
        <div className="configuration-actions">
          <button type="button" disabled={busy || !upload} onClick={() => {
            if (!upload || !allowChange()) return;
            void action(async () => {
              const installed = await call<{ version: ProfileVersion; duplicate: boolean }>(path, csrf, upload);
              setInventory(await profileInventory());
              setSelectedId(installed.version.id);
              setPreview(null);
              setUpload(null);
              if (fileInput.current) fileInput.current.value = "";
            }, "Profile version available in the private catalogue.");
          }}>Install profile version</button>
        </div>
      </section>}
    </section>

    <section className="admin-card">
      <h2>Controlled test slice</h2>
      <p>Test an eligible combination from the saved draft with the built-in calibration model. Successful slicing is only technical evidence.</p>
      <div className="settings-grid">
        <SettingsField label="Test machine">{props => <select {...props} disabled={!editable || busy || associationDirty}
          value={machine} onChange={event => { setMachine(event.currentTarget.value); setCalibration(null); }}>
          <option value="">Choose a machine</option>
          {Object.entries(catalogue.machines).filter(([, value]) => quotingAvailable(value))
            .map(([id, value]) => <option key={id} value={id}>{value.label}</option>)}
        </select>}</SettingsField>
        <SettingsField label="Test material">{props => <select {...props} disabled={!editable || busy || associationDirty}
          value={material} onChange={event => {
            const id = event.currentTarget.value;
            setMaterial(id);
            if (!catalogue.materials[id].qualities.includes(quality)) setQuality(catalogue.materials[id].qualities[0]);
            setCalibration(null);
          }}>
          {Object.entries(catalogue.materials).map(([id, value]) => <option key={id} value={id}>{value.label}</option>)}
        </select>}</SettingsField>
        <SettingsField label="Test quality">{props => <select {...props} disabled={!editable || busy || associationDirty}
          value={quality} onChange={event => { setQuality(event.currentTarget.value); setCalibration(null); }}>
          {qualityOptions.map(id => <option key={id} value={id}>{catalogue.qualities[id]?.label ?? id}</option>)}
        </select>}</SettingsField>
      </div>
      <div className="configuration-actions"><button type="button"
        disabled={!editable || busy || !draftToken || !machine || !qualityOptions.includes(quality) || associationDirty}
        onClick={() => void action(async () => {
          setCalibration(null);
          setCalibration(await call<Calibration>(`${path}/test`, csrf, { token: draftToken, machine, material, quality }));
        })}>{busy ? "Working…" : "Run test slice"}</button></div>
      {calibration && <section className="settings-indicators" aria-label="Test slice result">
        <h3>Calibration passed</h3><p>{engineName(calibration.engine)} · {calibration.cached ? "Recorded result" : "New result"}</p>
        <dl><div><dt>Printing time</dt><dd>{calibration.print_time_seconds} s</dd></div>
          <div><dt>Filament</dt><dd>{calibration.filament_g} g</dd></div>
          <div><dt>Layers</dt><dd>{calibration.layers}</dd></div></dl>
        <p>Profile fingerprints · {Object.values(calibration.profiles).map(hash => hash.slice(0, 12)).join(" · ")}</p>
      </section>}
    </section>
  </div>;
}
