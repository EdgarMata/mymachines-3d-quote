# Commercial foundation and estimate snapshots — MM-010B.1

MM-010B.2 extends this foundation with a schema-2 migration and local-only
commercial requests. See [Commercial requests](COMMERCIAL_REQUESTS.md) for current
forms, private manufacturing BLOBs, privacy, limits and the hard production gate.

## Scope and isolation

Free anonymous estimates remain available without registration. The community
tool and MyMachines lead generation share the quotation engine. Approved future
actions are **Email Me This Estimate** and **Request a Manufacturing Quote**.
Odoo 18 Community is the CRM, reached directly by a dedicated commercial worker
and a small `my_3d_quote` module in later milestones. n8n is optional.

MM-010B.1 implemented configuration and local snapshots. MM-010B.2 adds optional
local preview forms, contacts and durable held events. The MM-010C.1 CRM addon
is a separate destination. The [private Odoo worker](COMMERCIAL_DELIVERY.md)
delivers from the source outbox only when explicitly enabled.
[Transactional email](TRANSACTIONAL_EMAIL.md) is deployed privately with
sending disabled. Public snapshot retrieval and administrator editing remain
pending. See [Commercial analytics](COMMERCIAL_ANALYTICS.md) for the synthetic
measurement preview.

All switches are strict true/false environment settings, loaded once at startup:

| Setting | Default | Current behavior |
| --- | --- | --- |
| `COMMERCIAL_LEAD_CAPTURE_ENABLED` | `false` | Save successful estimate metadata, never model files |
| `COMMERCIAL_ODOO_ENABLED` | `false` | Enables delivery in the separate worker when provisioned privately |
| `COMMERCIAL_EMAIL_ENABLED` | `false` | Transactional email delivery in the private worker when separately authorized |
| `COMMERCIAL_ANALYTICS_ENABLED` | `false` | Opt-in first-party counts in the synthetic development preview |
| `COMMERCIAL_CAMPAIGN_ATTRIBUTION_ENABLED` | `false` | Independent opt-in using a bounded campaign catalog in development |

`GET /commercial/options` (through Nginx: `/api/commercial/options`) exposes only
`email_estimate`, `manufacturing_quote`, `analytics`, `campaign_attribution`, all
false by default and always false in production. B.2 adds opt-in local preview
capabilities and a versioned privacy notice; provider switches alone do not enable actions. It exposes no private
settings, connectivity/health details or filesystem paths. The existing generic
Nginx API budgets cover it; no proxy or ingress-limit change is needed.

## Private storage and limits

Lead capture requires `COMMERCIAL_STORAGE_DIR`, an explicit absolute path outside
the project/application roots and Nginx document root. There is no implicit
persistent directory. Invalid configuration prevents startup; inaccessible,
locked, full, corrupt or incompatible runtime storage does not prevent estimates.
Existing private directories must be application-owned with no group/other
permissions. Only the final directory may be created automatically (0700); its
parent must already exist. Symlinks in every directory component, database or
sidecar entry, and multiply linked database files are rejected. SQLite files are
0600. These checks assume trusted administrators and no hostile same-UID process.

Use a private local Linux filesystem and, when explicitly deploying this feature,
a backend-only persistent directory bind mount or volume outside the checkout and
build context. Provision it for the actual backend UID. Never mount it in the
frontend. No Compose mount or production configuration is added automatically in
this milestone. Without a persistent mount, container recreation loses snapshots.
Do not use network filesystems or share an Odoo database/directory.

| Setting | Default | Meaning |
| --- | ---: | --- |
| `COMMERCIAL_RETENTION_SECONDS` | 86400 | Anonymous snapshot/token lifetime, 24 hours |
| `COMMERCIAL_MAX_SNAPSHOTS` | 10000 | Maximum retained rows; do not evict live rows to admit new ones |
| `COMMERCIAL_MAX_DATABASE_BYTES` | 536870912 | SQLite main-database page budget, 512 MiB |
| `COMMERCIAL_MAX_MANUFACTURING_BYTES` | 268435456 | Aggregate retained STL payload budget, 256 MiB |
| `COMMERCIAL_MANUFACTURING_RETENTION_SECONDS` | 7776000 | Manufacturing file retention, 90 days |
| `COMMERCIAL_CLEANUP_BATCH_SIZE` | 100 | Maximum expired rows deleted per transaction |
| `COMMERCIAL_CLEANUP_INTERVAL_SECONDS` | 300 | Periodic sweep interval |

Limits require positive ASCII integers of at most twelve digits. The database
budget must be at least 131072 bytes to accommodate schema/index overhead. A
snapshot payload is independently capped at 65536 UTF-8 bytes: stored data is a
small structured summary, not arbitrary slicer output. SQLite waits at most
100ms for each busy lock; transactions and connections are short-lived. There is
no automatic write retry and no SQLite connection shared between threads.

MM-011F raises the application and optional overlay defaults to support the
50 MiB individual upload. Explicit limits from existing installations keep
their configured values. A capacity incompatible with the maximum upload
blocks manufacturing capture without blocking anonymous quotation. The
page budget covers only the SQLite main file. Production volume, journal and
rollback headroom require separate qualification.
[Storage and security administration](STORAGE_AND_SECURITY_ADMINISTRATION.md)

`BEGIN IMMEDIATE` serializes schema migration and writes across processes.
Schema version 0 migrates an empty database through versions 1, 2 and 3 via
`PRAGMA user_version`; unknown/newer versions and unrecognized existing tables
are rejected without attempting downgrade. The version is rechecked under the
write lock. Future migrations must be explicit, sequential and tested.

The main-file page budget is rounded down to whole SQLite pages and configured
on every connection. Inserts, revision creation and admission counts are atomic;
failed inserts roll back. Reducing the budget below the allocated database size
disables snapshot access until operator correction. Deleted pages are reused;
no full VACUUM is run on the request path. Rollback journals, backups, unrelated
files and filesystem overhead are outside this main-file budget: **this is not
a hard filesystem quota**. Keep the existing temporary-storage limits separate.

## Data schema and provenance

`estimate_snapshots` contains:

- random UUID4 reference, SHA-256 authorization-token hash;
- creation/expiration timestamps as UTC Unix seconds;
- foreign key to an opaque commercial configuration revision;
- versioned JSON payload: original STL SHA-256/size, quantity, material, quality,
  machine selection, geometry, orientation, dimensions, public slicing statistics,
  authoritative selling price and currency;
- application version/source-tree digest; slicer build provenance; technical
  catalogue digest and exact printer/process/source-filament profile digests.

`configuration_revisions` maps an opaque UUID to a private canonical configuration
digest. It contains no cost values. The same validated commercial configuration
reuses its revision across requests/restarts while that revision is retained;
changed values receive a different revision. Unreferenced revisions are removed
in bounded batches. This is snapshot provenance, not a settings-history archive.

The catalogue is fixed once per enabled estimate, preserving insertion order
because it affects existing machine ordering. All services use independent
decoded copies of those same bytes. Costs use the same validated cached object
through slicing and pricing. Selected profiles are read into per-operation
workspace copies and those actual bytes are fingerprinted. The private runtime
filament copy still overrides only the material cost, preserving Orca rounding.
Its hash is internal, never public. Profile edits during slicing cannot replace
the workspace copies; a profile bundle is not claimed to be atomically published.

The image records its pinned OrcaSlicer build version/architecture. Older images
without the marker, or custom ORCA_COMMAND invocations, explicitly have unknown
build provenance rather than an invented version. The marker is build metadata,
not runtime binary attestation. Application provenance uses the API version and
a process-cached Python source-tree digest; source edits require a new process.

Only successful `estimated` results are persisted, after pricing and normal STL
workspace cleanup, inside the existing admitted processing worker. Review,
invalid, failed and oversized-model results receive no snapshot. Stored results
are projected through explicit public result models, excluding filename and
commercial metadata; raw slicer dictionaries, costs, logs, G-code and STL bytes
are never stored. No client-supplied result or price is accepted.

## Authorization and public contract

The previous `/estimate` fields and pricing behavior remain. With capture off,
or any capture/storage failure, the optional `commercial` field is absent. After
a successful commit it contains only `estimate_reference`, `authorization_token`
and `expires_at`. The bearer token uses 32 random bytes (256 bits), is distinct
from the UUID and is returned once in the response body. The response carries
`Cache-Control: no-store`; it is never placed in a URL or application log.

Only its SHA-256 hash is stored; an internal authorization primitive compares
hashes in constant time and rejects expired tokens even before deletion. A
reference alone, another estimate's token or an expired token never authorizes
access. B.2 action endpoints consume this authorization only in the gated local preview. Future actions must use
an authorization header, recheck expiry, use this stored result and add their
own idempotency, privacy and abuse controls. Do not retain tokens in analytics,
URLs, shared logs or long-lived browser storage.

Snapshot failures produce one generic warning without paths, filenames, tokens,
configuration values or exception text. The estimate still succeeds with its
original price and machine selection. No remote integration is contacted. A
committed snapshot whose response is lost may remain unused until expiration.

## Expiration and application lifecycle

One startup sweep runs off the event loop, followed by one periodic cleanup
thread per application lifespan. Shutdown signals and joins it. Each successful
save also removes at most one expired batch before checking capacity. Cleanup
removes expired snapshots, B.2 requests/files and unreferenced revisions, never application temporary
workspaces or arbitrary files. Failed sweeps log generically and later sweeps
continue. Disabled capture neither opens storage nor starts cleanup; disabling it
does not purge an existing database.

Expiration invalidates authorization exactly at its timestamp. Physical deletion
can be later: batch backlogs, downtime, disabled capture, failed permissions,
locks and I/O can delay it beyond 24 hours plus the next sweep. SQLite
secure_delete overwrites deleted record content in database pages; it is **not
physical secure erasure** and does not erase filesystem snapshots/backups.
Existing immediate STL/G-code deletion and MM-004 orphan recovery are unchanged.

## Subsequent milestones and MM-011

B.2 provides local request/contact forms and durable held events. MM-010C.1
provides the [Odoo CRM destination addon](ODOO_INTEGRATION.md). Next: approved
production privacy/ownership controls, private Odoo worker activation and email
delivery. The delivery worker uses the direct Odoo contract.
MM-011 is mandatory before public launch: authenticated settings, validated
immutable pricing/catalogue/profile revisions, audit, import/export without
secrets, rollback and atomic activation with each active estimate pinned to one
revision. This milestone prepares startup-only validated switches and operation
input pinning; it does not implement editing, reload, secret storage or the full
settings-revision history. Keep credentials outside snapshots and public APIs.
