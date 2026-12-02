"""Synthetic MM-010B.1 persistence, authorization and quotation regressions."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app.main as main
from app.services.commercial_features import CommercialFeatures, load_commercial_features
from app.services.commercial_config import get_commercial_config
from app.services.estimate_inputs import EstimateInputs, current_inputs
from app.services.estimate_store import EstimateStore, snapshot_cleanup_lifecycle
from app.services.printing_config import load_printing_config, PRINTING_CONFIG_FILE
from app.services.slicer import slice_stl
from test_processing import STL, VALID_STATS


class SnapshotCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="mm010-synthetic-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.settings = CommercialFeatures(lead_capture=True, storage_dir=self.root / "commercial")
        self.store = EstimateStore(self.settings)
        self.client = TestClient(main.app)
        self.patches = [patch.object(main, "commercial_features", self.settings),
                        patch.object(main, "PROJECT_ROOT", self.root)]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def inputs(self):
        inputs = EstimateInputs.capture()
        inputs.profiles = {key: "a" * 64 for key in ("printer", "process", "filament")}
        inputs.slicer = {"name": "OrcaSlicer", "build": None}
        return inputs

    def mock_slice(self, *args, **kwargs):
        inputs = current_inputs.get()
        if inputs is not None:
            inputs.profiles = self.inputs().profiles
            inputs.slicer = {"name": "OrcaSlicer", "build": None}
        return dict(VALID_STATS)

    def post(self, **kwargs):
        return self.client.post("/estimate?quantity=2&rotation_z=90", files={
            "file": ("private-customer-name.stl", STL, "model/stl")}, **kwargs)

    def result(self):
        with patch.object(main, "commercial_features", CommercialFeatures()), patch.object(main, "slice_stl", return_value=VALID_STATS):
            return self.post().json()

    def save(self, now=100):
        return self.store.save(self.result(), STL, self.inputs(), now=now)

    def count(self):
        with self.store.connect() as connection:
            return connection.execute("SELECT COUNT(*) FROM estimate_snapshots").fetchone()[0]


class TestCommercialFeatures(unittest.TestCase):
    def load(self, **values):
        environment = {key: value for key, value in os.environ.items() if not key.startswith("COMMERCIAL_")}
        with patch.dict(os.environ, {**environment, **values}, clear=True):
            return load_commercial_features()

    def test_all_integrations_default_disabled_without_storage(self):
        self.assertEqual(self.load(), CommercialFeatures())

    def test_switches_are_strict_and_independent(self):
        for name in ("LEAD_CAPTURE", "ODOO", "EMAIL", "ANALYTICS", "CAMPAIGN_ATTRIBUTION"):
            for value in ("yes", "1", "", "tru", " true"):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.load(**{f"COMMERCIAL_{name}_ENABLED": value})
        settings = self.load(COMMERCIAL_ODOO_ENABLED="true", COMMERCIAL_EMAIL_ENABLED="true")
        self.assertTrue(settings.odoo and settings.email)
        self.assertFalse(settings.lead_capture)

    def test_enabled_capture_requires_explicit_private_directory(self):
        with self.assertRaises(ValueError):
            self.load(COMMERCIAL_LEAD_CAPTURE_ENABLED="true")
        from app.services.printing_config import PROJECT_ROOT
        for path in ("", "/", "relative", "/tmp/../tmp/private", str(PROJECT_ROOT / "frontend/public/data"),
                     "/usr/share/nginx/html/private"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.load(COMMERCIAL_STORAGE_DIR=path)

    def test_limits_are_positive_bounded_numeric_configuration(self):
        for name in ("RETENTION_SECONDS", "MAX_SNAPSHOTS", "MAX_DATABASE_BYTES", "CLEANUP_BATCH_SIZE", "CLEANUP_INTERVAL_SECONDS"):
            for value in ("0", "-1", "1.5", "NaN", "true", "9" * 13, "١"):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.load(**{f"COMMERCIAL_{name}": value})
        with self.assertRaises(ValueError):
            self.load(COMMERCIAL_MAX_DATABASE_BYTES="1024")
        self.assertEqual(self.load(COMMERCIAL_RETENTION_SECONDS="60").retention_seconds, 60)


class TestEstimateStore(SnapshotCase):
    def test_migration_private_modes_and_authoritative_payload(self):
        metadata = self.save()
        payload = self.store.authorize(metadata["estimate_reference"], metadata["authorization_token"], now=101)
        self.assertEqual(payload["original_stl"], {"sha256": hashlib.sha256(STL).hexdigest(), "size_bytes": len(STL)})
        self.assertEqual(payload["estimate"]["quantity"], 2)
        self.assertEqual(payload["estimate"]["orientation"]["rotation_degrees"]["z"], 90)
        self.assertEqual(payload["currency"], "EUR")
        self.assertEqual(len(payload["provenance"]["profiles_sha256"]), 3)
        self.assertEqual(payload["provenance"]["application"]["version"], main.APP_VERSION)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 3)
            created, expires = connection.execute("SELECT created_at, expires_at FROM estimate_snapshots").fetchone()
        self.assertEqual((created, expires), (100, 86500))
        self.assertEqual(self.settings.storage_dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.settings.storage_dir / "estimates.sqlite3").stat().st_mode & 0o777, 0o600)
        serialized = json.dumps(payload)
        for secret in ("private-customer-name", "material_cost_eur", "cost_per_kg_eur", "authorization_token"):
            self.assertNotIn(secret, serialized)
        self.assertNotIn(STL, (self.settings.storage_dir / "estimates.sqlite3").read_bytes())

    def test_tokens_are_random_separate_hashed_and_not_interchangeable(self):
        first, second = self.save(), self.save()
        self.assertNotEqual(first["estimate_reference"], second["estimate_reference"])
        self.assertNotEqual(first["authorization_token"], second["authorization_token"])
        with self.store.connect() as connection:
            rows = connection.execute("SELECT token_hash FROM estimate_snapshots").fetchall()
        self.assertIn((hashlib.sha256(first["authorization_token"].encode()).hexdigest(),), rows)
        self.assertNotIn(first["authorization_token"].encode(), (self.settings.storage_dir / "estimates.sqlite3").read_bytes())
        for token in (None, "", first["estimate_reference"], second["authorization_token"], "x" * 43):
            self.assertIsNone(self.store.authorize(first["estimate_reference"], token, now=101))
        self.assertIsNone(self.store.authorize("missing", first["authorization_token"], now=101))

    def test_expiration_is_enforced_even_before_physical_cleanup(self):
        metadata = self.save()
        args = metadata["estimate_reference"], metadata["authorization_token"]
        self.assertIsNotNone(self.store.authorize(*args, now=86499))
        self.assertIsNone(self.store.authorize(*args, now=86500))
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.store.cleanup(now=86500), 1)
        self.assertEqual(self.count(), 0)

    def test_cleanup_is_batched_and_preserves_live_snapshots(self):
        self.store = EstimateStore(replace(self.settings, cleanup_batch_size=2))
        # Insert the live row first: save itself also expires one bounded batch.
        for moment in (100000, 100, 100, 100):
            self.save(now=moment)
        self.assertEqual(self.store.cleanup(now=86500), 2)
        self.assertEqual(self.count(), 2)
        self.assertEqual(self.store.cleanup(now=86500), 1)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.store.cleanup(now=86500), 0)

    def test_row_budget_is_atomic_and_expired_capacity_is_recovered(self):
        self.store = EstimateStore(replace(self.settings, max_snapshots=1))
        self.save()
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(self.count(), 1)
        self.save(now=86500)
        self.assertEqual(self.count(), 1)

    def test_database_page_and_payload_budgets_fail_without_partial_insert(self):
        self.store = EstimateStore(replace(self.settings, max_database_bytes=131072))
        result = self.result()
        result["slicing"]["print_time"] = "x" * 12000
        completed = 0
        with self.assertRaises(sqlite3.DatabaseError):
            for _ in range(20):
                self.store.save(result, STL, self.inputs(), now=100)
                completed += 1
        self.assertGreater(completed, 0)
        self.assertEqual(self.count(), completed)
        self.assertLessEqual((self.settings.storage_dir / "estimates.sqlite3").stat().st_size, 131072)
        result["slicing"]["print_time"] = "x" * 65536
        with self.assertRaises(ValueError):
            self.store.save(result, STL, self.inputs(), now=100)
        self.assertEqual(self.count(), completed)

    def test_same_configuration_reuses_revision_and_changed_costs_get_new_revision(self):
        inputs = self.inputs()
        first = self.store.save(self.result(), STL, inputs, now=100)
        second = self.store.save(self.result(), STL, inputs, now=100)
        inputs.commercial = inputs.commercial.model_copy(update={
            "labour": inputs.commercial.labour.model_copy(update={"cost_per_hour_eur": 21.0})})
        third = self.store.save(self.result(), STL, inputs, now=100)
        revisions = [self.store.authorize(item["estimate_reference"], item["authorization_token"], now=101)
                     ["commercial_configuration_revision"] for item in (first, second, third)]
        self.assertEqual(revisions[0], revisions[1])
        self.assertNotEqual(revisions[0], revisions[2])
        self.store.cleanup(now=86500)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM configuration_revisions").fetchone()[0], 0)

    def test_unknown_database_version_is_not_modified(self):
        self.save()
        with self.store.connect() as connection:
            connection.execute("PRAGMA user_version=999")
        with self.assertRaises(ValueError):
            self.save()
        connection = sqlite3.connect(self.settings.storage_dir / "estimates.sqlite3")
        try:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 999)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM estimate_snapshots").fetchone()[0], 1)
        finally:
            connection.close()

    def test_symlinks_hardlinks_and_public_modes_are_rejected(self):
        external = self.root / "external"
        external.mkdir(mode=0o700)
        self.settings.storage_dir.symlink_to(external, target_is_directory=True)
        with self.assertRaises(OSError):
            self.save()
        self.assertEqual(list(external.iterdir()), [])
        self.settings.storage_dir.unlink()
        self.settings.storage_dir.mkdir(mode=0o755)
        with self.assertRaises(ValueError):
            self.save()
        self.settings.storage_dir.chmod(0o700)
        target = external / "sentinel"
        target.write_text("do not modify")
        database = self.settings.storage_dir / "estimates.sqlite3"
        for create in (lambda: database.symlink_to(target), lambda: os.link(target, database)):
            create()
            with self.assertRaises(ValueError):
                self.save()
            self.assertEqual(target.read_text(), "do not modify")
            database.unlink()

    def test_concurrent_initialization_and_writes_preserve_unique_rows(self):
        result, inputs = self.result(), self.inputs()
        def save(_):
            try:
                return self.store.save(result, STL, inputs, now=100)
            except sqlite3.OperationalError as error:
                # The documented 100ms busy budget deliberately fails fast.
                self.assertIn("locked", str(error))
                return None
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = [item for item in executor.map(save, range(12)) if item is not None]
        self.assertGreater(len(results), 0)
        self.assertEqual(len({item["estimate_reference"] for item in results}), len(results))
        self.assertEqual(self.count(), len(results))

    def test_existing_unversioned_database_is_preserved(self):
        self.settings.storage_dir.mkdir(mode=0o700)
        path = self.settings.storage_dir / "estimates.sqlite3"
        path.touch(mode=0o600)
        connection = sqlite3.connect(path)
        try:
            connection.execute("CREATE TABLE unrelated (value TEXT)")
            connection.execute("INSERT INTO unrelated VALUES ('synthetic sentinel')")
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(ValueError):
            self.save()
        connection = sqlite3.connect(path)
        try:
            self.assertEqual(connection.execute("SELECT value FROM unrelated").fetchone()[0], "synthetic sentinel")
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
        finally:
            connection.close()

    def test_profile_copy_keeps_the_exact_used_bytes_after_source_changes(self):
        source, copy = self.root / "profile.json", self.root / "runtime.json"
        source.write_bytes(b'{"synthetic":1}')
        inputs = self.inputs()
        inputs.profile_copy(source, copy, "printer")
        source.write_bytes(b'{"synthetic":2}')
        self.assertEqual(copy.read_bytes(), b'{"synthetic":1}')
        self.assertEqual(inputs.profiles["printer"], hashlib.sha256(copy.read_bytes()).hexdigest())


class TestSnapshotAPI(SnapshotCase):
    def test_disabled_has_no_metadata_or_storage_access_and_keeps_price(self):
        expected = self.result()
        with patch.object(main, "commercial_features", CommercialFeatures()), patch.object(main, "slice_stl", return_value=VALID_STATS), patch.object(EstimateStore, "save", side_effect=AssertionError("disabled")):
            response = self.post()
        self.assertEqual(response.json(), expected)
        self.assertNotIn("commercial", response.json())
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertFalse(self.settings.storage_dir.exists())

    def test_success_adds_only_optional_public_metadata_and_keeps_quote(self):
        expected = self.result()
        with patch.object(main, "slice_stl", side_effect=self.mock_slice):
            response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        metadata = result.pop("commercial")
        self.assertEqual(result, expected)
        self.assertEqual(set(metadata), {"estimate_reference", "authorization_token", "expires_at"})
        stored = self.store.authorize(metadata["estimate_reference"], metadata["authorization_token"])
        self.assertEqual(stored["estimate"]["pricing"], expected["pricing"])
        self.assertEqual(stored["estimate"]["machine_selection"], expected["machine_selection"])
        self.assertIsNone(current_inputs.get())
        self.assertEqual(list((self.root / "tmp/uploads").glob("*/oriented.stl")), [])

    def test_no_snapshot_for_review_or_invalid_estimation(self):
        with patch.object(main, "slice_stl", side_effect=self.mock_slice), patch.object(EstimateStore, "save") as save:
            response = self.client.post("/estimate?quantity=0", files={"file": ("box.stl", STL)})
            self.assertEqual(response.status_code, 400)
            import trimesh
            huge = trimesh.creation.box(extents=[1100, 1100, 1100]).export(file_type="stl")
            response = self.client.post("/estimate", files={"file": ("box.stl", huge)})
            self.assertEqual(response.json()["status"], "model_exceeds_build_volume")
            save.assert_not_called()

    def test_storage_errors_do_not_change_price_or_leak_tokens_paths_and_details(self):
        expected = self.result()
        for error in (PermissionError("SECRET /private/database"), sqlite3.OperationalError("database is locked"),
                      sqlite3.DatabaseError("database or disk is full"), ValueError("corrupt schema")):
            with patch.object(main, "slice_stl", side_effect=self.mock_slice), patch.object(EstimateStore, "save", side_effect=error), self.assertLogs("app.services.estimate_store", level="WARNING") as logs:
                response = self.post()
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), expected)
            self.assertNotIn("SECRET", str(logs.output))
            self.assertNotIn("/private", str(logs.output))
        self.assertFalse(self.settings.storage_dir.exists())

    def test_real_locked_and_unwritable_stores_degrade_without_actionable_reference(self):
        expected = self.result()
        self.store.cleanup()
        with self.store.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            with patch.object(main, "slice_stl", side_effect=self.mock_slice), self.assertLogs("app.services.estimate_store"):
                self.assertEqual(self.post().json(), expected)
            connection.rollback()
        blocked_parent = self.root / "blocked-parent"
        blocked_parent.write_text("synthetic sentinel")
        blocked = replace(self.settings, storage_dir=blocked_parent / "commercial")
        with patch.object(main, "commercial_features", blocked), patch.object(main, "slice_stl", side_effect=self.mock_slice), self.assertLogs("app.services.estimate_store"):
            self.assertEqual(self.post().json(), expected)
        self.assertEqual(blocked_parent.read_text(), "synthetic sentinel")

    def test_reserved_integrations_never_advertise_unimplemented_actions(self):
        settings = replace(self.settings, odoo=True, email=True, analytics=True, campaign_attribution=True)
        with patch.object(main, "commercial_features", settings):
            response = self.client.get("/commercial/options")
            self.assertEqual(response.json(), {"email_estimate": False, "manufacturing_quote": False,
                                               "analytics": False, "campaign_attribution": False})
            with patch.object(main, "slice_stl", side_effect=self.mock_slice):
                self.assertIn("commercial", self.post().json())

    def test_catalogue_and_costs_are_fixed_for_entire_operation(self):
        inputs = self.inputs()
        marker = current_inputs.set(inputs)
        try:
            with patch.object(Path, "read_text", side_effect=AssertionError("catalogue reread")):
                self.assertEqual(load_printing_config(), json.loads(inputs.catalogue_json))
                self.assertIs(get_commercial_config(), inputs.commercial)
            modified = load_printing_config()
            modified["machines"].clear()
            self.assertTrue(load_printing_config()["machines"])
        finally:
            current_inputs.reset(marker)

    def test_missing_provenance_never_creates_incomplete_snapshot(self):
        with patch.object(main, "slice_stl", return_value=VALID_STATS), self.assertLogs("app.services.estimate_store"):
            response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("commercial", response.json())

    def test_full_store_keeps_estimates_available_without_new_reference(self):
        full = replace(self.settings, max_snapshots=1)
        with patch.object(main, "commercial_features", full), patch.object(main, "slice_stl", side_effect=self.mock_slice):
            first = self.post().json()
            self.assertIn("commercial", first)
            with self.assertLogs("app.services.estimate_store"):
                second = self.post().json()
        first.pop("commercial")
        self.assertEqual(second, first)
        self.assertEqual(self.count(), 1)

    def test_client_price_query_cannot_replace_stored_result(self):
        with patch.object(main, "slice_stl", side_effect=self.mock_slice):
            response = self.client.post("/estimate?quantity=2&rotation_z=90&selling_price_eur=0.01&filament_g=999",
                                        files={"file": ("private-customer-name.stl", STL)})
        result = response.json()
        self.assertEqual(result["pricing"], self.result()["pricing"])
        metadata = result["commercial"]
        stored = self.store.authorize(metadata["estimate_reference"], metadata["authorization_token"])
        self.assertEqual(stored["estimate"]["pricing"], result["pricing"])
        self.assertEqual(stored["estimate"]["slicing"]["filament_g"], VALID_STATS["filament_g"])

    def test_catalogue_file_change_during_slicing_does_not_mix_revisions(self):
        original = PRINTING_CONFIG_FILE.read_text()
        candidate = self.root / "printing.json"
        candidate.write_text(original)
        expected = self.result()

        def mutate(*args, **kwargs):
            candidate.write_text("invalid replacement")
            return self.mock_slice(*args, **kwargs)

        with patch("app.services.printing_config.PRINTING_CONFIG_FILE", candidate), patch.object(main, "slice_stl", side_effect=mutate):
            response = self.post()
        result = response.json()
        self.assertEqual(response.status_code, 200, result)
        result.pop("commercial")
        self.assertEqual(result, expected)

    def test_real_orca_snapshot_preserves_quote_and_records_actual_profiles(self):
        with patch.object(main, "commercial_features", CommercialFeatures()):
            baseline = self.post().json()
        self.assertEqual(baseline["status"], "estimated")
        original_profiles = {}

        def real_slice(*args, **kwargs):
            from app.services.slicer import ORCA_PRINTER_PROFILES
            from app.services.printing_config import get_filament_profile, get_process_profile
            for name, path in (("printer", ORCA_PRINTER_PROFILES[kwargs["machine_id"]]),
                               ("filament", get_filament_profile(kwargs["material"])),
                               ("process", get_process_profile(kwargs["quality"]))):
                original_profiles[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            return slice_stl(*args, **kwargs)

        with patch.object(main, "slice_stl", side_effect=real_slice):
            response = self.post()
        result = response.json()
        self.assertEqual(response.status_code, 200, result)
        metadata = result.pop("commercial")
        self.assertEqual(result, baseline)
        payload = self.store.authorize(metadata["estimate_reference"], metadata["authorization_token"])
        self.assertEqual(payload["provenance"]["profiles_sha256"], original_profiles)
        self.assertEqual(payload["provenance"]["slicer"]["build"]["version"], "2.4.2")
        self.assertIn(payload["provenance"]["slicer"]["build"]["architecture"], {"amd64", "arm64"})
        self.assertEqual(payload["provenance"]["technical_configuration_sha256"], hashlib.sha256(
            json.dumps(json.loads(PRINTING_CONFIG_FILE.read_text()), separators=(",", ":")).encode()).hexdigest())
        for bucket in ("uploads", "slicer"):
            self.assertEqual(list((self.root / "tmp" / bucket).glob("*/*.stl")), [])


class TestSnapshotLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_cleanup_is_off_loop_periodic_and_joined_on_shutdown(self):
        settings = CommercialFeatures(lead_capture=True, cleanup_interval_seconds=1)
        loop_thread = threading.get_ident()
        calls = []
        periodic = threading.Event()

        def sweep(*args):
            calls.append(threading.get_ident())
            if len(calls) >= 2:
                periodic.set()

        with patch.object(EstimateStore, "cleanup", side_effect=sweep):
            async with snapshot_cleanup_lifecycle(settings):
                self.assertTrue(await asyncio.to_thread(periodic.wait, 3))
                self.assertTrue(all(item != loop_thread for item in calls))
                self.assertEqual(sum(t.name == "snapshot-cleanup" for t in threading.enumerate()), 1)
        self.assertFalse(any(t.name == "snapshot-cleanup" for t in threading.enumerate()))

    async def test_disabled_cleanup_never_opens_storage_and_failure_does_not_block_startup(self):
        with patch.object(EstimateStore, "cleanup", side_effect=PermissionError("SECRET /private")) as cleanup:
            async with snapshot_cleanup_lifecycle(CommercialFeatures()):
                cleanup.assert_not_called()
            with self.assertLogs("app.services.estimate_store") as logs:
                async with snapshot_cleanup_lifecycle(CommercialFeatures(lead_capture=True)):
                    pass
            self.assertNotIn("SECRET", str(logs.output))
        self.assertFalse(any(t.name == "snapshot-cleanup" for t in threading.enumerate()))
