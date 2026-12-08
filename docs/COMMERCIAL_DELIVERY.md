# Private Odoo delivery worker — MM-010C.2

The `commercial-delivery` Compose service shares the existing private SQLite
store with the quote backend. Its separate Python process and small standard
library image handle Odoo RPC independently of FastAPI, slicing and Nginx.
The Compose overlay is opt-in. In run mode the worker exits before opening
storage or reading the Odoo secret when both delivery switches are disabled.
CRM and email have separate worker switches. Email scheduling also requires
the bound policy and explicit admission of each event. The overlay keeps
commercial request forms disabled and leaves the quotation endpoints available.
[Transactional email](TRANSACTIONAL_EMAIL.md)

## SQLite schema and states

Startup migrates schema 1 or 2 to schema 3 in the same versioned transaction
and preserves existing estimates, requests, files and event identities. Schema 3
adds the prepared payload, destination fingerprint, lease token and
expiry, next attempt time, replay counter baseline, receipt, failure code and
update time to `delivery_events`, plus a scheduling index. A SQLite trigger
keeps the prepared payload and destination immutable. Back up the private
store and stop older binaries before upgrading. An older binary rejects schema
3. To roll back across the migration, coordinate restoration of the pre-upgrade
backup with any destination receipts and prevent duplicate deliveries.

| State | Meaning and transitions |
| --- | --- |
| `awaiting_integration` | Historical held event. Eligible when an authorized worker starts. |
| `leased` | A short SQLite write transaction selects one due Odoo event and commits its lease, incremented attempt count and prepared payload together. Concurrent workers coordinate through SQLite. Expired claims can be acquired by another worker. |
| `retry` | A transient failure schedules a future claim using capped exponential backoff with jitter between half and all of the current delay ceiling. |
| `delivered` | A valid `processed` or `already_processed` reply identifies the exact source request and includes a positive CRM ID and valid CRM type. The validated receipt and state commit together. |
| `permanent_failure` | Known validation or authorization failure. Requires operator review. |
| `manual_review` | Conflict, unavailable CRM record, destination mismatch, invalid stored source, or exhausted attempts. Requires operator review. |

Network calls occur after the claim commits. Recording the result requires
the same unexpired lease token. A stale worker's reply cannot overwrite a
newer claim. Each subsequent attempt begins with `get_request_status`
using `lead_requests.id`. A validated receipt completes delivery. A scoped
`not_found` allows resubmission of the same prepared payload while attempts
remain. A conflict or `needs_review` stops automatic sends. After the last
uncertain attempt or a crash on the last eligible send, the worker can take
one additional lookup-only lease. A reconciliation miss at this point goes
to manual review. A terminated process leaves any active lease for expiry.
The Odoo addon supplies destination idempotency across ambiguous network outcomes.
See [Odoo RPC contract](ODOO_INTEGRATION.md).

The worker projects fields from the authoritative SQLite request and snapshot.
It freezes the request identity, contact evidence, attribution, estimate price,
revision and technical provenance before the first call. New manufacturing
requests retain the sanitized original STL basename. The worker includes the request ID as the opaque
manufacturing file reference only when a still-authorized retained file exists at
preparation. That choice and the prepared payload survive restarts and replays.
Pricing secrets, authorization tokens, paths and raw client input stay out of RPC
traffic. The worker verifies the saved STL's SHA-256 and length before sending it
through the private Odoo RPC in bounded, resumable chunks. The final delivery
creates a standard attachment on the CRM opportunity. Files retained before
filename capture use `model.stl` when their original basename is unavailable.

Expiry skips requests and manufacturing files connected to unresolved Odoo
events, including awaiting, retrying, leased and review states. The anonymous
snapshot can still expire because the commercial request holds its authoritative
copy. Once its Odoo event is delivered, normal bounded cleanup can delete
expired manufacturing files. Admitted unresolved email events can still keep
the request, which contains the evidence used for email delivery. Cleanup of
that request also removes dependent events and receipts. The backend runs
bounded cleanup when snapshot capture is enabled. Monitor review queues,
capacity and disk space, and approve a privacy and disposition policy before
private use. Full storage blocks new captures or preparations until space or
approved capacity becomes available.
The worker uses wall-clock timestamps for leases and retry schedules. Run
workers on the same host and keep its time synchronized. Use a local
filesystem that supports SQLite locking and mount the directory, including
the journal, into both services.

## Private configuration and Compose

The optional overlay adds a worker-only bind mount, one dedicated private
network attachment, a read-only root filesystem, a small writable tmpfs and
CPU, memory, process and log bounds. Neither public ports nor the Docker
socket are configured. The worker and the backend in this overlay share
the unprivileged UID/GID `10001:10001` for the private storage owner check.
The backend also needs read access to any separately mounted pricing
configuration and uses a bounded writable tmpfs for quote processing.

Provide the following in an operator-managed environment outside Git.
Use either the development or the production quote Compose file as the
base, followed by `docker-compose.delivery.yml`.

| Setting | Purpose |
| --- | --- |
| `COMMERCIAL_STORAGE_HOST_PATH` | Existing owner-only directory, mode `0700` and UID `10001`. Existing database and journals must be private files owned by the same UID. Review ownership during the approved migration window. |
| `COMMERCIAL_ODOO_CONFIG_HOST_PATH` | Existing worker-owned regular JSON file, mode `0400` or `0600`. Prefer an absolute path outside the source/build context. Bind mount is read-only and available to the worker only. |
| `COMMERCIAL_DELIVERY_NETWORK` | Existing dedicated private Docker network connecting only the necessary services, or a network whose egress is limited by the operator to the approved Odoo destination. |
| `COMMERCIAL_MAX_DATABASE_BYTES` | Shared SQLite main-file budget. Default 512 MiB. Keep the same value in all processes accessing the store. |
| `COMMERCIAL_MAX_MANUFACTURING_BYTES` | Shared retained STL payload budget. Default 256 MiB. |
| `COMMERCIAL_LEAD_CAPTURE_ENABLED` | Existing optional backend snapshot capture. Defaults to false. |
| `COMMERCIAL_ODOO_ENABLED` | Worker-only delivery switch. Defaults to false. Supply true only for the approved destination and reviewed queue. |
| `COMMERCIAL_EMAIL_ENABLED` | Worker-only email delivery switch. Defaults to false. Requires the approved policy reference and explicit admission. |

Coordinate commercial retention and capacity settings across the API and
worker. The overlay passes the same commercial defaults to both processes.
[Storage preferences and deployment](STORAGE_AND_SECURITY_ADMINISTRATION.md#preferences-and-deployment)

The JSON contains exactly `url`, `database`, `login`, `api_key` and
`installation_reference`. Use the company-scoped Portal integration account
and time-limited API key documented by the addon. The URL is a bare origin,
including an optional port. The production overlay uses the default production
runtime and requires certificate and hostname verified HTTPS. The direct socket
transport ignores proxy environment variables and does not follow redirects.
The isolated test harness explicitly chooses development HTTP. The worker
records a fingerprint of origin, database and installation before any RPC.
Changing those fields sends the affected event to review. A renewed key or
account for the same installation can use the existing fingerprint. Review
DNS, certificate trust and the private network policy before activation.
The secret stays out of images, process command lines, API output and logs.

Optional tuning variables on the worker can be supplied by a private Compose
override. Defaults for the `COMMERCIAL_DELIVERY_` prefix are
`RPC_SECONDS=8`, `LEASE_SECONDS=60`, `POLL_SECONDS=2`, `MAX_ATTEMPTS=8`,
`RETRY_BASE_SECONDS=10` and `RETRY_CAP_SECONDS=1800`. Each RPC has a monotonic
wall deadline for DNS, connection, TLS, authentication and response, and limits
the response to 32 KiB. Payload preparation is capped at 16 KiB of JSON. A
retry can need two RPCs, so configured leases must exceed twice the RPC
deadline plus five seconds. Shutdown cancels the local RPC process and treats
any in-flight operation as uncertain. The worker logs generic lifecycle and
storage messages. The private healthcheck uses a local heartbeat refreshed
while the loop can reach SQLite. Remote outages remain visible in retry/review
counts.

After supplying those values, the explicit private service command is:

```sh
docker compose -f docker-compose.prod.yml -f docker-compose.delivery.yml \
  --profile commercial-delivery up -d --build commercial-delivery
```

This command concerns the worker only. Coordinate backend version, UID and
storage-volume migration separately. The source deployment must use a
schema-3-aware backend before either process opens the migrated datastore.

## Operator checks and replay

The protected Integrations page reads aggregate delivery state from the
existing schema-3 database. It distinguishes pending work, scheduled and due
retries, active and expired leases, accepted or delivered work, and terminal
or review outcomes. It reports only approved failure categories and aggregate
retry times. The most recent recorded receipt is recent for 24 hours and stale
afterwards. This reflects retained evidence. It does not establish a current
worker heartbeat, provisioned key or reachable destination.

The page has no replay, admission, suppression or connection test action.
Keep the destination, installation binding and API key provisioned through
the scoped private worker. Track credential expiry in restricted operational
records. Rotate under separate approval, preserving the existing RPC scope and
worker-only mount. Verify an existing receipt over the private gateway before
resuming delivery. Revoke the old key only after the worker is healthy and its
new credential mount has been verified.
[Controlled rotation procedure](MM011G_DEPLOYMENT_QUALIFICATION.md#separate-odoo-api-key-rotation)

The optional MM-010E synthetic development preview records a measurement
after a consented request's delivery receipt has committed locally under
its current lease. The analytics budget is separate, and a failed recording
does not change outbox state. Production delivery does not collect these
measurements. See [Commercial analytics](COMMERCIAL_ANALYTICS.md).

Run the following inside the private worker container with
`python -m app.commercial_worker <command>`. Use the same Compose files and
profile when invoking it through `docker compose exec commercial-delivery`.

- `health` checks the local heartbeat and returns an exit status.
- `status` returns state counts, including pending, scheduled and due retries,
  expired leases, delivered records, permanent failures and manual review.
- `review` returns up to 50 opaque event IDs with fixed reason codes, states and
  attempt counts. The command keeps contact details, payloads and CRM IDs private.
- `replay <event_id>` schedules reconciliation for one reviewed event after the
  operator fixes the cause. The command requires the original destination and a
  prepared payload. It preserves the request ID, payload, file-reference choice
  and cumulative attempt count, and opens a new retry budget. Check `status`
  and `review` afterwards. Investigate unresolved identity or payload conflicts
  through the authorized CRM and source workflow. Correct invalid unprepared
  data using a separately approved recovery procedure. Preserve the affected
  rows until disposition is agreed and avoid manually editing event identity or
  mutating a prepared payload.

## Private activation gate — MM-010C.3

Validate the addon and worker against an isolated clone with the exact Odoo
version, installed modules and CRM automation. Approve an active installation,
company, team and account. Provision a private HTTPS route, credentials and
backups, test migration and restore, and agree queue/capacity monitoring and
retention. Review any pre-existing preview records for authorization to send,
since preview notices described local-only submissions. Use a separate
synthetic datastore for validation. Confirm no unintended CRM changes and test
key rotation, interruption, replay and record reconciliation before any private
activation. Source-side production forms remain behind their existing gate.
Delivery to Odoo is asynchronous. Email, verified mailbox ownership, erasure
automation, production ingress policy and public activation remain separate.

## Transactional email

See [Transactional email](TRANSACTIONAL_EMAIL.md) for role-specific email
admission, worker commands and native Odoo mail queue reconciliation. The CRM
worker commands continue to report only CRM delivery events.
