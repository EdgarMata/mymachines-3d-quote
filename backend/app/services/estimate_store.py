"""Private SQLite snapshots. No customer files, remote delivery or public reads."""

import asyncio
from contextlib import asynccontextmanager, contextmanager
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import stat
import threading
import time
import uuid

from app.services.commercial_schema import migrate_delivery, migrate_leads
from app.services.estimate_inputs import canonical_json, digest


logger = logging.getLogger(__name__)
SCHEMA_VERSION = 3
MAX_PAYLOAD_BYTES = 65536


def unavailable():
    # Never include paths, raw exceptions, uploaded names or bearer tokens.
    logger.warning("Commercial snapshot storage is unavailable.")


class EstimateStore:
    def __init__(self, settings):
        self.settings = settings

    @contextmanager
    def connect(self):
        """Anchor SQLite to a private, no-symlink directory, including parents."""
        path = self.settings.storage_dir
        if path is None or not path.is_absolute():
            raise ValueError("Private storage is not configured.")
        directory = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
        connection = None
        try:
            for index, part in enumerate(path.parts[1:]):
                if part in {".", ".."}:
                    raise ValueError("Invalid storage directory.")
                if index == len(path.parts) - 2:
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=directory)
                    except FileExistsError:
                        pass
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                os.close(directory)
                directory = child
            info = os.fstat(directory)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
                raise ValueError("Storage directory must be private and application-owned.")
            for suffix in ("", "-journal", "-wal", "-shm"):
                name = "estimates.sqlite3" + suffix
                try:
                    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                except FileNotFoundError:
                    if suffix:
                        continue
                    try:
                        descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                             0o600, dir_fd=directory)
                    except FileExistsError:
                        pass  # Another initializer won; validate its entry below.
                    else:
                        os.close(descriptor)
                    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077):
                    raise ValueError("Storage files must be private regular files.")
            connection = sqlite3.connect(f"/proc/self/fd/{directory}/estimates.sqlite3",
                                         timeout=0.1, isolation_level=None)
            if connection.execute("PRAGMA user_version").fetchone()[0] not in {0, 1, 2, SCHEMA_VERSION}:
                raise ValueError("Unsupported commercial schema version.")
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA secure_delete=ON")
            page_size = connection.execute("PRAGMA page_size").fetchone()[0]
            maximum = self.settings.max_database_bytes // page_size
            effective = connection.execute(f"PRAGMA max_page_count={maximum}").fetchone()[0]
            if effective > maximum:
                raise ValueError("Storage exceeds its configured page budget.")
            # Migrations and writers serialize across connections/processes.
            connection.execute("BEGIN IMMEDIATE")
            try:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                        raise ValueError("Unrecognized database.")
                    connection.execute("CREATE TABLE configuration_revisions ("
                                       "id TEXT PRIMARY KEY, private_digest TEXT NOT NULL UNIQUE)")
                    connection.execute("CREATE TABLE estimate_snapshots ("
                                       "reference TEXT PRIMARY KEY, token_hash TEXT NOT NULL,"
                                       "created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,"
                                       "configuration_revision TEXT NOT NULL REFERENCES configuration_revisions(id),"
                                       "payload TEXT NOT NULL)")
                    connection.execute("CREATE INDEX snapshot_expiration ON estimate_snapshots(expires_at)")
                    connection.execute("CREATE INDEX snapshot_revision ON estimate_snapshots(configuration_revision)")
                    connection.execute("PRAGMA user_version=1")
                    version = 1
                if version == 1:
                    migrate_leads(connection)
                    connection.execute("PRAGMA user_version=2")
                    version = 2
                if version == 2:
                    migrate_delivery(connection)
                    connection.execute("PRAGMA user_version=3")
                    version = 3
                if version != SCHEMA_VERSION:
                    raise ValueError("Unsupported commercial schema version.")
                connection.execute("COMMIT")
            except BaseException:
                connection.rollback()
                raise
            yield connection
        finally:
            if connection is not None:
                connection.close()
            os.close(directory)

    def _expire(self, connection, now):
        batch = self.settings.cleanup_batch_size
        # Pin source evidence through delivery and manual review. A failed
        # delivery can be replayed, so it remains unresolved until it succeeds.
        for table, key in (("manufacturing_files", "request_id"), ("lead_requests", "id")):
            # Email uses the authoritative metadata only. It never needs a retained STL.
            pending_targets = "event.target='odoo'"
            if table == "lead_requests":
                pending_targets += (
                    " OR (event.target IN ('email','email_internal') AND event.prepared_payload IS NOT NULL)"
                )
            connection.execute(
                f"DELETE FROM {table} WHERE {key} IN (SELECT source.{key} FROM {table} source "
                "WHERE source.expires_at <= ? AND NOT EXISTS (SELECT 1 FROM delivery_events event "
                f"WHERE event.request_id=source.{key} AND event.status!='delivered' AND ({pending_targets})) "
                "ORDER BY source.expires_at LIMIT ?)",
                (now, batch),
            )
        removed = connection.execute(
            "DELETE FROM estimate_snapshots WHERE reference IN (SELECT reference FROM estimate_snapshots "
            "WHERE expires_at <= ? ORDER BY expires_at LIMIT ?)", (now, batch),
        ).rowcount
        connection.execute(
            "DELETE FROM configuration_revisions WHERE id IN (SELECT id FROM configuration_revisions "
            "WHERE NOT EXISTS (SELECT 1 FROM estimate_snapshots WHERE configuration_revision=configuration_revisions.id) "
            "AND NOT EXISTS (SELECT 1 FROM lead_requests WHERE configuration_revision=configuration_revisions.id) LIMIT ?)",
            (batch,),
        )
        return removed

    def cleanup(self, now=None):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                removed = self._expire(connection, int(time.time()) if now is None else now)
                connection.execute("COMMIT")
                return removed
            except BaseException:
                connection.rollback()
                raise

    def save(self, result, contents, inputs, now=None):
        from app.api_models import SuccessfulEstimate

        now = int(time.time()) if now is None else now
        expires = now + self.settings.retention_seconds
        # Explicit projection: no raw slicer dictionaries or arbitrary future fields.
        estimate = SuccessfulEstimate.model_validate(result).model_dump(mode="json", exclude={"filename", "commercial"})
        payload = {
            "schema_version": 1,
            "original_stl": {"sha256": digest(contents), "size_bytes": len(contents)},
            "estimate": estimate,
            "currency": inputs.commercial.currency,
            "provenance": inputs.provenance(),
        }
        encoded = canonical_json(payload)
        if len(encoded.encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError("Snapshot exceeds its payload budget.")
        private_digest = digest(canonical_json(inputs.commercial.model_dump(mode="json")).encode())
        reference, token = uuid.uuid4().hex, secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._expire(connection, now)
                if connection.execute("SELECT COUNT(*) FROM estimate_snapshots").fetchone()[0] >= self.settings.max_snapshots:
                    raise ValueError("Snapshot capacity reached.")
                connection.execute("INSERT OR IGNORE INTO configuration_revisions VALUES (?, ?)",
                                   (uuid.uuid4().hex, private_digest))
                revision = connection.execute("SELECT id FROM configuration_revisions WHERE private_digest=?",
                                              (private_digest,)).fetchone()[0]
                connection.execute("INSERT INTO estimate_snapshots VALUES (?, ?, ?, ?, ?, ?)",
                                   (reference, token_hash, now, expires, revision, encoded))
                connection.execute("COMMIT")
            except BaseException:
                connection.rollback()
                raise
        return {"estimate_reference": reference, "authorization_token": token, "expires_at": expires}

    def authorize(self, reference, token, now=None):
        """Internal future-action primitive; reference alone never authorizes access."""
        if not isinstance(token, str) or len(token) != 43:
            return None
        now = int(time.time()) if now is None else now
        with self.connect() as connection:
            row = connection.execute(
                "SELECT token_hash, expires_at, payload, configuration_revision FROM estimate_snapshots WHERE reference=?",
                (reference,),
            ).fetchone()
        candidate = hashlib.sha256(token.encode()).hexdigest()
        expected = row[0] if row else "0" * 64
        if not hmac.compare_digest(candidate, expected) or row is None or row[1] <= now:
            return None
        return {**json.loads(row[2]), "commercial_configuration_revision": row[3]}


@asynccontextmanager
async def snapshot_cleanup_lifecycle(settings):
    if not settings.lead_capture:
        yield
        return
    store = EstimateStore(settings)
    stop = threading.Event()

    def sweep():
        try:
            store.cleanup()
        except Exception:
            unavailable()

    def run():
        while not stop.wait(settings.cleanup_interval_seconds):
            sweep()

    await asyncio.to_thread(sweep)
    thread = threading.Thread(target=run, name="snapshot-cleanup", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        await asyncio.to_thread(thread.join)
