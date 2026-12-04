"""Managed profile security, compatibility, migration and real OrcaSlicer tests."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import trimesh

from app import main
from app.admin_routes import AdminDenied, admin_router, denied_response
from app.services.admin_auth import AdminSettings, AdminStore
from app.services.commercial_features import CommercialFeatures
from app.services.configuration_models import Configuration, ConfigurationExport, ConfigurationInvalid, MAX_PROFILE_BYTES
from app.services.configuration_store import ConfigurationConflict, ConfigurationStore
from app.services.estimate_store import EstimateStore
from app.services.managed_profiles import ProfileManagement, initialize_profiles
from app.services.printing_config import PROJECT_ROOT
from app.services.processing import ProcessingCapacity
from app.services.profile_policy import inspect_profile
from test_configuration_management import example


SOURCE = {
    "printers": "prusa_mk3s_0.4.json",
    "filaments": "mymachines_pla.json",
    "processes": "standard.json",
}


def source(category, **changes):
    original = json.loads((PROJECT_ROOT / "profiles" / category / SOURCE[category]).read_bytes())
    original.update(changes)
    return json.dumps(original).encode()


class ProfilePolicyTests(unittest.TestCase):
    def test_strict_supported_categories_and_rejected_inputs(self):
        for category, filename in SOURCE.items():
            meta = inspect_profile(category, filename, source(category))
            self.assertEqual(meta["category"], category)
            self.assertEqual(meta["verification"], "structural")

        cases = [
            ("processes", "../outside.json", source("processes")),
            ("unknown", "safe.json", source("processes")),
            ("filaments", "safe.json", source("processes")),
            ("processes", "safe.json", b'{"a":1,"a":2}'),
            ("processes", "safe.json", b'{"a":NaN}'),
            ("processes", "safe.json", source("processes", layer_height="1e999")),
            ("processes", "safe.json", source("processes", layer_height=[["0.20"]])),
            ("processes", "safe.json", source("processes", support_threshold_angle="invalid")),
            ("processes", "safe.json", source("processes", wall_loops=["2"])),
            ("processes", "safe.json", source("processes", inherits="Unknown upstream preset")),
            ("filaments", "safe.json", source("filaments", filament_density=["NaN"])),
            ("printers", "safe.json", source("printers", inherits="Unknown upstream preset")),
            ("printers", "safe.json", source("printers", bed_custom_model="external.stl")),
            ("printers", "safe.json", source("printers", bbl_use_printhost="1")),
            ("processes", "safe.json", source("processes", post_process=[])),
            ("processes", "safe.json", source("processes", filename_format="external/path.gcode")),
            ("filaments", "safe.json", b"x" * (MAX_PROFILE_BYTES + 1)),
        ]
        for category, filename, raw in cases:
            with self.subTest(category=category, case=cases.index((category, filename, raw))):
                with self.assertRaises(ConfigurationInvalid):
                    inspect_profile(category, filename, raw)
        ordinary = source("printers", machine_start_gcode="G28\nM104 S200")
        self.assertEqual(inspect_profile("printers", "ordinary.json", ordinary)["verification"], "structural")


@unittest.skipUnless(Path("/opt/orca/AppRun").is_file(), "Requires the pinned Docker backend.")
class ManagedProfileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.profile_root = self.root / "profiles"
        shutil.copytree(PROJECT_ROOT / "profiles", self.profile_root)
        self.time = 100
        self.legacy = ConfigurationStore(self.root / "configuration", profiles=self.profile_root, clock=lambda: self.time)
        self.config = Configuration.model_validate(example())

    def managed(self):
        result = initialize_profiles(self.legacy)
        store = ConfigurationStore(self.legacy.directory, profiles=self.profile_root, profile_management=True, clock=self.legacy.clock)
        return store, ProfileManagement(store), result

    def test_migration_is_atomic_and_unavailable_history_is_retained(self):
        historical = self.profile_root / "processes" / "historical.json"
        historical.write_bytes(source("processes"))
        data = example()
        data["catalogue"]["qualities"]["standard"]["process_profile"] = historical.name
        first = self.legacy.bootstrap(Configuration.model_validate(data))
        candidate = self.legacy.new_draft(first.id, "")
        candidate = self.legacy.update_draft(candidate.token, self.config, "")
        candidate = self.legacy.validate_draft(candidate.token)
        second = self.legacy.activate_draft(candidate.token)
        # This historical file needs its own recorded SHA rather than a copy
        # of the active process bytes.
        other = self.profile_root / "processes" / "standard.json"
        original = other.read_bytes()
        historical.unlink()
        other.write_bytes(original + b"\n")
        with self.assertRaises(ConfigurationInvalid):
            initialize_profiles(self.legacy)
        with self.legacy.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_schema WHERE name='profile_blob'").fetchone())
        self.assertEqual(self.legacy.active_info(), second)
        other.write_bytes(original)
        before = self.legacy.export(second.id)
        store, _, result = self.managed()
        self.assertEqual(result["revisions_unavailable"], 1)
        self.assertEqual(store.active_info(), second)
        self.assertEqual(store.export(second.id), before)
        with store.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
        history = {row.id: row.profiles_available for row in store.history(0, 0, 10).revisions}
        self.assertEqual(history, {first.id: False, second.id: True})
        with self.assertRaisesRegex(ConfigurationInvalid, "exact recorded"):
            store.rollback(second.id, first.id, "")
        other.unlink()
        self.assertEqual(store.pin().profile_bundle["processes/standard.json"], original)
        self.assertEqual(store.pin().revision_id, second.id)

    def test_grandfathering_is_limited_to_activated_combinations(self):
        data = example()
        historical_name = "managed-" + "0" * 32 + ".json"
        original = (self.profile_root / "processes" / "fine.json").read_bytes()
        (self.profile_root / "processes" / historical_name).write_bytes(original)
        data["catalogue"]["qualities"]["fine"]["process_profile"] = historical_name
        data["catalogue"]["materials"]["PETG"]["qualities"].remove("fine")
        data["catalogue"]["machines"]["my_cloner_04"]["operational"] = False
        first = self.legacy.bootstrap(Configuration.model_validate(data))

        store, profiles, _ = self.managed()
        self.assertEqual(store.pin().profile_bundle[f"processes/{historical_name}"], original)
        draft = store.new_draft(first.id, "")
        self.assertTrue(store.validate_draft(draft.token).validated)
        draft = store.state().draft
        data["catalogue"]["materials"]["PETG"]["qualities"].append("fine")
        draft = store.update_draft(draft.token, Configuration.model_validate(data), "", structured=True)
        with self.assertRaisesRegex(ConfigurationInvalid, "successful test slice"):
            store.validate_draft(draft.token)
        self.assertEqual(store.active_info(), first)

        result = profiles.calibrate(draft.token, "prusa_mk3s_04", "PETG", "fine")
        self.assertEqual(result["outcome"], "passed")
        approved = store.validate_draft(draft.token)
        self.assertEqual(store.activate_draft(approved.token).source_revision, first.id)

        with store.connect(write=True) as db:
            for table in ("profile_engine", "profile_blob", "profile_version", "profile_test",
                          "legacy_profile_reference", "legacy_profile_revision"):
                with self.subTest(table=table), self.assertRaisesRegex(sqlite3.IntegrityError, "Retained"):
                    db.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM {table} LIMIT 1")

    def test_versions_original_export_deduplication_capacity_and_retirement(self):
        first = self.legacy.bootstrap(self.config)
        store, profiles, _ = self.managed()
        available = profiles.inventory()["storage"]
        installed = {}
        for category in SOURCE:
            raw = source(category, name=f"Synthetic {category}")
            version = profiles.install(category, "synthetic.json", raw)["version"]
            installed[category] = version
            self.assertEqual(profiles.export(version["id"]), ("synthetic.json", raw))
            self.assertTrue(profiles.install(category, "synthetic.json", raw)["duplicate"])
        self.assertEqual(profiles.inventory()["storage"]["blobs"], available["blobs"] + 3)
        new_raw = source("processes", name="Synthetic second process", sparse_infill_density="21%")
        newer = profiles.install("processes", "synthetic.json", new_raw)["version"]
        self.assertNotEqual(newer["reference"], installed["processes"]["reference"])
        self.assertEqual(newer["identity"], installed["processes"]["identity"])
        alias = profiles.install("processes", "alias.json", new_raw)["version"]
        self.assertNotEqual(newer["id"], alias["id"])
        self.assertEqual(profiles.inventory()["storage"]["blobs"], available["blobs"] + 4)
        counts = profiles.inventory()["storage"]
        with patch("app.services.profile_repository.MAX_PROFILE_STORAGE_BYTES", counts["bytes"]):
            with self.assertRaisesRegex(ConfigurationInvalid, "full"):
                profiles.install("processes", "limit.json", source("processes", name="Synthetic over capacity"))
        self.assertEqual(profiles.inventory()["storage"], counts)
        profiles.retire(alias["id"])
        self.assertTrue(next(item for item in profiles.inventory()["versions"] if item["id"] == alias["id"])["retired"])
        self.assertEqual(profiles.export(alias["id"])[1], new_raw)
        with store.connect(write=True) as db, self.assertRaisesRegex(sqlite3.IntegrityError, "Final profile retirement"):
            db.execute("UPDATE profile_version SET retired_at=NULL WHERE id=?", (alias["id"],))
        draft = store.new_draft(first.id, "")
        data = draft.configuration.model_dump(mode="json")
        data["catalogue"]["qualities"]["standard"]["process_profile"] = newer["reference"]
        draft = store.update_draft(draft.token, Configuration.model_validate(data), "", structured=True)
        transferred = ConfigurationStore(self.root / "portable", profiles=self.profile_root)
        target_revision = transferred.bootstrap(self.config)
        initialize_profiles(transferred)
        target = ConfigurationStore(transferred.directory, profile_management=True)
        target_import = ProfileManagement(target).install("processes", "synthetic.json", new_raw)["version"]
        self.assertEqual(target_import["reference"], newer["reference"])
        hashes, _ = store.verify(draft.configuration)
        legacy_name = draft.configuration.model_dump(mode="json")
        legacy_name["catalogue"]["qualities"]["standard"]["process_profile"] = "synthetic.json"
        relabelled_hashes = {**hashes, "processes/synthetic.json": hashes[f"processes/{newer['reference']}"]}
        del relabelled_hashes[f"processes/{newer['reference']}"]
        with self.assertRaisesRegex(ConfigurationInvalid, "recorded legacy"):
            target.new_draft(target_revision.id, "", ConfigurationExport(
                format_version=1, configuration=Configuration.model_validate(legacy_name), profile_hashes=relabelled_hashes))
        imported = target.new_draft(target_revision.id, "", ConfigurationExport(
            format_version=1, configuration=draft.configuration, profile_hashes=hashes))
        self.assertEqual(imported.configuration, draft.configuration)
        self.assertFalse(imported.validated)
        with self.assertRaises(ConfigurationConflict):
            profiles.retire(newer["id"])
        original = next(row for row in profiles.inventory()["versions"] if row["legacy"])
        with self.assertRaises(ConfigurationConflict):
            profiles.retire(original["id"])
        with store.connect(write=True) as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT OR REPLACE INTO profile_blob SELECT * FROM profile_blob WHERE digest=?", (newer["sha256"],))
        self.assertEqual(store.pin().revision_id, first.id)

    def test_protected_profile_operations_and_shared_slicing_capacity(self):
        first = self.legacy.bootstrap(self.config)
        store, _, _ = self.managed()
        draft = store.new_draft(first.id, "")
        origin = "http://127.0.0.1:5187"
        settings = AdminSettings(self.root / "admin", origin, False)
        auth = AdminStore(settings.directory)
        password = secrets.token_urlsafe(27)
        auth.provision(password)
        app = FastAPI()
        app.add_exception_handler(AdminDenied, denied_response)
        app.include_router(admin_router(settings, lambda: {}, store=auth, configuration=store))
        path = "/admin/configuration/profiles"
        raw = source("processes", name="Synthetic HTTP profile")
        data = {"filename": "synthetic.json", "category": "processes", "contents": b64encode(raw).decode()}
        calibration = {"token": draft.token, "machine": "prusa_mk3s_04", "material": "PLA", "quality": "standard"}
        with TestClient(app, base_url=origin) as client:
            self.assertEqual(client.get(path).status_code, 401)
            self.assertEqual(client.post(path, json=data).status_code, 401)
            self.assertEqual(client.post(path + "/test", json=calibration).status_code, 401)
            login = client.post("/admin/login", json={"password": password}, headers={"Origin": origin})
            headers = {"Origin": origin, "X-Admin-CSRF": login.json()["csrf_token"]}
            self.assertEqual(client.post(path, json=data, headers={"Origin": origin}).status_code, 403)
            self.assertEqual(client.post(path, json=data, headers={**headers, "Origin": "https://other.example.test"}).status_code, 403)
            self.assertEqual(client.post(path + "/test", json=calibration, headers={"Origin": origin}).status_code, 403)
            self.assertEqual(client.post(path + "/test", json=calibration,
                                         headers={**headers, "Origin": "https://other.example.test"}).status_code, 403)
            self.assertEqual(client.post(path, json={**data, "contents": "!" * 352000}, headers=headers).status_code, 413)
            preview = client.post(path + "/preview", json=data, headers=headers)
            self.assertEqual(preview.status_code, 200, preview.text)
            self.assertFalse(preview.json()["duplicate"])
            self.assertEqual(preview.headers["cache-control"], "no-store")
            saved = client.post(path, json=data, headers=headers)
            self.assertEqual(saved.status_code, 200, saved.text)
            identifier = saved.json()["version"]["id"]
            original = client.get(path + f"/{identifier}/export")
            self.assertEqual(original.content, raw)
            self.assertEqual(original.headers["cache-control"], "no-store")
            self.assertEqual(store.active_info(), first)
            capacity = ProcessingCapacity(1)
            lease = capacity.admit()
            try:
                with patch("app.profile_routes.processing_capacity", capacity):
                    blocked = client.post(path + "/test", headers=headers, json={
                        "token": draft.token, "machine": "prusa_mk3s_04", "material": "PLA", "quality": "standard"})
                self.assertEqual(blocked.status_code, 503)
                self.assertEqual(blocked.headers["retry-after"], "5")
            finally:
                lease.finish_request()
                capacity.executor.shutdown()

    def test_real_calibration_quote_activation_and_rollback_pin_exact_bytes(self):
        # Technical filament presets cannot replace the private commercial material cost.
        (self.profile_root / "filaments" / SOURCE["filaments"]).write_bytes(source("filaments", filament_cost=["9000"]))
        first = self.legacy.bootstrap(self.config)
        store, profiles, _ = self.managed()
        version = profiles.install("processes", "synthetic-coarse.json", source(
            "processes", name="Synthetic coarse process", layer_height="0.28"))["version"]
        draft = store.new_draft(first.id, "")
        data = draft.configuration.model_dump(mode="json")
        data["catalogue"]["qualities"]["standard"].update(layer_height_mm=0.28, process_profile=version["reference"])
        draft = store.update_draft(draft.token, Configuration.model_validate(data), "", structured=True)
        with self.assertRaisesRegex(ConfigurationInvalid, "successful test slice"):
            store.validate_draft(draft.token)
        self.time += 11
        alternative = profiles.calibrate(draft.token, "prusa_mk3s_04", "PLA", "fine")
        self.assertNotEqual(alternative["profiles"]["processes"], version["sha256"])
        with self.assertRaisesRegex(ConfigurationInvalid, "successful test slice"):
            store.validate_draft(draft.token)
        for machine in ("prusa_mk3s_04", "my_cloner_04"):
            for material in ("PLA", "PETG"):
                self.time += 11
                result = profiles.calibrate(draft.token, machine, material, "standard")
                self.assertEqual(result["outcome"], "passed")
                self.assertEqual(result["profiles"]["processes"], version["sha256"])
                self.assertNotEqual(result["profiles"]["filaments"], result["effective_sha256"]["filament"])
                self.assertTrue(profiles.calibrate(draft.token, machine, material, "standard")["cached"])
        draft = store.validate_draft(draft.token)
        features = replace(CommercialFeatures(), lead_capture=True, storage_dir=self.root / "commercial")
        model = trimesh.creation.box(extents=[15, 15, 12]).export(file_type="stl")
        files = {"file": ("synthetic.stl", model, "model/stl")}
        entered, release = threading.Event(), threading.Event()
        calculate = main._calculate_estimate

        def pause_snapshot(*args):
            entered.set()
            if not release.wait(10):
                raise AssertionError("Expected activation during a pinned estimate.")
            return calculate(*args)

        with patch.object(main, "configuration_store", store), patch.object(main, "commercial_features", features), TestClient(main.app) as client:
            with ThreadPoolExecutor(max_workers=1) as pool, patch.object(main, "_calculate_estimate", side_effect=pause_snapshot):
                future = pool.submit(client.post, "/estimate", files=files)
                try:
                    self.assertTrue(entered.wait(10))
                    second = store.activate_draft(draft.token)
                finally:
                    release.set()
                before = future.result(90)
            after = client.post("/estimate", files=files)
            store.rollback(second.id, first.id, "Synthetic rollback")
            restored = client.post("/estimate", files=files)
        for response in (before, after, restored):
            self.assertEqual(response.status_code, 200, response.text)
        original, changed, rollback = (response.json() for response in (before, after, restored))
        self.assertEqual(original["slicing"], rollback["slicing"])
        self.assertNotEqual(original["slicing"]["layers"], changed["slicing"]["layers"])
        self.assertNotEqual(original["slicing"]["print_time_seconds"], changed["slicing"]["print_time_seconds"])
        self.assertEqual(original["pricing"]["selling_price_eur"], 10)
        self.assertEqual(rollback["pricing"]["selling_price_eur"], 10)
        snapshot = EstimateStore(features).authorize(original["commercial"]["estimate_reference"], original["commercial"]["authorization_token"])
        self.assertEqual(snapshot["commercial_configuration_revision"], first.id)
        self.assertNotEqual(snapshot["provenance"]["profiles_sha256"]["process"], version["sha256"])
        self.assertEqual(store.pin().profile_bundle["processes/standard.json"], (self.profile_root / "processes/standard.json").read_bytes())
        self.assertEqual(store.history(0, 0, 5).revisions[0].rollback_of, first.id)
        print("Managed profile quote in flight / activated / rollback (layers, seconds):",
              [(quote["slicing"]["layers"], quote["slicing"]["print_time_seconds"]) for quote in (original, changed, rollback)], flush=True)
