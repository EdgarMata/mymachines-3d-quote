"""Private configuration revisions, optimistic drafts and append-only history."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from pydantic import Field, JsonValue

from app.api_config import boolean_setting
from app.services.commercial_features import private_path
from app.services.configuration_models import (
    Configuration, ConfigurationExport, ConfigurationInvalid, FilamentProfile, ManagedFilamentProfile, SettingsModel, MAX_DOCUMENT_BYTES,
    available_filament_profiles, profile_references, validate_configuration,
)
from app.services.estimate_inputs import EstimateInputs, canonical_json, digest
from app.services.private_sqlite import begin_immediate, private_sqlite, retry_busy_before_transaction
from app.services import profile_repository

DATABASE = "configuration.sqlite3"
SCHEMA_VERSION = 1
PROFILE_SCHEMA_VERSION = 2
PAGE_BUDGET = 16 * 1024 * 1024
PROFILE_PAGE_BUDGET = 48 * 1024 * 1024
MAX_REVISIONS = 128
MAX_AUDIT_RECORDS = 1024
ACTOR = "administrator"


class ConfigurationConflict(ValueError):
    """The supplied revision or draft token is stale."""


class ConfigurationUnavailable(ValueError):
    """Management is enabled but its private storage is unavailable."""


class RevisionInfo(SettingsModel):
    id: str
    digest: str
    description: str
    created_at: int
    activated_at: int
    actor: str
    source_revision: str | None
    rollback_of: str | None
    profiles_available: bool | None = None


class DraftInfo(SettingsModel):
    id: str
    token: str
    source_revision: str
    description: str
    created_at: int
    validated: bool
    configuration: Configuration


class AuditInfo(SettingsModel):
    id: int
    action: str
    actor: str
    at: int
    revision_id: str | None
    draft_id: str | None


class ConfigurationState(SettingsModel):
    active: RevisionInfo
    draft: DraftInfo | None


class ConfigurationEditorState(ConfigurationState):
    active_configuration: Configuration
    filament_profiles: list[ManagedFilamentProfile | FilamentProfile]
    managed_profiles: bool = False
    printer_profiles: dict[str, str] = Field(default_factory=dict)


class History(SettingsModel):
    revisions: list[RevisionInfo]
    audit: list[AuditInfo]
    next_offset: int | None
    next_audit_offset: int | None


class Change(SettingsModel):
    path: str
    active: JsonValue
    draft: JsonValue


class Comparison(SettingsModel):
    changes: list[Change] = Field(max_length=128)
    truncated: bool


def configuration_directory():
    directory = private_path("CONFIGURATION_STORAGE_DIR")
    if directory is None:
        raise ConfigurationUnavailable("Configuration storage is unavailable.")
    resolved = directory.resolve()
    for name in ("ADMIN_STORAGE_DIR", "COMMERCIAL_STORAGE_DIR", "COMMERCIAL_ANALYTICS_STORAGE_DIR"):
        if os.getenv(name):
            other = Path(os.environ[name]).resolve()
            if other.is_relative_to(resolved) or resolved.is_relative_to(other):
                raise ConfigurationUnavailable("Configuration storage must be separate from other private stores.")
    return directory


def configured_store(environment):
    if boolean_setting("CONFIGURATION_MANAGEMENT_ENABLED", False):
        return ConfigurationStore(configuration_directory(), production=environment == "production",
                                  profile_management=boolean_setting("MANAGED_PROFILES_ENABLED", False))
    return None


SCHEMA = (
    "CREATE TABLE revision (id TEXT PRIMARY KEY, digest TEXT NOT NULL, description TEXT NOT NULL, "
    "created_at INTEGER NOT NULL, activated_at INTEGER NOT NULL, actor TEXT NOT NULL, "
    "source_revision TEXT REFERENCES revision(id), rollback_of TEXT REFERENCES revision(id), "
    "document TEXT NOT NULL, hashes TEXT NOT NULL)",
    "CREATE TABLE active (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
    "revision_id TEXT NOT NULL REFERENCES revision(id))",
    "CREATE TABLE draft (singleton INTEGER PRIMARY KEY CHECK(singleton=1), id TEXT NOT NULL, token TEXT NOT NULL, "
    "source_revision TEXT NOT NULL REFERENCES revision(id), description TEXT NOT NULL, created_at INTEGER NOT NULL, "
    "document TEXT NOT NULL, expected TEXT, validated TEXT)",
    "CREATE TABLE audit (id INTEGER PRIMARY KEY, action TEXT NOT NULL, actor TEXT NOT NULL, "
    "at INTEGER NOT NULL, revision_id TEXT REFERENCES revision(id), draft_id TEXT)",
    "CREATE TRIGGER revision_immutable BEFORE UPDATE ON revision BEGIN SELECT RAISE(ABORT,'Immutable revision'); END",
    "CREATE TRIGGER revision_retained BEFORE DELETE ON revision BEGIN SELECT RAISE(ABORT,'Retained revision'); END",
    "CREATE TRIGGER audit_immutable BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'Immutable audit'); END",
    "CREATE TRIGGER audit_retained BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'Retained audit'); END",
)


def document_text(config):
    encoded = json.dumps(config.model_dump(mode="json", exclude_none=True), separators=(",", ":"), allow_nan=False)
    if len(encoded.encode()) > MAX_DOCUMENT_BYTES:
        raise ConfigurationInvalid("Configuration document exceeds its size limit.")
    return encoded


def export_digest(config, hashes):
    return digest(canonical_json({"format_version": 1, "configuration": config.model_dump(mode="json", exclude_none=True),
                                  "profile_hashes": hashes}).encode())


class ConfigurationStore:
    def __init__(self, directory, *, production=False, profiles=None, clock=time.time, profile_management=False):
        self.directory, self.production, self.profiles, self.clock = directory, production, profiles, clock
        self.profile_management = profile_management

    @contextmanager
    def connect(self, *, write=False, initialize=False, migration=False):
        if not initialize and not (self.directory / DATABASE).is_file():
            raise ConfigurationUnavailable("Configuration has not been initialized.")
        with private_sqlite(self.directory, DATABASE) as db:
            def configure():
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA secure_delete=ON")
                # REPLACE must also run the delete triggers on retained rows.
                db.execute("PRAGMA recursive_triggers=ON")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                page_size = db.execute("PRAGMA page_size").fetchone()[0]
                pages = (PROFILE_PAGE_BUDGET if self.profile_management or migration else PAGE_BUDGET) // page_size
                if db.execute(f"PRAGMA max_page_count={pages}").fetchone()[0] > pages:
                    raise ConfigurationUnavailable("Configuration storage exceeds its capacity.")
                return version

            version = retry_busy_before_transaction(db, configure)
            expected_version = PROFILE_SCHEMA_VERSION if self.profile_management and not migration else SCHEMA_VERSION
            if version != expected_version and (version != 0 or not initialize or self.profile_management):
                raise ConfigurationUnavailable("Unsupported configuration storage schema.")
            if write:
                begin_immediate(db)
            else:
                db.execute("BEGIN")
            try:
                if write:
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                    if initialize and version == 0:
                        if db.execute("SELECT 1 FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'").fetchone():
                            raise ConfigurationUnavailable("Unrecognized configuration database.")
                        for statement in SCHEMA:
                            db.execute(statement)
                        db.execute("PRAGMA user_version=1")
                    elif version != expected_version:
                        raise ConfigurationUnavailable("Unsupported configuration storage schema.")
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def _active(self, db):
        row = db.execute("SELECT revision.* FROM active JOIN revision ON revision.id=active.revision_id").fetchone()
        if row is None:
            raise ConfigurationUnavailable("Configuration has not been initialized.")
        return row

    def _revision(self, db, revision_id):
        row = db.execute("SELECT * FROM revision WHERE id=?", (revision_id,)).fetchone()
        if row is None:
            raise ConfigurationConflict("The requested revision is unavailable.")
        return row

    def _info(self, row):
        return RevisionInfo(**dict(zip(RevisionInfo.model_fields, row[:8])))

    def _draft(self, db):
        return db.execute("SELECT id,token,source_revision,description,created_at,document,expected,validated FROM draft").fetchone()

    def _draft_info(self, row):
        if row is None:
            return None
        return DraftInfo(id=row[0], token=row[1], source_revision=row[2], description=row[3],
                         created_at=row[4], configuration=Configuration.model_validate_json(row[5]), validated=row[7] is not None)

    def _check_draft(self, db, token):
        row = self._draft(db)
        if row is None or row[1] != token or row[2] != self._active(db)[0]:
            raise ConfigurationConflict("The draft or active revision changed. Reload before continuing.")
        return row

    def _audit(self, db, action, actor=ACTOR, revision_id=None, draft_id=None):
        if db.execute("SELECT COUNT(*) FROM audit").fetchone()[0] >= MAX_AUDIT_RECORDS:
            raise ConfigurationUnavailable("Configuration audit capacity has been reached.")
        db.execute("INSERT INTO audit(action,actor,at,revision_id,draft_id) VALUES (?,?,?,?,?)",
                   (action, actor, int(self.clock()), revision_id, draft_id))

    def _activate(self, db, config, hashes, description, created, source, rollback_of=None, actor=ACTOR):
        if db.execute("SELECT COUNT(*) FROM revision").fetchone()[0] >= MAX_REVISIONS:
            raise ConfigurationUnavailable("Configuration revision capacity has been reached.")
        revision = RevisionInfo(id=uuid4().hex, digest=export_digest(config, hashes), description=description,
                                created_at=created, activated_at=int(self.clock()), actor=actor,
                                source_revision=source, rollback_of=rollback_of)
        db.execute("INSERT INTO revision VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (*revision.model_dump(exclude={"profiles_available"}).values(), document_text(config), canonical_json(hashes)))
        db.execute("INSERT INTO active VALUES (1,?) ON CONFLICT(singleton) DO UPDATE SET revision_id=excluded.revision_id",
                   (revision.id,))
        return revision

    def verify(self, config, expected=None, *, partial=False, qualify=False):
        if not self.profile_management:
            return validate_configuration(config, production=self.production, expected=expected, root=self.profiles)
        with self.connect() as db:
            engine = profile_repository.verify_engine(db)
            hashes, profiles = validate_configuration(
                config, production=self.production, expected=None if partial else expected,
                loader=lambda category, name: profile_repository.resolve_profile(
                    db, category, name, (expected or {}).get(f"{category}/{name}")),
            )
            if qualify:
                self._verify_profile_qualification(db, config, engine, hashes)
            return hashes, profiles

    def _verify_profile_qualification(self, db, config, engine, hashes):
        successful = {row[0] for row in db.execute("SELECT key FROM profile_test")}
        pending = set()
        for names in profile_repository.eligible_combinations(config):
            fingerprints = profile_repository.combination_fingerprints(names, hashes)
            key, _ = profile_repository.test_key(engine, fingerprints)
            if key not in successful:
                pending.add((names, tuple(fingerprints.values())))
        if not pending:
            return

        # Grandfather only exact filename and byte combinations from revisions
        # active before migration. An old-looking filename is not evidence.
        for document, manifest, recorded_digest in db.execute(
                "SELECT document,hashes,digest FROM legacy_profile_revision JOIN revision USING (id) ORDER BY revision.rowid DESC"):
            original = Configuration.model_validate_json(document)
            original_hashes = json.loads(manifest)
            if export_digest(original, original_hashes) != recorded_digest:
                continue
            for names in profile_repository.eligible_combinations(original):
                fingerprints = profile_repository.combination_fingerprints(names, original_hashes)
                pending.discard((names, tuple(fingerprints.values())))
            if not pending:
                return
        raise ConfigurationInvalid("Every newly eligible profile combination needs a successful test slice.")

    def bootstrap(self, config, *, hashes=None):
        hashes, _ = self.verify(config, hashes)
        with self.connect(write=True, initialize=True) as db:
            if db.execute("SELECT 1 FROM active").fetchone():
                raise ConfigurationConflict("Configuration is already initialized.")
            revision = self._activate(db, config, hashes, "Initial JSON configuration", int(self.clock()), None,
                                      actor="operator")
            self._audit(db, "bootstrap", "operator", revision.id)
            return revision

    def active_info(self):
        with self.connect() as db:
            return self._info(self._active(db))

    def state(self, include_editor=False):
        with self.connect() as db:
            active = self._active(db)
            state = ConfigurationState(active=self._info(active), draft=self._draft_info(self._draft(db)))
            if include_editor and self.profile_management:
                rows = db.execute(f"SELECT {profile_repository.VERSION_COLUMNS} FROM profile_version "
                                  "WHERE retired_at IS NULL ORDER BY filename, created_at, rowid")
                versions = [profile_repository.read_version(row) for row in rows]
                return ConfigurationEditorState(
                    active=state.active, draft=state.draft,
                    active_configuration=Configuration.model_validate_json(active[8]), managed_profiles=True,
                    printer_profiles={version["reference"]: version["name"] for version in versions if version["category"] == "printers"},
                    filament_profiles=[
                        ManagedFilamentProfile(name=version["reference"], label=version["name"], material_id=version["metadata"]["material_id"])
                        for version in versions if version["category"] == "filaments"
                    ],
                )
        if not include_editor:
            return state
        return ConfigurationEditorState(
            active=state.active, draft=state.draft,
            active_configuration=Configuration.model_validate_json(active[8]),
            filament_profiles=available_filament_profiles(self.profiles),
        )

    def new_draft(self, active_id, description, imported=None):
        if imported is not None:
            self.verify(imported.configuration, imported.profile_hashes)
        with self.connect(write=True) as db:
            active = self._active(db)
            if active[0] != active_id or self._draft(db):
                raise ConfigurationConflict("The active revision changed or a draft already exists.")
            if imported is not None and self.profile_management:
                self._check_profile_retirements(db, imported.configuration, imported.profile_hashes)
            draft_id = uuid4().hex
            document = active[8] if imported is None else document_text(imported.configuration)
            expected = active[9] if imported is None else canonical_json(imported.profile_hashes)
            db.execute("INSERT INTO draft VALUES (1,?,?,?,?,?,?,?,NULL)",
                       (draft_id, uuid4().hex, active_id, description, int(self.clock()), document, expected))
            self._audit(db, "draft_import" if imported is not None else "draft_create", draft_id=draft_id)
            return self._draft_info(self._draft(db))

    def update_draft(self, token, config, description, structured=False):
        document = document_text(config)
        if structured:
            with self.connect() as db:
                row = self._check_draft(db, token)
            saved = Configuration.model_validate_json(row[5])
            if config.pricing.configuration_kind != saved.pricing.configuration_kind:
                raise ConfigurationInvalid("Structured editing preserves the existing configuration kind.")
            self._verify_draft(config, row[6])
        with self.connect(write=True) as db:
            row = self._check_draft(db, token)
            if self.profile_management:
                self._check_profile_retirements(db, config, json.loads(row[6]) if row[6] else {})
            # Retain hashes for unchanged references, including imported ones.
            db.execute("UPDATE draft SET token=?, document=?, description=?, validated=NULL WHERE singleton=1",
                       (uuid4().hex, document, description))
            self._audit(db, "draft_update", draft_id=row[0])
            return self._draft_info(self._draft(db))

    def discard(self, token):
        with self.connect(write=True) as db:
            row = self._draft(db)
            if row is None or row[1] != token:
                raise ConfigurationConflict("The draft changed. Reload before continuing.")
            db.execute("DELETE FROM draft")
            self._audit(db, "draft_discard", draft_id=row[0])

    def _check_profile_retirements(self, db, config, expected):
        for category, names in profile_references(config).items():
            for name in names:
                if profile_repository.is_version_reference(name) and not profile_repository.is_legacy_binding(
                        db, category, name, expected.get(f"{category}/{name}")):
                    version = profile_repository.version_record(db, name.removeprefix("managed-").removesuffix(".json"))
                    if version["retired"]:
                        raise ConfigurationInvalid("A selected profile version is retired.")

    def _verify_draft(self, config, recorded_hashes, *, qualify=False):
        expected = json.loads(recorded_hashes) if recorded_hashes else {}
        hashes, _ = self.verify(config, expected if self.profile_management else None, partial=True, qualify=qualify)
        if any(hashes[key] != expected[key] for key in hashes.keys() & expected.keys()):
            raise ConfigurationInvalid("Approved profile contents differ from the recorded fingerprints.")
        return hashes

    def validate_draft(self, token):
        with self.connect() as db:
            row = self._check_draft(db, token)
        hashes = self._verify_draft(Configuration.model_validate_json(row[5]), row[6], qualify=True)
        with self.connect(write=True) as db:
            self._check_draft(db, token)
            db.execute("UPDATE draft SET token=?, validated=? WHERE singleton=1", (uuid4().hex, canonical_json(hashes)))
            self._audit(db, "draft_validate", draft_id=row[0])
            return self._draft_info(self._draft(db))

    def activate_draft(self, token):
        with self.connect() as db:
            row = self._check_draft(db, token)
        if row[7] is None:
            raise ConfigurationInvalid("Validate the current draft before activation.")
        config = Configuration.model_validate_json(row[5])
        hashes, _ = self.verify(config, json.loads(row[7]), qualify=True)
        with self.connect(write=True) as db:
            self._check_draft(db, token)
            revision = self._activate(db, config, hashes, row[3], row[4], row[2])
            self._audit(db, "activate", revision_id=revision.id, draft_id=row[0])
            db.execute("DELETE FROM draft")
            return revision

    def rollback(self, active_id, target_id, description):
        with self.connect() as db:
            target = self._revision(db, target_id)
        config = Configuration.model_validate_json(target[8])
        hashes, _ = self.verify(config, json.loads(target[9]), qualify=True)
        with self.connect(write=True) as db:
            if self._active(db)[0] != active_id or active_id == target_id:
                raise ConfigurationConflict("The active revision changed or is already the requested revision.")
            revision = self._activate(db, config, hashes, description, int(self.clock()), active_id, target_id)
            self._audit(db, "rollback", revision_id=revision.id)
            return revision

    def export(self, revision_id=None):
        with self.connect() as db:
            row = self._revision(db, revision_id) if revision_id else self._active(db)
        return ConfigurationExport(format_version=1, configuration=Configuration.model_validate_json(row[8]),
                                   profile_hashes=json.loads(row[9]))

    def compare(self, token):
        with self.connect() as db:
            draft = self._check_draft(db, token)
            active = self._active(db)
        changes = []

        def walk(path, left, right):
            if len(changes) >= 129 or left == right:
                return
            if isinstance(left, dict) and isinstance(right, dict):
                for key in sorted(left.keys() | right.keys()):
                    walk(f"{path}/{key}", left.get(key), right.get(key))
            else:
                changes.append(Change(path=path, active=left, draft=right))

        walk("", json.loads(active[8]), json.loads(draft[5]))
        return Comparison(changes=changes[:128], truncated=len(changes) > 128)

    def history(self, offset, audit_offset, limit):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM revision ORDER BY rowid DESC LIMIT ? OFFSET ?", (limit + 1, offset)).fetchall()
            events = db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ? OFFSET ?", (limit + 1, audit_offset)).fetchall()
            available = {row[0] for row in db.execute("SELECT digest FROM profile_blob")} if self.profile_management else None
        revisions = [self._info(row) for row in rows[:limit]]
        if available is not None:
            revisions = [revision.model_copy(update={"profiles_available": set(json.loads(row[9]).values()) <= available})
                         for revision, row in zip(revisions, rows)]
        return History(revisions=revisions,
                       audit=[AuditInfo(**dict(zip(AuditInfo.model_fields, row))) for row in events[:limit]],
                       next_offset=offset + limit if len(rows) > limit else None,
                       next_audit_offset=audit_offset + limit if len(events) > limit else None)

    def pin(self):
        with self.connect() as db:
            row = self._active(db)
        config = Configuration.model_validate_json(row[8])
        hashes = json.loads(row[9])
        if export_digest(config, hashes) != row[1]:
            raise ConfigurationUnavailable("Active configuration integrity check failed.")
        _, profiles = self.verify(config, hashes)
        engine = profile_repository.pinned_engine() if self.profile_management else None
        return EstimateInputs(json.dumps(config.ordered_catalogue(), separators=(",", ":"), allow_nan=False),
                              config.pricing, revision_id=row[0], profile_bundle=profiles, profile_engine=engine)
