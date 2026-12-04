"""Content-addressed profile records in the private configuration transaction."""

from collections import defaultdict
from itertools import product
import re

from app.services.configuration_models import ConfigurationInvalid, strict_json
from app.services.estimate_inputs import canonical_json, digest
from app.services.profile_policy import inspect_profile, pinned_engine

MAX_PROFILE_STORAGE_BYTES = 24 * 1024 * 1024
MAX_PROFILE_VERSIONS = 256
MAX_PROFILE_TESTS = 512
CALIBRATION = "box-12x12x6-v1"
COMBINATION_CATEGORIES = ("printers", "filaments", "processes")

SCHEMA = (
    "CREATE TABLE profile_engine (singleton INTEGER PRIMARY KEY CHECK(singleton=1), provenance TEXT NOT NULL)",
    "CREATE TABLE profile_blob (digest TEXT PRIMARY KEY, category TEXT NOT NULL, contents BLOB NOT NULL)",
    "CREATE TABLE profile_version (id TEXT PRIMARY KEY, category TEXT NOT NULL, filename TEXT NOT NULL, "
    "digest TEXT NOT NULL REFERENCES profile_blob(digest), created_at INTEGER NOT NULL, actor TEXT NOT NULL, "
    "metadata TEXT NOT NULL, legacy INTEGER NOT NULL, retired_at INTEGER, UNIQUE(category,filename,digest))",
    "CREATE TABLE profile_test (key TEXT PRIMARY KEY, provenance TEXT NOT NULL, result TEXT NOT NULL)",
    "CREATE TABLE profile_test_window (singleton INTEGER PRIMARY KEY CHECK(singleton=1), last_attempt INTEGER NOT NULL)",
    "CREATE TABLE legacy_profile_reference (category TEXT NOT NULL, filename TEXT NOT NULL, digest TEXT NOT NULL, "
    "PRIMARY KEY(category,filename,digest))",
    "CREATE TABLE legacy_profile_revision (id TEXT PRIMARY KEY REFERENCES revision(id))",
    "CREATE TRIGGER profile_engine_immutable BEFORE UPDATE ON profile_engine BEGIN SELECT RAISE(ABORT,'Immutable profile engine'); END",
    "CREATE TRIGGER profile_engine_retained BEFORE DELETE ON profile_engine BEGIN SELECT RAISE(ABORT,'Retained profile engine'); END",
    "CREATE TRIGGER profile_blob_immutable BEFORE UPDATE ON profile_blob BEGIN SELECT RAISE(ABORT,'Immutable profile'); END",
    "CREATE TRIGGER profile_blob_retained BEFORE DELETE ON profile_blob BEGIN SELECT RAISE(ABORT,'Retained profile'); END",
    "CREATE TRIGGER profile_version_immutable BEFORE UPDATE OF id,category,filename,digest,created_at,actor,metadata,legacy "
    "ON profile_version BEGIN SELECT RAISE(ABORT,'Immutable profile version'); END",
    "CREATE TRIGGER profile_version_retained BEFORE DELETE ON profile_version BEGIN SELECT RAISE(ABORT,'Retained profile version'); END",
    "CREATE TRIGGER profile_version_retirement_final BEFORE UPDATE OF retired_at ON profile_version "
    "WHEN OLD.retired_at IS NOT NULL OR NEW.retired_at IS NULL BEGIN SELECT RAISE(ABORT,'Final profile retirement'); END",
    "CREATE TRIGGER profile_test_immutable BEFORE UPDATE ON profile_test BEGIN SELECT RAISE(ABORT,'Immutable profile test'); END",
    "CREATE TRIGGER profile_test_retained BEFORE DELETE ON profile_test BEGIN SELECT RAISE(ABORT,'Retained profile test'); END",
    "CREATE TRIGGER legacy_profile_reference_immutable BEFORE UPDATE ON legacy_profile_reference "
    "BEGIN SELECT RAISE(ABORT,'Immutable legacy profile reference'); END",
    "CREATE TRIGGER legacy_profile_reference_retained BEFORE DELETE ON legacy_profile_reference "
    "BEGIN SELECT RAISE(ABORT,'Retained legacy profile reference'); END",
    "CREATE TRIGGER legacy_profile_revision_immutable BEFORE UPDATE ON legacy_profile_revision "
    "BEGIN SELECT RAISE(ABORT,'Immutable legacy profile revision'); END",
    "CREATE TRIGGER legacy_profile_revision_retained BEFORE DELETE ON legacy_profile_revision "
    "BEGIN SELECT RAISE(ABORT,'Retained legacy profile revision'); END",
)
VERSION_COLUMNS = "id,category,filename,digest,created_at,actor,metadata,legacy,retired_at"


def version_reference(identifier):
    return f"managed-{identifier}.json"


def is_version_reference(name):
    return re.fullmatch(r"managed-[0-9a-f]{32}\.json", name) is not None


def verify_engine(db):
    engine = pinned_engine()
    row = db.execute("SELECT provenance FROM profile_engine WHERE singleton=1").fetchone()
    if row is None or strict_json(row[0]) != engine:
        raise ConfigurationInvalid("This profile storage requires its original pinned OrcaSlicer build and dependencies.")
    return engine


def storage_counts(db):
    blobs, size = db.execute("SELECT COUNT(*), COALESCE(SUM(length(contents)),0) FROM profile_blob").fetchone()
    versions = db.execute("SELECT COUNT(*) FROM profile_version").fetchone()[0]
    tests = db.execute("SELECT COUNT(*) FROM profile_test").fetchone()[0]
    return {"bytes": size, "max_bytes": MAX_PROFILE_STORAGE_BYTES, "blobs": blobs, "versions": versions,
            "max_versions": MAX_PROFILE_VERSIONS, "tests": tests, "max_tests": MAX_PROFILE_TESTS}


def read_version(row):
    identifier, category, filename, fingerprint, created, actor, metadata, legacy, retired = row
    return {**strict_json(metadata), "id": identifier, "identity": f"{category}/{filename}",
            "reference": version_reference(identifier), "sha256": fingerprint, "created_at": created, "actor": actor,
            "legacy": bool(legacy), "retired": retired is not None}


def install_profile(db, category, filename, raw, created, actor, *, legacy=False):
    metadata = inspect_profile(category, filename, raw)
    fingerprint = metadata["sha256"]
    row = db.execute(f"SELECT {VERSION_COLUMNS} FROM profile_version WHERE category=? AND filename=? AND digest=?",
                     (category, filename, fingerprint)).fetchone()
    if row:
        return read_version(row), True
    existing = db.execute("SELECT category FROM profile_blob WHERE digest=?", (fingerprint,)).fetchone()
    counts = storage_counts(db)
    if counts["versions"] >= MAX_PROFILE_VERSIONS or (not existing and counts["bytes"] + len(raw) > MAX_PROFILE_STORAGE_BYTES):
        raise ConfigurationInvalid("Managed profile storage is full. Existing profile versions were retained.")
    if existing is None:
        db.execute("INSERT INTO profile_blob VALUES (?,?,?)", (fingerprint, category, raw))
    elif existing[0] != category:
        raise ConfigurationInvalid("The profile fingerprint does not match its stored category.")
    # The reference can be reproduced by an independent installation of the
    # same original file under the same category and filename.
    identifier = digest(canonical_json(["managed-profile-v1", category, filename, fingerprint]).encode())[:32]
    row = (identifier, category, filename, fingerprint, created, actor, canonical_json(metadata), int(legacy), None)
    db.execute("INSERT INTO profile_version VALUES (?,?,?,?,?,?,?,?,?)", row)
    return read_version(row), False


def version_record(db, identifier):
    record = db.execute(f"SELECT {VERSION_COLUMNS} FROM profile_version WHERE id=?", (identifier,)).fetchone()
    if record is None:
        raise ConfigurationInvalid("The requested profile version is unavailable.")
    return read_version(record)


def profile_contents(db, category, fingerprint):
    row = db.execute("SELECT contents FROM profile_blob WHERE digest=? AND category=?", (fingerprint, category)).fetchone()
    if row is None or digest(row[0]) != fingerprint:
        raise ConfigurationInvalid("The exact recorded profile contents are unavailable.")
    return row[0]


def is_legacy_binding(db, category, name, fingerprint):
    return fingerprint is not None and db.execute(
        "SELECT 1 FROM legacy_profile_reference WHERE category=? AND filename=? AND digest=?",
        (category, name, fingerprint),
    ).fetchone() is not None


def resolve_profile(db, category, name, expected=None):
    # Schema 1 allowed basenames that look like the new managed references.
    # A recorded legacy name and exact fingerprint retain their original meaning.
    if is_legacy_binding(db, category, name, expected):
        return profile_contents(db, category, expected)
    if is_version_reference(name):
        version = version_record(db, name.removeprefix("managed-").removesuffix(".json"))
        if (version["category"] != category or (expected is not None and version["sha256"] != expected)
                or (version["retired"] and expected is None)):
            raise ConfigurationInvalid("The selected profile version is incompatible or retired.")
        fingerprint = version["sha256"]
    elif expected is not None:
        # A supplied configuration export cannot opt into the legacy
        # qualification exemption by relabelling a newly imported BLOB.
        raise ConfigurationInvalid("This fingerprint is not a recorded legacy profile reference.")
    else:
        row = db.execute("SELECT digest FROM profile_version WHERE category=? AND filename=? AND legacy=1 AND retired_at IS NULL",
                         (category, name)).fetchone()
        if row is None:
            raise ConfigurationInvalid("Select an installed immutable profile version.")
        fingerprint = row[0]
    return profile_contents(db, category, fingerprint)


def references_by_digest(revisions):
    references = defaultdict(list)
    for identifier, serialized in revisions:
        for fingerprint in set(strict_json(serialized).values()):
            references[fingerprint].append(identifier)
    return references


def test_key(engine, fingerprints):
    provenance = {"engine": engine, "profiles": fingerprints, "calibration": CALIBRATION}
    return digest(canonical_json(provenance).encode()), provenance


def combination_fingerprints(names, hashes):
    return {category: hashes[f"{category}/{name}"] for category, name in zip(COMBINATION_CATEGORIES, names)}


def eligible_combinations(config):
    catalogue = config.catalogue
    printers = {machine.machine_profile for machine in catalogue.machines.values()
                if machine.machine_profile and machine.operational and machine.profile_ready and machine.quoting_enabled}
    material_processes = {(material.filament_profile, catalogue.qualities[quality].process_profile)
                          for material in catalogue.materials.values() for quality in material.qualities}
    return ((printer, filament, process) for printer, (filament, process) in product(printers, material_processes))
