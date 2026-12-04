"""Profile installation, migration and exact calibration using the revision store."""

import json
from pathlib import Path
import tempfile
from threading import BoundedSemaphore

import trimesh

from app.services.configuration_models import (
    Configuration, ConfigurationInvalid, profile_bytes, profile_references, strict_json, validate_configuration,
)
from app.services.configuration_store import ConfigurationConflict, PROFILE_SCHEMA_VERSION, export_digest
from app.services.estimate_inputs import EstimateInputs, canonical_json, current_inputs, digest
from app.services.printing_config import PROJECT_ROOT
from app.services.profile_policy import inspect_profile, pinned_engine
from app.services import profile_repository as repository
from app.services.slicer import ORCA_COMMAND, slice_stl
from app.services.slicer_process import SlicerTimeoutError
from app.services.temp_storage import workspace

CALIBRATION_RETRY_SECONDS = 10
calibration_slot = BoundedSemaphore(1)


def initialize_profiles(store):
    """Atomically retain exact available v1 files without editing revision rows."""
    if ORCA_COMMAND != ["/opt/orca/AppRun"]:
        raise ConfigurationInvalid("Profile initialization requires the pinned OrcaSlicer executable.")
    engine = pinned_engine()
    root = store.profiles if store.profiles is not None else PROJECT_ROOT / "profiles"
    with store.connect(write=True, migration=True) as db:
        active = store._active(db)
        current = Configuration.model_validate_json(active[8])
        expected = strict_json(active[9])
        if export_digest(current, expected) != active[1]:
            raise ConfigurationInvalid("Active configuration integrity check failed.")
        active_hashes, bundle = validate_configuration(current, production=store.production, expected=expected, root=root)
        for statement in repository.SCHEMA:
            db.execute(statement)
        db.execute("INSERT INTO profile_engine VALUES (1,?)", (canonical_json(engine),))
        db.execute("INSERT INTO profile_test_window VALUES (1,0)")
        db.execute("INSERT INTO legacy_profile_revision SELECT id FROM revision")
        for key, raw in bundle.items():
            category, name = key.split("/")
            repository.install_profile(db, category, name, raw, int(store.clock()), "operator", legacy=True)
        previous = {key: {fingerprint} for key, fingerprint in active_hashes.items()}
        for (serialized,) in db.execute("SELECT hashes FROM revision WHERE id<>?", (active[0],)):
            for key, fingerprint in strict_json(serialized).items():
                previous.setdefault(key, set()).add(fingerprint)
        draft = store._draft(db)
        if draft:
            for serialized in (draft[6], draft[7]):
                if serialized:
                    for key, fingerprint in strict_json(serialized).items():
                        previous.setdefault(key, set()).add(fingerprint)
        bindings = ((*key.split("/"), fingerprint) for key, hashes in previous.items() for fingerprint in hashes)
        db.executemany("INSERT INTO legacy_profile_reference VALUES (?,?,?)", bindings)
        # Inspect each historical filename once, never substitute newer bytes.
        for key, fingerprints in sorted(previous.items()):
            if key in active_hashes:
                continue
            category, name = key.split("/")
            try:
                raw = profile_bytes(category, name, root)
                if digest(raw) not in fingerprints:
                    continue
                inspect_profile(category, name, raw)
            except (OSError, ConfigurationInvalid):
                continue
            repository.install_profile(db, category, name, raw, int(store.clock()), "operator", legacy=True)
        db.execute(f"PRAGMA user_version={PROFILE_SCHEMA_VERSION}")
        retained = {row[0] for row in db.execute("SELECT digest FROM profile_blob")}
        unavailable = sum(not set(strict_json(row[0]).values()) <= retained for row in db.execute("SELECT hashes FROM revision"))
    return {"revisions_unavailable": unavailable, "active_revision": active[0]}


class ProfileManagement:
    def __init__(self, store):
        self.store = store

    def inventory(self):
        with self.store.connect() as db:
            engine = repository.verify_engine(db)
            active = self.store._active(db)
            draft = self.store._draft(db)
            revisions = repository.references_by_digest(db.execute("SELECT id,hashes FROM revision"))
            versions = []
            passed = {}
            for (provenance,) in db.execute("SELECT provenance FROM profile_test"):
                proof = strict_json(provenance)
                for fingerprint in proof["profiles"].values():
                    passed[fingerprint] = passed.get(fingerprint, 0) + 1
            for row in db.execute(f"SELECT {repository.VERSION_COLUMNS} FROM profile_version ORDER BY created_at DESC,rowid DESC"):
                version = repository.read_version(row)
                fingerprint = version["sha256"]
                version["revisions"] = revisions.get(fingerprint, [])
                version["test_count"] = passed.get(fingerprint, 0)
                versions.append(version)
            return {"engine": engine, "storage": repository.storage_counts(db), "versions": versions,
                    "active_revision": active[0], "draft_token": draft[1] if draft else None}

    def preview(self, category, filename, raw):
        with self.store.connect() as db:
            engine = repository.verify_engine(db)
            result = inspect_profile(category, filename, raw)
            result["duplicate"] = db.execute("SELECT 1 FROM profile_blob WHERE digest=?", (result["sha256"],)).fetchone() is not None
            return {**result, "engine": engine}

    def install(self, category, filename, raw):
        # Parse before the write lock. The transaction verifies the same in-memory bytes.
        inspect_profile(category, filename, raw)
        with self.store.connect(write=True) as db:
            repository.verify_engine(db)
            version, duplicate = repository.install_profile(db, category, filename, raw, int(self.store.clock()), "administrator")
            if not duplicate:
                self.store._audit(db, "profile_install")
            return {"version": version, "duplicate": duplicate}

    def export(self, identifier):
        with self.store.connect() as db:
            version = repository.version_record(db, identifier)
            return version["filename"], repository.profile_contents(db, version["category"], version["sha256"])

    def retire(self, identifier):
        with self.store.connect(write=True) as db:
            repository.verify_engine(db)
            version = repository.version_record(db, identifier)
            if version["retired"]:
                return None
            fingerprint = version["sha256"]
            revisions = repository.references_by_digest(db.execute("SELECT id,hashes FROM revision"))
            draft = self.store._draft(db)
            if draft:
                config = Configuration.model_validate_json(draft[5])
                names = profile_references(config)[version["category"]]
                if (version["reference"] in names or (version["legacy"] and version["filename"] in names)
                        or any(fingerprint in strict_json(serialized).values() for serialized in (draft[6], draft[7]) if serialized)):
                    raise ConfigurationConflict("This profile is referenced by the shared draft.")
            if fingerprint in revisions:
                raise ConfigurationConflict("This content is referenced by a retained configuration revision.")
            db.execute("UPDATE profile_version SET retired_at=? WHERE id=?", (int(self.store.clock()), identifier))
            self.store._audit(db, "profile_retire")

    def calibrate(self, token, machine_id, material_id, quality_id):
        if not calibration_slot.acquire(blocking=False):
            raise ConfigurationConflict("A controlled test slice is already running.")
        try:
            return self._calibrate(token, machine_id, material_id, quality_id)
        finally:
            calibration_slot.release()

    def _calibrate(self, token, machine_id, material_id, quality_id):
        with self.store.connect() as db:
            engine = repository.verify_engine(db)
            draft = self.store._check_draft(db, token)
        config = Configuration.model_validate_json(draft[5])
        catalogue = config.catalogue
        machine = catalogue.machines.get(machine_id)
        material = catalogue.materials.get(material_id)
        if (not machine or not material or quality_id not in material.qualities or not machine.machine_profile
                or not (machine.quoting_enabled and machine.operational and machine.profile_ready)):
            raise ConfigurationInvalid("Select an eligible draft printer and a material with a supported quality.")
        hashes, bundle = self.store.verify(config, strict_json(draft[6]) if draft[6] else None, partial=True)
        names = (machine.machine_profile, material.filament_profile, catalogue.qualities[quality_id].process_profile)
        fingerprints = repository.combination_fingerprints(names, hashes)
        key, provenance = repository.test_key(engine, fingerprints)
        with self.store.connect(write=True) as db:
            self.store._check_draft(db, token)
            existing = db.execute("SELECT result FROM profile_test WHERE key=?", (key,)).fetchone()
            if existing:
                return {**strict_json(existing[0]), "cached": True}
            last = db.execute("SELECT last_attempt FROM profile_test_window WHERE singleton=1").fetchone()[0]
            now = int(self.store.clock())
            if last and now - last < CALIBRATION_RETRY_SECONDS:
                raise ConfigurationConflict("Wait ten seconds before testing another combination.")
            if repository.storage_counts(db)["tests"] >= repository.MAX_PROFILE_TESTS:
                raise ConfigurationInvalid("Profile test storage is full.")
            db.execute("UPDATE profile_test_window SET last_attempt=? WHERE singleton=1", (now,))

        inputs = EstimateInputs(json.dumps(config.ordered_catalogue(), separators=(",", ":"), allow_nan=False),
                                config.pricing, profile_bundle=bundle, profile_engine=engine)
        chosen = current_inputs.set(inputs)
        try:
            with workspace(PROJECT_ROOT, "slicer", directory_factory=tempfile.TemporaryDirectory) as folder:
                model = Path(folder) / "calibration.stl"
                trimesh.creation.box(extents=[12, 12, 6]).export(model)
                stats = slice_stl(model, material=material_id, quality=quality_id, machine_id=machine_id)
                result = {"outcome": "passed", **provenance, "print_time_seconds": stats["print_time_seconds"],
                          "filament_g": stats["filament_g"], "layers": stats["layers"],
                          "effective_sha256": inputs.slicer["runtime_profiles_sha256"],
                          "tested_at": int(self.store.clock()), "actor": "administrator"}
                if not 0 < result["print_time_seconds"] <= 86400 or not 0 < result["filament_g"] <= 1000 or not 0 < result["layers"] <= 1000:
                    raise ValueError("Calibration statistics exceed supported bounds.")
        except SlicerTimeoutError:
            raise ConfigurationInvalid("The controlled test slice exceeded its processing deadline.") from None
        except (OSError, ValueError, RuntimeError, KeyError):
            raise ConfigurationInvalid("The selected combination could not slice the calibration model.") from None
        finally:
            current_inputs.reset(chosen)
        with self.store.connect(write=True) as db:
            # Successful evidence remains bound to the exact bytes even if
            # another operator changed the draft while the model was slicing.
            existing = db.execute("SELECT result FROM profile_test WHERE key=?", (key,)).fetchone()
            if existing:
                return {**strict_json(existing[0]), "cached": True}
            if repository.storage_counts(db)["tests"] >= repository.MAX_PROFILE_TESTS:
                raise ConfigurationInvalid("Profile test storage is full.")
            db.execute("INSERT INTO profile_test VALUES (?,?,?)", (key, canonical_json(provenance), canonical_json(result)))
            self.store._audit(db, "profile_test", draft_id=draft[0])
        return {**result, "cached": False}
