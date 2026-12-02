"""Transactional migrations shared by the API and the delivery process."""


def migrate_leads(connection):
    connection.execute("CREATE TABLE lead_requests ("
                       "id TEXT PRIMARY KEY, estimate_reference TEXT NOT NULL, kind TEXT NOT NULL,"
                       "email_identity TEXT NOT NULL, idempotency_hash TEXT NOT NULL, fingerprint TEXT NOT NULL,"
                       "created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,"
                       "configuration_revision TEXT NOT NULL REFERENCES configuration_revisions(id),"
                       "promotes_request_id TEXT, contact_json TEXT NOT NULL, snapshot_json TEXT NOT NULL,"
                       "UNIQUE(estimate_reference, idempotency_hash), UNIQUE(estimate_reference, kind, email_identity))")
    connection.execute("CREATE INDEX lead_expiration ON lead_requests(expires_at)")
    connection.execute("CREATE INDEX lead_revision ON lead_requests(configuration_revision)")
    connection.execute("CREATE TABLE request_idempotency (estimate_reference TEXT NOT NULL, key_hash TEXT NOT NULL,"
                       "request_id TEXT NOT NULL REFERENCES lead_requests(id) ON DELETE CASCADE,"
                       "fingerprint TEXT NOT NULL, PRIMARY KEY(estimate_reference,key_hash))")
    connection.execute("CREATE TABLE delivery_events (id TEXT PRIMARY KEY, request_id TEXT NOT NULL "
                       "REFERENCES lead_requests(id) ON DELETE CASCADE, target TEXT NOT NULL, "
                       "status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, "
                       "UNIQUE(request_id, target))")
    connection.execute("CREATE TABLE manufacturing_files (request_id TEXT PRIMARY KEY REFERENCES lead_requests(id) "
                       "ON DELETE CASCADE, sha256 TEXT NOT NULL, size_bytes INTEGER NOT NULL, "
                       "expires_at INTEGER NOT NULL, contents BLOB NOT NULL)")
    connection.execute("CREATE INDEX file_expiration ON manufacturing_files(expires_at)")


def migrate_delivery(connection):
    columns = (
        "prepared_payload TEXT", "destination TEXT", "lease_token TEXT", "lease_until REAL",
        "next_attempt_at REAL NOT NULL DEFAULT 0", "retry_start_attempt INTEGER NOT NULL DEFAULT 0",
        "receipt TEXT", "failure_code TEXT", "updated_at REAL",
    )
    for column in columns:
        connection.execute(f"ALTER TABLE delivery_events ADD COLUMN {column}")
    connection.execute(
        "CREATE INDEX delivery_ready ON delivery_events(target,status,next_attempt_at,lease_until,id)"
    )
    connection.execute(
        "CREATE TRIGGER delivery_payload_immutable BEFORE UPDATE OF prepared_payload,destination ON delivery_events "
        "WHEN OLD.prepared_payload IS NOT NULL AND "
        "(NEW.prepared_payload IS NOT OLD.prepared_payload OR NEW.destination IS NOT OLD.destination) "
        "BEGIN SELECT RAISE(ABORT,'Prepared commercial delivery is immutable'); END"
    )
