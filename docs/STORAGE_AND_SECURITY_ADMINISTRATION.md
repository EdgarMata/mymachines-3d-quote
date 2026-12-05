# Storage, security and audit administration

The Storage and Security pages require an administrator session. Their JSON
endpoints are `GET /api/admin/storage`, `GET /api/admin/security` and
`GET /api/admin/security/audit`. Responses use `Cache-Control: no-store`.
The pages present bounded measurements and leave the underlying stores in
place. The development indicator identifies preview data.

## Storage accounting

- The authentication, configuration, commercial and analytics inventories use
  read-only SQLite access and fixed private database names. Missing files stay
  missing. A store can be disabled or unavailable. Reports have short lock waits
  and query deadlines, with at most two simultaneous operational reports per API
  process.
- Main-file size is the observed file size. Allocated and reusable pages come
  from SQLite. The page budget is a configured allowance for the SQLite main
  database, rounded down to whole pages on the writer. Rollback journal, WAL
  and shared-memory file sizes are separate observations. File observations
  and SQLite page observations can differ during a write.
- Manufacturing STL bytes are already included in the commercial database.
  Immutable profile contents are already included in the managed configuration
  database. Logical payload totals report those subsets separately. Add only
  independent stores when estimating disk needs.
- Filesystem availability uses the application-visible space of the containing
  directory and is reported once per visible filesystem device as a filesystem
  view. Provision entire private database directories on local Linux storage
  so that SQLite sidecars and the database use the intended filesystem. The
  container cannot identify physical disks or storage pools from mount or
  device identifiers. In the local preview layout, allocating 32 MiB inside a
  Docker volume reduced both the ext4 volume and the overlay workspace readings
  by exactly 32 MiB. Both readings returned to their original values when the
  allocation was released. The underlying available space was shared. The panel
  shows individual observations and leaves combined capacity unspecified.
- Temporary processing reports the first 128 directory entries per application
  bucket. A partial count is labelled. Workspace counts include active and
  abandoned entries, and filesystem bytes remain unknown for the individual
  workspaces because reporting does not traverse their contents. Paths, entry
  names, devices, stored model identities and customer records stay private.

## Supported manufacturing capacity

| Setting | Application default |
| --- | ---: |
| Maximum STL upload | 50 MiB |
| Manufacturing payload budget | 256 MiB |
| Commercial SQLite main-file budget | 512 MiB |
| Manufacturing retention | 90 days |

The 256 MiB payload limit can accommodate several maximum-size files. The
512 MiB main-file budget leaves room for overflow pages, snapshot and request
metadata, indexes, receipts and other commercial records. The row, main-file
and payload limits are enforced independently. Concurrent activity and
retained evidence can exhaust one limit before the others. Size the private
filesystem for the allocated databases, temporary SQLite journals, processing
scratch space and verified recovery copies. A 512 MiB file budget alone is
insufficient to reserve that filesystem space.

Manufacturing requires a payload budget at least as large as the configured
maximum upload. The main-file budget must fit that same upload plus a
conservative allowance of 1/32 of its size and 256 KiB for overflow pages and
request metadata. A legacy installation that uses smaller values keeps the
operator's limits. Its development manufacturing option is disabled and new
manufacturing submissions are rejected, while anonymous estimates and eligible
email request capture stay independent. The SQLite transaction remains the
authority for the actual insert and rolls back a full-database write. The
production gates continue to apply regardless of capacity.

The existing capture design spools larger multipart files and reads the bounded
STL into memory before passing the BLOB to SQLite in one transaction. Heavy
request admission limits simultaneous processing per API instance. The worker
checks for file presence and delivers commercial metadata without reading the
whole STL into memory. In the local 50 MiB upload, capture and rollback test,
the shared test client and API process peaked at approximately 479 MiB RSS,
up from 73 MiB after imports. Sampling observed a 50 MiB unlinked multipart
temporary file, a commercial main-file peak of about 62 MiB during the rejected
write under the 64 MiB limit, and about 66 KiB of rollback journal. The test
uses synthetic geometry and a stubbed slice and includes client request copies.
Production qualification still requires API and slicer memory, temporary
storage, journal growth, contention and recovery measurements under
representative concurrency on the intended deployment volume.

Page usage indicators use allocated pages minus reusable pages. The panel
signals approaching capacity at 90 percent and separately reports a main-file
allocation beyond the configured budget. Manufacturing payload, retained
revisions, immutable audit records, profile bytes, profile versions and profile
qualifications have their own limits and readings. The manufacturing compatibility
warning remains visible even when the stores have little retained data.

## Retention and cleanup

The scheduled commercial sweeps reuse the same eligibility predicates as the
inventory. Pending Odoo delivery or review can retain the STL and request.
Admitted unresolved email can retain the frozen request metadata. An email
alone does not extend STL retention. Expired estimate snapshots are separately
eligible for cleanup. The report counts eligible records at read time and
shares coarse, process-local sweep evidence. A failed or incomplete sweep is
reported without raw exception text. The existing temporary recovery honours
workspace leases, so active jobs are protected even when a workspace is old.
Each sweep inspects up to 128 entries per temporary bucket and the periodic
cleaner resumes a partial scan on its next pass. Removing one eligible
workspace can still involve its contents. Temporary and commercial diagnostics
describe the current API process.

The panel has no manual cleanup, compaction or file deletion endpoint. Automatic
cleanup operates within the effective retention policy. The private analytics
CLI provides its existing bounded prune. Neither logical deletion nor reusable
SQLite pages establishes secure physical erasure, freed filesystem space or
deletion from old backups.

For exceptional deletion or reclamation, obtain separate approval, identify
the affected retained data and preserve unresolved deliveries and historical
provenance. Quiesce relevant writers and workers and create and verify a
consistent private backup. Compare the allocated main file, live payload and
headroom against the proposed budget. Let approved expiry and bounded cleanup
remove eligible records. Recheck live and allocated pages. If the file still
exceeds the proposed budget, retain the previous budget until private offline
reclamation has been planned and rehearsed against a restored copy. Validate
schema versions, retained records, receipt reconciliation and rollback before
resuming service. Keep referenced profiles and immutable history in place.
Public erasure and consent withdrawal require their own release qualification.

## Preferences and deployment

The shared draft accepts optional storage preferences for estimate and
manufacturing retention, the commercial page budget, the manufacturing
payload budget and temporary workspace retention and sweep interval. The
Analytics page continues to own analytics limits. Portable configuration uses
whole seconds and bytes and omits credentials and private paths. Displays and
inputs use days, hours, MiB and GiB where exact, with smaller units available.
Revisions preserve proposal and comparison history. Approval of a revision
does not change startup settings or existing expiry timestamps.

| Storage preference | Deployment variable |
| --- | --- |
| Anonymous estimate retention | `COMMERCIAL_RETENTION_SECONDS` |
| Manufacturing file retention | `COMMERCIAL_MANUFACTURING_RETENTION_SECONDS` |
| Manufacturing payload budget | `COMMERCIAL_MAX_MANUFACTURING_BYTES` |
| Commercial database budget | `COMMERCIAL_MAX_DATABASE_BYTES` |
| Abandoned workspace retention | `TEMP_FILE_RETENTION_SECONDS` |
| Workspace recovery interval | `TEMP_CLEANUP_INTERVAL_SECONDS` |

During an explicitly approved coordinated deployment, compare proposed
limits with current allocations, retained payloads and available space. Verify
that the request lifetime covers the estimate and manufacturing lifetimes.
Apply the same reviewed commercial settings to the API and worker, including
the estimate, request and manufacturing retentions and the commercial and
manufacturing budgets. Verify the API-only temporary settings separately.
Review the optional Compose overlay defaults before deployment. An explicitly
configured value continues to override each default. Apply analytics settings
through their separate coordinated procedure. Verify both processes after a
controlled restart and restore their prior settings together if verification
fails. The panel does not edit deployment files or restart processes.

## Security, sessions and audit

Security shows effective backend session lifetime, aggregate active and
expired session counts, cookie policy, Origin and CSRF enforcement, login
throttling, upload and body limits, triangle and quantity limits, processing
admission and slicer timeout. The proxy chain, external HTTPS, ingress limits,
private access and backup restoration require separate qualification. The
application reports these prerequisites as unverified. It does not expose
session identifiers, verifiers, CSRF values, credentials, proxy addresses or
storage paths.

The single operator and its existing private provisioning and emergency
revocation commands remain authoritative. The panel shows aggregate session
counts only. Per-session identification and in-browser revocation are deferred
until a bounded, private security audit lifecycle is designed.

Security paginates existing immutable configuration audit rows. It shows
allowlisted operations and generic attribution for administrator sessions or
private operators. Attributions describe the channel, so they do not prove an
individual identity. Draft tokens, customer information and configuration values
are excluded. No duplicate audit database is created. The existing audit
capacity is 1,024 retained rows. Reaching capacity rejects new audited changes
atomically. Records are not rotated, truncated or replaced to admit new
entries. The existing insert-or-replace protections continue to apply.

When revisions or audit usage approaches its limit, pause non-essential draft,
profile and configuration operations. Check both row limits and SQLite page
headroom before scheduling maintenance. Reserve room for activation and
rollback, including their audit entries. Preserve the entire current database
and profile library in a verified private backup. A projected shortfall requires
an approved capacity or archival design. At exhaustion, ordinary audited
mutations, including an audited rollback when it needs another row, can fail.
Use the approved whole-store recovery procedure with compatible images, while
retaining recovery copies of the current immutable records. Never manually
truncate, replace or remove revisions or audit entries to free capacity.

## Recovery and activation

Inventory availability is not evidence of a valid backup or restoration. Keep
consistent private recovery points, verify restores without exposing real
customer data, and rehearse application and worker recovery, SQLite contention
and representative processing load before approval. Keep the existing release
gates for privacy and analytics, commercial forms, email verification, relay
privacy and rejection, dependencies, licensing, printing, prices and VAT. Plan
Odoo key rotation before its 2026-12-16 expiry through the private operator
procedure. See the [roadmap](ROADMAP.md).

## Prerequisites for consolidated private deployment

- Confirm persistent, private API and worker volumes with the correct runtime
  ownership and free space for SQLite journals, temporary workspace files
  and recovery copies. Qualify capacity, contention and restart recovery on
  representative storage before approving a rollout.
- Provision the single administrator through the private operator command.
  Verify private access, HTTPS, the Secure session cookie and the trusted
  proxy chain and ingress limits from the intended client path.
- Bootstrap managed configuration from the approved effective private
  inputs. Verify quotation parity and keep the original configuration
  available for recovery. Initialize the immutable profile library with the
  pinned slicer and validate its migration and exact profile compatibility.
- Coordinate the API and worker settings and preserve the installation
  bindings and delivery policy. Compare CRM and email receipts and held
  events before and after the rollout. Keep existing outbox states and
  evidence for reconciliation under their original bindings.
- Rehearse a consistent private backup and restore, including the operator,
  configuration and profile stores, commercial and analytics data and any
  required destination-side recovery point. Define rollback to compatible
  image versions and settings. If a binary cannot read the upgraded schema,
  use the rehearsed recovery point and preserve records added after it for
  reconciliation. Obtain deployment approval before applying the procedure.

These are qualification prerequisites. Compact reporting, additional
administrator identities and live worker telemetry remain separate usability
or security enhancements. The Odoo API key rotation before 2026-12-16 remains
a separate private operational requirement.
