"""Private SQLite snapshots. No customer files, remote delivery or public reads."""

import asyncio
from contextlib import asynccontextmanager, contextmanager
import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
import uuid

from app.services.commercial_schema import migrate_delivery, migrate_leads
from app.services.estimate_inputs import canonical_json, digest
from app.services.private_sqlite import begin_immediate, bound_report_queries, private_sqlite, retry_busy_before_transaction


logger = logging.getLogger(__name__)
SCHEMA_VERSION = 3
DATABASE = "estimates.sqlite3"
MAX_PAYLOAD_BYTES = 65536
last_snapshot_cleanup = None


def expired_source_filter(table):
    # Email requires the frozen request metadata, but never a retained STL.
    pending_targets = "event.target='odoo'"
    key = "request_id" if table == "manufacturing_files" else "id"
    if table == "lead_requests":
        pending_targets += " OR (event.target IN ('email','email_internal') AND event.prepared_payload IS NOT NULL)"
    return ("source.expires_at <= ? AND NOT EXISTS (SELECT 1 FROM delivery_events event "
            f"WHERE event.request_id=source.{key} AND event.status!='delivered' AND ({pending_targets}))")


def unavailable():
    # Never include paths, raw exceptions, uploaded names or bearer tokens.
    logger.warning("Commercial snapshot storage is unavailable.")


class EstimateStore:
    def __init__(self, settings):
        self.settings = settings

    @contextmanager
    def connect(self, *, readonly=False):
        timeout = 0.025 if readonly else 0.1
        with private_sqlite(self.settings.storage_dir, DATABASE, readonly=readonly, timeout=timeout) as connection:
            if readonly:
                bound_report_queries(connection)
                if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                    raise ValueError("Unsupported commercial schema version.")
                yield connection
                return
            version = retry_busy_before_transaction(connection, lambda: self._configure_connection(connection))
            if version != SCHEMA_VERSION:
                self._migrate(connection)
            yield connection

    def _configure_connection(self, connection):
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in {0, 1, 2, SCHEMA_VERSION}:
            raise ValueError("Unsupported commercial schema version.")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA secure_delete=ON")
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        maximum = self.settings.max_database_bytes // page_size
        effective = connection.execute(f"PRAGMA max_page_count={maximum}").fetchone()[0]
        if effective > maximum:
            raise ValueError("Storage exceeds its configured page budget.")
        return version

    @staticmethod
    def _migrate(connection):
        # A concurrent initializer may have completed while we waited.
        begin_immediate(connection)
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

    def _expire(self, connection, now):
        batch = self.settings.cleanup_batch_size
        # Pin source evidence through delivery and manual review. A failed
        # delivery can be replayed, so it remains unresolved until it succeeds.
        for table, key in (("manufacturing_files", "request_id"), ("lead_requests", "id")):
            connection.execute(
                f"DELETE FROM {table} WHERE {key} IN (SELECT source.{key} FROM {table} source "
                f"WHERE {expired_source_filter(table)} ORDER BY source.expires_at LIMIT ?)",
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

    def save(self, result, contents, inputs, now=None, *, campaign=None):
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
        if campaign:
            payload["preview_campaign"] = campaign
        encoded = canonical_json(payload)
        if len(encoded.encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError("Snapshot exceeds its payload budget.")
        private_digest = digest(canonical_json(inputs.commercial.model_dump(mode="json")).encode())
        if inputs.revision_id:
            private_digest = digest(f"managed:{inputs.revision_id}:{private_digest}".encode())
        reference, token = uuid.uuid4().hex, secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._expire(connection, now)
                if connection.execute("SELECT COUNT(*) FROM estimate_snapshots").fetchone()[0] >= self.settings.max_snapshots:
                    raise ValueError("Snapshot capacity reached.")
                connection.execute("INSERT OR IGNORE INTO configuration_revisions VALUES (?, ?)",
                                   (inputs.revision_id or uuid.uuid4().hex, private_digest))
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
        global last_snapshot_cleanup
        try:
            removed = store.cleanup()
        except Exception:
            last_snapshot_cleanup = {"at": int(time.time()), "status": "failed", "removed_snapshots": None}
            unavailable()
        else:
            last_snapshot_cleanup = {"at": int(time.time()), "status": "completed", "removed_snapshots": removed}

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
