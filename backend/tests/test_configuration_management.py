"""Regression coverage for managed configuration, private API and real quotes."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import trimesh

from app import main
from app.admin_routes import AdminDenied, admin_router, denied_response
from app.services.admin_auth import AdminSettings, AdminStore
from app.services.commercial_features import CommercialFeatures
from app.services.configuration_models import Configuration, ConfigurationInvalid
from app.services.configuration_store import ConfigurationConflict, ConfigurationStore, ConfigurationUnavailable, configured_store
from app.services.estimate_store import EstimateStore
from app.services.printing_config import PROJECT_ROOT
from app.services.pricing import PricingConfig, calculate_pricing


def example():
    catalogue = json.loads((PROJECT_ROOT / "config/printing.json").read_text())
    return {
        "schema_version": 1,
        "catalogue": catalogue,
        "machine_order": list(catalogue["machines"]),
        "pricing": json.loads((PROJECT_ROOT / "config/pricing.demo.json").read_text()),
        "integrations": {"schema_version": 1},
        "analytics": {"schema_version": 1},
        "storage": {"schema_version": 1},
    }


def changed(config, minimum):
    data = config.model_dump(mode="json")
    data["pricing"]["commercial"]["minimum_order_eur"] = minimum
    return Configuration.model_validate(data)


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = ConfigurationStore(self.root / "configuration")
        self.config = Configuration.model_validate(example())

    def stage(self, active, config):
        draft = self.store.new_draft(active.id, "Synthetic pricing")
        draft = self.store.update_draft(draft.token, config, "Synthetic pricing")
        return self.store.validate_draft(draft.token)

    def test_explicit_bootstrap_persistence_and_revision_history(self):
        with patch.dict(os.environ, {"CONFIGURATION_MANAGEMENT_ENABLED": "false"}):
            self.assertIsNone(configured_store("development"))
        with self.assertRaises(ConfigurationUnavailable):
            self.store.pin()
        first = self.store.bootstrap(self.config)
        with self.assertRaises(ConfigurationConflict):
            self.store.bootstrap(self.config)
        self.assertEqual(list(json.loads(self.store.pin().catalogue_json)["machines"]), self.config.machine_order)
        draft = self.stage(first, changed(self.config, 27.25))
        self.assertEqual(self.store.pin().commercial.commercial.minimum_order_eur, 10)
        comparison = self.store.compare(draft.token)
        self.assertEqual([entry.path for entry in comparison.changes], ["/pricing/commercial/minimum_order_eur"])
        second = self.store.activate_draft(draft.token)
        reopened = ConfigurationStore(self.store.directory)
        self.assertEqual(reopened.pin().revision_id, second.id)
        self.assertEqual(reopened.pin().commercial.commercial.minimum_order_eur, 27.25)
        third = reopened.rollback(second.id, first.id, "Synthetic rollback")
        self.assertEqual(third.rollback_of, first.id)
        self.assertEqual(third.digest, first.digest)
        self.assertNotEqual(third.id, first.id)
        self.assertEqual(reopened.pin().commercial.commercial.minimum_order_eur, 10)
        self.assertEqual(reopened.export(second.id).configuration.pricing.commercial.minimum_order_eur, 27.25)
        self.assertEqual([row.id for row in reopened.history(0, 0, 5).revisions], [third.id, second.id, first.id])
        self.assertEqual(reopened.history(0, 0, 1).next_offset, 1)
        self.assertEqual(reopened.history(0, 0, 5).audit[0].action, "rollback")
        with reopened.connect(write=True) as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE revision SET description='overwrite'")

    def test_revision_and_audit_rows_reject_replacement(self):
        first = self.store.bootstrap(self.config)
        with self.store.connect(write=True) as db:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "Retained revision"):
                db.execute("INSERT OR REPLACE INTO revision SELECT "
                           "id,digest,'overwrite',created_at,activated_at,actor,source_revision,rollback_of,document,hashes "
                           "FROM revision WHERE id=?", (first.id,))
            with self.assertRaisesRegex(sqlite3.IntegrityError, "Retained audit"):
                db.execute("INSERT OR REPLACE INTO audit SELECT id,'overwrite',actor,at,revision_id,draft_id FROM audit")
        self.assertEqual(self.store.active_info(), first)
        self.assertEqual(self.store.history(0, 0, 5).audit[0].action, "bootstrap")

    def test_concurrent_activation_has_one_winner_and_rejects_stale_draft(self):
        first = self.store.bootstrap(self.config)
        draft = self.stage(first, changed(self.config, 45))
        barrier = threading.Barrier(2)

        def activate(_):
            barrier.wait(timeout=5)
            try:
                return self.store.activate_draft(draft.token)
            except ConfigurationConflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(activate, range(2)))
        self.assertEqual(sum(row is not None for row in result), 1)
        self.assertEqual(len(self.store.history(0, 0, 10).revisions), 2)
        active = self.store.active_info()
        stale = self.store.new_draft(active.id, "")
        self.store.rollback(active.id, first.id, "Synthetic rollback")
        with self.assertRaises(ConfigurationConflict):
            self.store.update_draft(stale.token, self.config, "")
        self.store.discard(stale.token)

    def test_strict_catalogue_validation_and_production_pricing_gate(self):
        for mutate in (
            lambda data: data["catalogue"]["machines"]["prusa_mk3s_04"].update(machine_profile="../other.json"),
            lambda data: data["catalogue"]["machines"]["prusa_mk3s_04"].update(nozzle_diameter_mm=float("inf")),
            lambda data: data["integrations"].update(api_key="synthetic credential"),
            lambda data: data["integrations"].update(schema_version=True),
        ):
            data = example()
            mutate(data)
            with self.assertRaises(ValidationError):
                Configuration.model_validate(data)
        for mutate in (
            lambda data: data["machine_order"].reverse() or data["machine_order"].pop(),
            lambda data: data["catalogue"].update(default_quality="unknown"),
            lambda data: data["pricing"]["materials"].pop("PETG"),
            lambda data: data["catalogue"]["machines"]["prusa_mk3s_04"].update(nozzle_diameter_mm=0.8),
            lambda data: data["catalogue"]["machines"]["my_mini_04"].update(quoting_enabled=True, profile_ready=True),
        ):
            data = example()
            mutate(data)
            with self.assertRaises(ConfigurationInvalid):
                self.store.verify(Configuration.model_validate(data))
        with self.assertRaisesRegex(ConfigurationInvalid, "Production requires"):
            ConfigurationStore(self.store.directory, production=True).bootstrap(self.config)

    def test_changed_profile_leaves_activation_and_rollback_unchanged(self):
        profiles = self.root / "profiles"
        shutil.copytree(PROJECT_ROOT / "profiles", profiles)
        store = ConfigurationStore(self.store.directory, profiles=profiles)
        first = store.bootstrap(self.config)
        candidate = store.new_draft(first.id, "")
        candidate = store.validate_draft(candidate.token)
        inputs = store.pin()
        source = profiles / "processes" / "standard.json"
        original = source.read_bytes()
        source.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ConfigurationInvalid, "fingerprints"):
            store.activate_draft(candidate.token)
        self.assertEqual(store.active_info().id, first.id)
        with self.assertRaisesRegex(ConfigurationInvalid, "fingerprints"):
            store.pin()
        copied = self.root / "operation-process.json"
        inputs.profile_copy(source, copied, "process")
        self.assertEqual(copied.read_bytes(), original)
        self.assertEqual(inputs.profiles["process"], hashlib.sha256(original).hexdigest())
        source.write_bytes(original)
        second = store.activate_draft(candidate.token)
        source.unlink()
        source.symlink_to(PROJECT_ROOT / "profiles" / "processes" / "standard.json")
        with self.assertRaisesRegex(ConfigurationInvalid, "approved profile"):
            store.rollback(second.id, first.id, "")
        self.assertEqual(store.active_info().id, second.id)

    def test_storage_and_audit_capacity_fail_atomically(self):
        first = self.store.bootstrap(self.config)
        candidate = self.stage(first, changed(self.config, 50))
        with patch("app.services.configuration_store.MAX_AUDIT_RECORDS", 0):
            with self.assertRaises(ConfigurationUnavailable):
                self.store.activate_draft(candidate.token)
        with patch("app.services.configuration_store.MAX_REVISIONS", 1):
            with self.assertRaises(ConfigurationUnavailable):
                self.store.activate_draft(candidate.token)
        self.assertEqual(self.store.active_info().id, first.id)
        self.assertEqual(self.store.state().draft.token, candidate.token)
        self.assertEqual(len(self.store.history(0, 0, 20).revisions), 1)
        self.store.directory.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "private"):
            self.store.pin()

    def test_admin_authorization_origin_csrf_and_portable_import(self):
        first = self.store.bootstrap(self.config)
        origin = "http://127.0.0.1:5187"
        settings = AdminSettings(self.root / "admin", origin, False)
        auth = AdminStore(settings.directory)
        password = secrets.token_urlsafe(24)
        auth.provision(password)
        app = FastAPI()
        app.add_exception_handler(AdminDenied, denied_response)
        app.include_router(admin_router(settings, lambda: {}, store=auth, configuration=self.store))
        path = "/admin/configuration"
        with TestClient(app, base_url=origin) as client:
            self.assertEqual(client.get(path + "/export").status_code, 401)
            self.assertEqual(client.get(path + "?editor=true").status_code, 401)
            self.assertEqual(client.post(path + "/draft", json={}).status_code, 401)
            login = client.post("/admin/login", json={"password": password}, headers={"Origin": origin})
            headers = {"Origin": origin, "X-Admin-CSRF": login.json()["csrf_token"]}
            self.assertEqual(client.post(path + "/draft", json={"active_id": first.id}).status_code, 403)
            self.assertEqual(client.post(path + "/draft", json={"active_id": first.id},
                                         headers={**headers, "Origin": "https://other.example.test"}).status_code, 403)
            export = client.get(path + "/export")
            self.assertEqual(export.status_code, 200)
            self.assertEqual(export.headers["cache-control"], "no-store")
            self.assertEqual(set(export.json()), {"format_version", "configuration", "profile_hashes"})
            self.assertNotIn(password, export.text)
            self.assertNotIn(headers["X-Admin-CSRF"], export.text)
            self.assertNotIn(str(self.root), export.text)
            editor = client.get(path + "?editor=true")
            self.assertEqual(editor.status_code, 200)
            self.assertEqual(editor.headers["cache-control"], "no-store")
            self.assertEqual(editor.json()["active_configuration"], export.json()["configuration"])
            self.assertIn({"name": "mymachines_petg.json", "material_id": "PETG"}, editor.json()["filament_profiles"])
            self.assertNotIn(str(PROJECT_ROOT), editor.text)
            self.assertEqual(client.post(path + "/import", json={"active_id": first.id, "document":
                {**export.json(), "secret": "synthetic"}}, headers=headers).status_code, 422)
            malformed = '{"active_id":"test","active_id":"test"}'
            self.assertEqual(client.post(path + "/import", content=malformed,
                                         headers={**headers, "Content-Type": "application/json"}).status_code, 422)
            self.assertEqual(client.post(path + "/import", content=b"a" * (129 * 1024),
                                         headers={**headers, "Content-Type": "application/json"}).status_code, 413)
            candidate = client.post(path + "/import", json={"active_id": first.id, "document": export.json()}, headers=headers)
            self.assertEqual(candidate.status_code, 200)
            token = candidate.json()["token"]
            payload = {"token": token, "configuration": export.json()["configuration"], "structured": True}
            self.assertEqual(client.put(path + "/draft", json=payload, headers={"Origin": origin}).status_code, 403)
            self.assertEqual(client.put(path + "/draft", json=payload,
                                        headers={**headers, "Origin": "https://other.example.test"}).status_code, 403)
            saved = client.put(path + "/draft", json=payload, headers=headers)
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(client.put(path + "/draft", json=payload, headers=headers).status_code, 409)
            token = saved.json()["token"]
            self.assertEqual(client.post(path + "/activate", json={"token": token}, headers=headers).status_code, 422)
            validated = client.post(path + "/validate", json={"token": token}, headers=headers)
            self.assertTrue(validated.json()["validated"])
            self.assertEqual(client.get(path + "/active").json()["id"], first.id)
            self.assertEqual(client.post(path + "/activate", json={"token": validated.json()["token"]},
                                         headers=headers).status_code, 200)
            self.assertEqual(client.get(path + "/history?limit=1").json()["next_offset"], 1)

    def test_structured_sections_save_one_draft_and_reject_invalid_cross_references(self):
        profiles = self.root / "profiles"
        shutil.copytree(PROJECT_ROOT / "profiles", profiles)
        store = ConfigurationStore(self.store.directory, profiles=profiles)
        first = store.bootstrap(self.config)
        draft = store.new_draft(first.id, "Synthetic structured editing")
        filament = profiles / "filaments" / "synthetic_abs.json"
        material_profile = json.loads((filament.parent / "mymachines_petg.json").read_text())
        material_profile["filament_type"] = ["ABS"]
        filament.write_text(json.dumps(material_profile))
        (filament.parent / "linked.json").symlink_to(filament)
        (filament.parent / "malformed.json").write_text('{"type":"filament","type":"filament"}')
        choices = {(profile.name, profile.material_id) for profile in store.state(True).filament_profiles}
        self.assertIn((filament.name, "ABS"), choices)
        self.assertFalse({"linked.json", "malformed.json"} & {name for name, _ in choices})

        data = draft.configuration.model_dump(mode="json")
        machines = data["catalogue"]["machines"]
        machines["synthetic_new"] = {**machines["my_mini_04"], "label": "Synthetic machine", "operational": False}
        data["pricing"]["machines"]["synthetic_new"] = dict(data["pricing"]["machines"]["my_mini_04"])
        data["machine_order"].insert(0, "synthetic_new")

        def save(token):
            return store.update_draft(token, Configuration.model_validate(data), draft.description, structured=True)

        machines["synthetic_new"]["quoting_enabled"] = True
        with self.assertRaisesRegex(ConfigurationInvalid, "approved printer profile"):
            save(draft.token)
        self.assertEqual(store.state().draft, draft)
        machines["synthetic_new"]["quoting_enabled"] = False
        machines_saved = save(draft.token)
        with self.assertRaises(ConfigurationConflict):
            save(draft.token)

        data["catalogue"]["materials"]["ABS"] = {"label": "Synthetic ABS", "filament_profile": filament.name,
                                                 "qualities": ["standard"]}
        with self.assertRaisesRegex(ConfigurationInvalid, "cover exactly"):
            save(machines_saved.token)
        data["pricing"]["materials"]["ABS"] = {"cost_per_kg_eur": 21.25}
        data["catalogue"]["default_material"] = "ABS"
        data["catalogue"]["default_quality"] = "fine"
        with self.assertRaisesRegex(ConfigurationInvalid, "default"):
            save(machines_saved.token)
        data["catalogue"]["default_quality"] = "standard"
        filament.write_text(json.dumps({**material_profile, "compatible_printers": []}))
        with self.assertRaisesRegex(ConfigurationInvalid, "incompatible"):
            save(machines_saved.token)
        self.assertEqual(store.state().draft, machines_saved)
        filament.write_text(json.dumps(material_profile))
        materials_saved = save(machines_saved.token)

        data["pricing"]["commercial"]["minimum_order_eur"] = 33.25
        data["pricing"]["configuration_kind"] = "private"
        with self.assertRaisesRegex(ConfigurationInvalid, "configuration kind"):
            save(materials_saved.token)
        data["pricing"]["configuration_kind"] = "demonstration"
        pricing_saved = save(materials_saved.token)
        self.assertEqual(pricing_saved.id, draft.id)
        self.assertFalse(pricing_saved.validated)
        self.assertEqual(store.export().configuration, self.config)
        self.assertEqual(store.pin().revision_id, first.id)
        self.assertIn("/pricing/commercial/minimum_order_eur", [change.path for change in store.compare(pricing_saved.token).changes])
        validated = store.validate_draft(pricing_saved.token)
        second = store.activate_draft(validated.token)
        active = store.export(second.id).configuration
        self.assertEqual(active.machine_order[0], "synthetic_new")
        self.assertEqual(active.pricing.materials["ABS"].cost_per_kg_eur, 21.25)
        self.assertEqual(active.pricing.commercial.minimum_order_eur, 33.25)
        self.assertEqual(set(active.catalogue.machines), set(active.pricing.machines))
        self.assertEqual(set(active.catalogue.materials), set(active.pricing.materials))
        self.assertEqual(active.storage, self.config.storage)
        store.rollback(second.id, first.id, "Synthetic rollback")
        self.assertEqual(store.export().configuration, self.config)

    def test_machine_indicator_reference_values_from_pricing_engine(self):
        # These synthetic inputs are also used by the frontend unit tests.
        pricing = PricingConfig("Synthetic machine", 1800, 300, 3000, 0.1875, 0.3125, 0.28,
                                24, 7.5, 2.5, 0, 0, 0)
        result = calculate_pricing(filament_cost_eur=0, print_time_seconds=3600, config=pricing)
        self.assertEqual(result["rates"]["depreciation_per_hour_eur"], 0.5)
        self.assertEqual(result["rates"]["maintenance_per_hour_eur"], 0.1875)
        self.assertEqual(result["rates"]["electricity_per_hour_eur"], 0.0875)
        self.assertEqual(result["internal"]["failure_exposed_cost_eur"], 0.78)
        self.assertEqual(result["costs"]["setup_labour_eur"], 3)
        self.assertEqual(result["costs"]["postprocess_labour_eur"], 1)

    def test_cli_bootstrap_uses_effective_json_then_requires_explicit_activation(self):
        if not Path("/opt/orca/AppRun").is_file():
            self.skipTest("Requires the pinned Docker backend.")
        pricing = self.root / "pricing.json"
        example_config = example()["pricing"]
        example_config["commercial"]["minimum_order_eur"] = 13.75
        pricing.write_text(json.dumps(example_config))
        result = subprocess.run([sys.executable, "-m", "app.configuration_operator", "bootstrap"],
                                env={**os.environ, "APP_ENV": "development", "PRICING_CONFIG_PATH": str(pricing),
                                     "CONFIGURATION_STORAGE_DIR": str(self.store.directory)}, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.store.pin().commercial.commercial.minimum_order_eur, 13.75)
        self.assertEqual(self.store.state().draft, None)

    def test_analysis_is_advisory_and_estimate_revalidates_current_catalogue(self):
        first = self.store.bootstrap(self.config)
        data = example()
        del data["pricing"]["materials"]["PETG"]
        del data["catalogue"]["materials"]["PETG"]
        draft = self.stage(first, Configuration.model_validate(data))
        model = trimesh.creation.box(extents=[10, 20, 30]).export(file_type="stl")
        files = {"file": ("synthetic.stl", model, "model/stl")}
        with patch.object(main, "configuration_store", self.store), TestClient(main.app) as client:
            self.assertIn("PETG", client.get("/options").json()["materials"])
            self.assertEqual(client.post("/analyze", files=files).json()["status"], "ready")
            self.store.activate_draft(draft.token)
            self.assertNotIn("PETG", client.get("/options").json()["materials"])
            with patch.object(main, "slice_stl") as slicer:
                estimate = client.post("/estimate?material=PETG", files=files)
            self.assertEqual(estimate.status_code, 400, estimate.text)
            self.assertEqual(estimate.json()["detail"], "Unsupported material.")
            slicer.assert_not_called()

    def test_real_quote_pins_revision_and_historical_receipt_across_activation(self):
        if not Path("/opt/orca/AppRun").is_file():
            self.skipTest("Requires the pinned Docker backend.")
        first = self.store.bootstrap(self.config)
        draft = self.stage(first, changed(self.config, 27.25))
        features = replace(CommercialFeatures(), lead_capture=True, storage_dir=self.root / "commercial")
        contents = trimesh.creation.box(extents=[10, 20, 30]).export(file_type="stl")
        posted = {"file": ("synthetic.stl", contents, "model/stl")}
        entered, proceed = threading.Event(), threading.Event()

        def wait_then_slice(*args):
            entered.set()
            if not proceed.wait(10):
                raise AssertionError("Activation did not complete during the estimate.")
            return real_calculate(*args)

        real_calculate = main._calculate_estimate
        with patch.object(main, "configuration_store", self.store), patch.object(main, "commercial_features", features):
            with TestClient(main.app) as client:
                self.assertEqual(client.get("/options").json()["defaults"]["machine"], "prusa_mk3s_04")
                with ThreadPoolExecutor(max_workers=1) as pool, patch.object(main, "_calculate_estimate", side_effect=wait_then_slice):
                    pending = pool.submit(client.post, "/estimate", files=posted)
                    try:
                        self.assertTrue(entered.wait(10))
                        second = self.store.activate_draft(draft.token)
                    finally:
                        proceed.set()
                    first_response = pending.result(90)
                self.assertEqual(first_response.status_code, 200, first_response.text)
                historical = first_response.json()
                commercial = historical["commercial"]
                snapshot_store = EstimateStore(features)
                def persisted():
                    return snapshot_store.authorize(commercial["estimate_reference"], commercial["authorization_token"])

                snapshot = persisted()
                self.assertEqual(snapshot["commercial_configuration_revision"], first.id)
                self.assertEqual(snapshot["provenance"]["managed_configuration_revision"], first.id)
                new = client.post("/estimate", files=posted)
                self.assertEqual(new.status_code, 200, new.text)
                self.store.rollback(second.id, first.id, "Synthetic rollback")
                restored = client.post("/estimate", files=posted)
                self.assertEqual(restored.status_code, 200, restored.text)
                prices = [quote["pricing"]["selling_price_eur"] for quote in (historical, new.json(), restored.json())]
                self.assertEqual(prices, [10, 27.25, 10])
                self.assertEqual(persisted(), snapshot)
                self.assertNotIn(first.id, first_response.text)
                print("Managed real OrcaSlicer prices (EUR), in flight / activated / rollback:", prices, flush=True)
