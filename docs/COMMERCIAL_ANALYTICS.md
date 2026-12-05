# Commercial analytics — MM-010E

This first-party foundation supports a synthetic development preview. Anonymous
quotation is available independently. Production rejects measurement requests
and ignores measurement and campaign headers even when switches are set. No
public reporting route, tracking cookies or provider SDK is included.

## Settings and consent

| Setting | Default | Preview behaviour |
| --- | --- | --- |
| `COMMERCIAL_ANALYTICS_ENABLED` | `false` | Offers a separate opt-in for aggregate measurement when a private analytics directory is configured. |
| `COMMERCIAL_CAMPAIGN_ATTRIBUTION_ENABLED` | `false` | Offers a separate opt-in to retain approved campaign values independently of measurement. Requires a nonempty catalog. |
| `COMMERCIAL_CAMPAIGN_CATALOG` | `[]` | JSON array of up to 32 complete approved tuples. Each tuple requires `utm_source` and may include `utm_medium`, `utm_campaign`, `utm_content` and `utm_term`. |
| `COMMERCIAL_ANALYTICS_STORAGE_DIR` | Unset | An absolute, private, application-owned directory distinct from the commercial storage directory and its parents and children. |
| `COMMERCIAL_ANALYTICS_RETENTION_SECONDS` | 30 days | Retention range of 60 seconds to 90 days. |
| `COMMERCIAL_ANALYTICS_MAX_DATABASE_BYTES` | 8 MiB | SQLite page budget of 128 KiB to 64 MiB. |

Both switches also require `APP_ENV=development`. Use a private local
development environment and synthetic requests, including when exercising the
worker. The production worker and public commercial forms remain subject to
their existing controls. The optional switches can be used independently of
request capture. Invalid analytics storage settings make collection unavailable.
An invalid campaign catalog makes campaign matching unavailable.

For example, set the following values in a local backend environment. When
using containers, mount an owner-only analytics directory separately from the
commercial data directory. The optional synthetic worker uses the same
analytics directory and settings when exercising development deliveries.

```sh
export APP_ENV=development
export COMMERCIAL_ANALYTICS_ENABLED=true
export COMMERCIAL_CAMPAIGN_ATTRIBUTION_ENABLED=true
export COMMERCIAL_CAMPAIGN_CATALOG='[{"utm_source":"synthetic","utm_medium":"demo","utm_campaign":"preview"}]'
export COMMERCIAL_ANALYTICS_STORAGE_DIR=/absolute/private/analytics
```

In the local React preview, use a landing URL with
`?utm_source=synthetic&utm_medium=demo&utm_campaign=preview` and choose the
desired consent settings. No browser choice changes the delivery switches.

The browser starts with both choices off. Analytics opt-in records at most one
visit per loaded page and enables future observations and backend outcomes.
Campaign opt-in reads the five UTM parameters from the current page address
once and keeps them in page memory. Subsequent in-app navigation or estimate
changes preserve that first touch. Reloading or opting out clears the applicable
choice. Future browser requests omit the corresponding header, and turning
off campaign attribution clears the in-memory campaign. Earlier actions are
not backfilled. Consent for measurement, campaign attribution, transactional
contact acknowledgement and marketing are separate. A submitted request
can already be in flight, and a saved request carries its measurement opt-in
for its own later delivery outcomes. Revocation of saved consent and erasure
require an approved production policy before activation.

Only lowercase ASCII slugs of 1–48 characters made of letters, digits,
hyphens and underscores can match the private catalog. Approve only
non-identifying campaign labels. Unknown, incomplete, duplicate, malformed and
oversized inputs are omitted and never become reporting dimensions. Campaign
values are unverified metadata. A saved request inherits an approved campaign
only when the submission's opted-in tuple matches its authorized estimate
snapshot. Changing campaign or consenting after estimation requires a new
estimate for the new attribution. Client attribution in the commercial request
body is not authoritative. The existing Odoo mapping can receive the approved
values on the normal delivery payload. Analytics groups by source, medium and
campaign. Term and content are confined to the separately opted-in commercial
attribution metadata.

## Event vocabulary v1

| Event | Authority and lifecycle |
| --- | --- |
| `application_visit` | Browser observation when an opted-in page first reports a visit. |
| `model_upload_started` | Browser observation when the visitor selects a model. This does not imply a successful transfer. |
| `analysis_completed` | Backend model analysis completed, including an incompatibility result. |
| `estimate_requested` | Backend estimate handler ran and reported a terminal result. Parser rejections and admission denials before the handler are outside this count. |
| `estimate_succeeded` | Backend computed an automatic estimate. |
| `estimate_failed` | Backend handler raised an estimate error. |
| `estimate_manual_review` | Backend returned a technical-review or out-of-build-volume result. |
| `email_estimate_requested` | Backend committed a voluntary estimate email request. |
| `manufacturing_quote_requested` | Backend committed a manufacturing quotation request. |
| `crm_lead_confirmed` | A durable Odoo receipt confirmed a lead, deduplicated per destination and CRM record. |
| `crm_opportunity_confirmed` | A durable Odoo receipt confirmed an opportunity created or promoted, deduplicated per destination and CRM record. |
| `email_accepted_by_odoo` | A durable receipt confirmed native queue acceptance for one customer or internal notification role. |

CRM reconciliation reports the state visible from the durable receipt.
A late lookup can first observe an already promoted opportunity and does not
reconstruct the earlier lead transition. Email queue acceptance does not
measure SMTP submission, delivery or inbox reads. No browser event can assert
a backend conversion.

A request event is recorded after the source commit. Worker measurements
follow the committed outbox transition with its current lease and receipt.
The existing source schema remains version 3. Optional metadata lives in
existing JSON fields and older rows have no measurement opt-in. The delivery
projection continues to select only its explicit fields.

## Storage, reliability and privacy

Analytics uses a separate owner-only `analytics.sqlite3`, with schema version 1
created transactionally on the first write. The core quotation and commercial
databases have independent page and locking budgets. Keep the analytics
directory on a local filesystem with SQLite locking and give it a separate
private disk budget. SQLite's short rollback journal may temporarily use extra
space. No existing records are migrated to analytics.

Rows contain an event name, timestamp, a scoped digest for deduplication
and approved reporting dimensions. A random per-operation identifier is sent
only after opt-in and is discarded after hashing. Estimate and request
authorization use the existing independent credentials. Request and destination
identities are inputs to one-way scoped digests and are not stored verbatim.
Email identities are keyed by role and
outbox event. Browser and API operations reuse the key for duplicate
observations during retention. A single terminal estimate outcome is retained
per operation. SQLite serializes short writes and enforces a unique key across
processes.

Events contain no contacts, geometry, uploaded filenames, file hashes, full
URLs, tokens, internal costs, raw exceptions or IP addresses. The browser
observation endpoint receives no page referrer from the preview client.
Existing web access logs have their own production retention and privacy
controls. Review those controls before using campaign URLs in production.

Collection is best-effort. The recorder drops samples on contention, unavailable
storage, capacity failures or a crash after a business commit. It never rolls
back or retries the business action. Reports exclude samples past their retention
cutoff. Each write deletes up to 256 expired samples and the operator can run
bounded prune batches on idle installations. Deduplication is bounded by the
retained ledger. A browser can omit or repeat indications and the report does
not measure unique visitors or an exactly-once funnel.

## Private reporting

Run as the owner of the configured directory in the same private development
environment. The reporting command opens the existing file read-only. Periodic
`prune` runs can enforce physical deletion when the system is idle.

```sh
python -m app.analytics_operator report \
    --from 2026-12-03T00:00:00Z --to 2026-12-04T00:00:00Z --by-campaign
python -m app.analytics_operator prune
```

The interval includes the start and excludes the end. Use timestamps with an
explicit offset. Events are dated by analytics recording time, in whole
seconds. Reporting applies the retention cutoff in addition to the selected
interval. Unattributed activity is grouped with null campaign dimensions.
Counts represent event occurrences. Ratios divide successful estimates by
estimate requests, or the corresponding voluntary request count by successful
estimates. Each denominator uses the same interval and optional campaign group.
A zero denominator yields null. These are activity ratios rather than matched
cohort conversions. Delayed requests and confirmations can fall in later
intervals. The version 1 report returns the selected boundaries and retention
cutoff as Unix seconds, counts keyed by event name, nullable ratios and optional
campaign groups with the same counts and ratios.

### Protected browser reporting

`GET /api/admin/analytics/report` requires an administration session and
returns `Cache-Control: no-store`. Supply `from` and `to` as whole Unix seconds,
with an exclusive end. The browser presents inclusive UTC calendar dates.
An interval can span up to 90 days and end no later than the next UTC day
boundary in the browser. The API accepts an end at most 24 hours ahead.
`by_campaign=true` includes up to 32 recorded named groups by event volume
and an unattributed group when present. `campaigns_truncated` indicates
groups omitted by the result limit or unsafe stored dimensions. Report totals
include all retained events in the interval.

The response contains the version 1 report under `report`, an independent
effective collection status under `runtime`, and a report `status` of
`ready`, `empty`, `unavailable` or `failed`. In development, reports read an
existing private database even when collection is disabled. Read-only reporting
does not create a missing database. Aggregation holds a short read transaction
with a query deadline and bounded result size. Production browser reporting
remains gated because the current ledger cannot certify the provenance of a
copied preview database. Keep preview storage separate from production. The
private CLI remains available for explicitly selected datasets.

### Revisioned preferences and deployment ownership

In Analytics, edit the independent measurement and attribution preferences,
retention, database budget and complete campaign tuples. Each tuple requires
the source and supports all five existing UTM fields. Only approved
non-identifying labels belong in the catalogue. Landing previews use the
configured administration origin and the public quotation route.
The form and effective settings preferentially show days and MiB, with smaller
units when needed to preserve precision. The document and deployment contract
use whole seconds and bytes.

Save edits to the shared draft, validate it and activate it in Configuration
History. The version-1 configuration document adds optional
`analytics.preferences` without changing the SQLite schemas or legacy
revision digests. Saving or activating a revision leaves the startup settings
of both processes in place.

For a separately approved deployment, use this operator procedure.

1. Verify the active revision and copy its five non-secret deployment values
   from Analytics. Record the previous values and review the team's release
   gates and retention and budget implications before applying any changes.
2. Set the same values for the API and the worker through the existing private
   deployment configuration. Privately provision the shared analytics storage
   and verify its ownership and isolation from other stores. Keep production
   collection and attribution gated.
3. Coordinate the approved restart of both processes. Check the deployed
   settings in Analytics and compare the worker startup configuration privately.
   Keep both processes on the same settings. If verification fails, restore
   the previous settings together and verify them after restarting.

Catalogue updates apply to future matching after deployment. Existing
commercial attribution and aggregate rows retain the dimensions approved at
collection. The production hard gates and independent visitor consent continue
to apply. Apply retention and budget changes with the private database and
backup policy in view, since a smaller budget can make later writes unavailable.

## Future integrations and release gates

Future Odoo Sales measurements should use authenticated, committed transitions
for a formal quotation and a completed sale, with stable source identities and
a source timestamp. Preserve the approved campaign association and deduplicate
each transition per destination. Quotation requests, estimate prices and email
acceptance are not formal quotations, sales or revenue.

Use audited campaign spend divided by qualified leads for cost per lead and by
qualified opportunities for cost per opportunity. Calculate customer acquisition
cost from approved acquisition costs and confirmed new customers. ROAS uses
attributed actual sales revenue divided by advertising spend. Revenue and
contribution margin per campaign require actual sales, approved cost data and a
defined revenue and cost allocation policy. An estimate supplies none of those
figures.

Any future Google Analytics, Google Ads or Meta integration is optional. Define
an approved mapping from allowed events to provider conversion names and
independent consent for each analytics or advertising purpose before collecting
identifiers or loading scripts.

| First-party outcome | Candidate provider purpose |
| --- | --- |
| Successful estimate | Optional analytics engagement event. |
| Voluntary estimate email or manufacturing request | Separate lead conversion names, driven by the committed request. |
| CRM opportunity | Qualified conversion only after an approved qualification rule. |
| Email queue acceptance | Internal operational measurement. |
| Completed sale | Advertising conversion only after a trusted future Odoo Sales event. |

Create reviewed provider-specific event IDs and allowlists. Do not send
source request or CRM IDs, arbitrary campaign text,
personal details or quote data. Keep credentials and routing in protected
MM-011 configuration. Measure provider delivery separately from local
business outcomes.

Production activation requires approval of consent and disclosures, withdrawal
and retention, server and proxy logging, source ownership and abuse controls,
operator authorization, storage operation and any provider-specific processing.
The existing CRM, email, pricing and public launch gates continue to apply.
