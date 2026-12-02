# Commercial requests — MM-010B.2

The [Odoo 18 Community addon](ODOO_INTEGRATION.md) implements the CRM destination
in MM-010C.1. The source-side schema and activation boundary below still apply
while the MM-010C.2 delivery worker is pending.

## Scope and production gate

Free anonymous estimates remain independent of voluntary contact capture. The
price is shown before any contact form. No registration, billing address or tax
identification is required. This milestone implements local capture, not delivery.

`COMMERCIAL_REQUESTS_ENABLED=false` is an additional startup switch. A true value
requires lead capture. Even with it true, requests/forms are available **only in
APP_ENV=development** and only when private storage has capacity. Production
always advertises false capabilities and returns 404 for both actions. Setting
ODOO/EMAIL switches cannot bypass this gate: their workers do not exist yet.
Do not expose a development preview externally or change the deployed instance
to development mode. No VPS, Odoo or production activation is part of this stage.

The preview displays an explicit no-delivery warning. A successful response means
only that the request was durably recorded locally. Nothing claims an email was
sent or that Odoo received it. Both future delivery targets remain blocked.

## Endpoints and authorization

Public paths below are backend paths; the frontend uses Nginx's `/api` prefix.

| Endpoint | Body | Result |
| --- | --- | --- |
| GET `/commercial/options` | None | Supported/available capabilities; preview flag and current privacy information only when available |
| POST `/commercial/requests/email-estimate` | JSON metadata, no file | 202 recorded receipt |
| POST `/commercial/requests/manufacturing-quote` | Multipart: one `metadata` JSON field and one original `file` | 202 recorded receipt |

Both POSTs require exactly one `Authorization: Bearer <estimate token>` header
and one `Idempotency-Key` (16–128 ASCII letters/digits/underscore/hyphen). Tokens
are never sent in URLs. Query parameters are rejected. Only the server snapshot
provides pricing, quantity, orientation, slicing, machine and configuration
provenance. Extra fields, including client pricing/slicing, are rejected.

Common metadata: estimate_reference, email, optional full_name, current
privacy_notice_version, required boolean privacy_acknowledged, separate optional
boolean marketing_consent (false by default), optional attribution. Manufacturing
also requires nonempty full_name and allows company, phone and
additional_requirements. Account/billing/tax fields are not accepted.

Names are limited to 120 characters, email to 254 (practical ASCII mailbox syntax,
not verification of ownership), company to 160, phone to 40 and requirements to
2000. JSON duplicate keys, invalid types, unsupported fields and control characters
in contact text are rejected. Optional UTM source/medium/campaign/term/content
fields are each limited to 128 characters and require the separate attribution
switch. They are unverified attribution, not trusted identity. The frontend does
not collect campaign parameters or call analytics providers in this milestone.

STL validation reuses the bounded upload validator. Manufacturing checks the
original size and SHA-256 against the authorized snapshot, before accepting it.
Because identical bytes were already geometrically validated for that estimate,
capture does not reload geometry or slice again. No user filename becomes a path.
The email action never receives or retains an STL.

Errors: 403 invalid/expired authorization; 409 conflicting replay/obsolete notice;
413 body/file storage limit; 415 wrong JSON media type; 422 invalid metadata or
mismatched file; 429 proxy rate rejection; 503 busy/full/unavailable commercial
storage. Responses omit contact data, internal costs, tokens, paths and raw errors.
Receipts expose only request_reference, status=`recorded` and a no-delivery
message. All successful options/receipt responses use Cache-Control: no-store.

## Transactional schema version 2

The existing private SQLite database migrates transactionally from schema 1 to 2,
preserving snapshots and authorization. New tables:

- `lead_requests`: opaque ID, estimate reference, intent, email identity hash,
  original idempotency hash, normalized-payload fingerprint, timestamps, commercial
  revision FK, promotion reference, private contact JSON and authoritative snapshot
  copy. Unique estimate/action/email identity prevents duplicate intent records.
- `request_idempotency`: estimate/key hash maps to one request/fingerprint. Alternate
  keys that naturally deduplicate are also bound, so they cannot later be reused
  to create another action with different data.
- `delivery_events`: exactly one event per request/target (`email`, `odoo`), initially
  `awaiting_integration`, attempts=0. No dispatcher or network call exists.
- `manufacturing_files`: private original STL BLOB, SHA-256, byte count and expiry,
  linked to the request with cascading deletion.

Keeping model bytes in SQLite is deliberate for this small local MVP: contact,
file, key aliases and events commit or roll back together, without filesystem
orphan windows. Blobs, database and journals stay under the already private
application-owned storage directory; no new public directory or file-serving API
exists. Existing SQLite page limits and 100ms lock budgets still apply. The schema
needs more overhead; the validated minimum database budget is now 128 KiB (default
remains 64 MiB). No network database, dependency or plugin framework is introduced.

Authorization and expiry are checked again inside the write transaction. Replays
with the same normalized data return the same receipt and do not duplicate events
or files. Conflicting data returns 409. This is capture idempotency, not an
exactly-once email/CRM delivery guarantee. Later workers must implement destination
idempotency, retries and reconciliation. Natural identity is scoped to the same
estimate; this does not merge contacts across estimates or prove email ownership.

Email interest and manufacturing intent remain separate records. A manufacturing
request records a link to preceding matching email interest. Future CRM promotion
must group by estimate/contact and preserve stronger intent regardless of delivery
order; no CRM mutation or stage transition is implemented here.

## Retention and storage controls

| New setting | Default | Meaning |
| --- | ---: | --- |
| `COMMERCIAL_REQUEST_RETENTION_SECONDS` | 7776000 | Local preview request/contact/event retention: 90 days |
| `COMMERCIAL_MANUFACTURING_RETENTION_SECONDS` | 7776000 | Manufacturing file retention: initially 90 days |
| `COMMERCIAL_MAX_REQUESTS` | 10000 | Maximum retained request count |
| `COMMERCIAL_MAX_MANUFACTURING_BYTES` | 33554432 | Aggregate live STL BLOB budget: 32 MiB |

Positive-integer configuration validation applies. File retention cannot exceed
request retention, and request retention must cover the entire estimate-token
lifetime so idempotency records cannot expire before an authorized retry. The effective limit is the stricter of the file budget and
existing main-database page budget. A single model larger than the file budget
gets 413; temporary aggregate exhaustion gets 503. These controls do not impose a
physical filesystem quota: rollback journals, backups and temporary uploads remain
separate. No unexpired request is evicted to admit another.

The default 32 MiB aggregate manufacturing budget is incompatible with the maximum
supported individual STL upload of 50 MiB: a model larger than 32 MiB can receive
an anonymous estimate but cannot be retained for manufacturing, even when storage
is empty. It receives 413 if submitted directly; public capabilities may also be
unavailable when capacity is exhausted. This milestone does not increase either
limit. Before public launch, MM-011 must provide validated configurable storage
capacity and protected storage management, including usage visibility, retention/
cleanup controls and deliberate deletion, and reconcile the aggregate and per-file
budgets with the SQLite limit and available private disk space.

The existing off-loop startup/periodic cleaner deletes at most the configured
batch of expired files and requests per sweep; foreign-key cascades remove their
events/idempotency mappings. Commercial snapshots survive anonymous snapshot
expiry while the request is retained; their revision remains referenced. Shorter
file retention can remove the model while retaining the request. Disabled capture,
locks, downtime, I/O errors and backlogs can postpone deletion. SQLite secure_delete
is not physical secure erasure; copies/backups need their own policy. Anonymous
STLs/G-code still follow MM-004 immediate cleanup and are never archived by this
feature. The proposed 90-day contact policy is for the local preview and requires
approval with the final production privacy policy before activation.

## Frontend, privacy and abuse

Responsive accessible forms live after the successful estimated price. They fetch
capabilities only when a persisted estimate authorization exists. Tokens stay in
React application state; no URL/localStorage/sessionStorage/analytics exposure.
Changing file, quantity, material, quality or orientation removes the estimate and
form. A generation guard rejects late estimate responses even after changing
parameters back. Expiration disables actions. Unmount aborts a pending form request;
server capture may already have committed and then expires under its normal policy.

Submission is guarded against double clicks. A manual retry with unchanged inputs
keeps its idempotency key; editing inputs resets it. There are no automatic network
retry loops. Pending, recorded and controlled error states never claim delivery.
Marketing is separately optional, initially unchecked; it creates no marketing
delivery event. The stored notice text/version, acknowledgement, marketing boolean
and recording time document the submitted choices. The version also fingerprints
the public retention terms, so an old form cannot accept newly extended retention.
No costs/private configuration hash is included in that public version.

Both POSTs share Nginx's new 3 requests/minute/IP pool, burst 2, nodelay, plus the
existing global rate/active budgets. They also share backend pre-multipart admission
with STL processing (one active operation by default), retaining leases after
cancellation. Email JSON has a 16 KiB streaming backend cap, including absent
Content-Length. Manufacturing retains the existing 50 MiB STL / 51 MiB request
cap and a 16 KiB multipart metadata-part cap. Nginx retains the 51 MiB outer cap
and buffering; inactive/continuously slow upload limitations remain unchanged.
Health/options remain independent. Legitimate contact data stays in bodies and
tokens in headers, never logged by the application; existing infrastructure access
log policies still require review, especially for malicious query strings.

## Remaining release gates

No email ownership verification, public receipt lookup, consent withdrawal portal,
CRM deduplication, delivery worker or production-ready privacy notice exists yet.
Do not enable this preview to accept actual commercial traffic. Next implement
the reliable dedicated delivery worker and destination idempotency with approved
email/Odoo credentials, least privilege, multi-company isolation, abuse/ownership
controls, retry/reconciliation and privacy procedures. Only then review removing
the hard production gate. MM-011 remains mandatory before public launch. No
deployment, VPS access, Odoo change, image publication or source commit is implied.


## Local verification

The reviewed local AMD64 images pass 218 backend tests (194 preserved + 24 new),
11 frontend transport/state tests, 19 native Nginx tests plus four startup checks,
and 11 production HTTP tests including hard-disabled actions. Fifteen real Docker
context canaries, strict production startup, real OrcaSlicer price update/rollback,
both image builds, Nginx syntax, both Compose files and whitespace checks pass.
The existing CI runners discover these checks on AMD64 and ARM64 without a new
workflow or dependencies. New helper/component/test lint passes; the pre-existing
App.tsx effect error remains. Browser access was unavailable: responsive layout
and full interactive/browser qualification remain pending, as does native ARM64.
