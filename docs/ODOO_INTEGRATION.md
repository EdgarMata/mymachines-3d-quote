# Odoo 18 Community CRM integration — MM-010C.1

`odoo_addons/my_3d_quote` is the AGPL-3 Odoo 18 Community addon **My-Instant
3D Quote**, version `18.0.2.0.2`. It depends on `crm`, `mail` and `utm`.
It receives authenticated CRM deliveries through the standard object RPC. The
quote application still holds its events in SQLite. Enabling or installing the
addon alone does not dispatch these events or open the production request forms.

## Install, upgrade and configure

1. On a disposable Odoo 18 Community database, add the repository's `odoo_addons`
   directory to Odoo's configured `addons_path` or mount/copy the
   `my_3d_quote` directory under an existing addons path. Keep the checkout and
   addon server-owned and source-controlled. Refresh the Apps list and install
   **My-Instant 3D Quote**, or use Odoo's CLI with `-i my_3d_quote` against the
   explicitly selected database.
2. As a CRM administrator, prepare one dedicated sales team assigned explicitly
   to the intended company. Enable **Leads** and **Pipeline** for that team.
   Review the CRM Leads setting where required by the UI and existing CRM
   routing/assignment. The site-specific team can be named **3D Printing
   Services**. The addon creates no teams, stages, campaigns or users.
3. Create a dedicated, active **Portal** user with **3D Quote Integration
   Account**, without CRM, Settings or other application groups. Set both its
   default and only allowed company to the destination company. Use a unique
   account per installation and leave its interactive password unset. Provision
   a time-limited API key using Odoo's
   account tooling and an approved private administrator procedure if the
   portal has no key-management UI. In Odoo 18's controlled server shell a
   privileged operator can use the native
   `env["res.users.apikeys"].with_user(technical_user).sudo()._generate("rpc", description, expiry)`
   helper with an approved UTC expiration datetime. Transfer the returned
   secret directly into the worker's secret store through a private
   non-interactive channel. Keep it out of terminal output, history, logs and
   tickets. Preserve the existing RPC scope and identity when rotating, and
   revoke the previous key through Odoo only after verifying the replacement.
   [Controlled rotation procedure](MM011G_DEPLOYMENT_QUALIFICATION.md#separate-odoo-api-key-rotation)
4. In **Settings → 3D Quote Integration → Installations**, create a mapping
   using the company, sales team and technical user. Persist the generated
   32-character installation reference in the worker's configuration, separately
   from the API key. Archive a mapping to stop RPC access. Rotate credentials
   within the same mapping so existing receipts remain visible. The company,
   team and reference are immutable after creation. Route changes require a
   separately planned cutover with a new mapping, without silently replaying
   old requests to the new destination.
5. For a future approved private rollout, validate install and upgrade on a
   non-production clone using the exact Odoo release and installed addons.
   Back up the database and filestore (and retain the exact previous addon),
   stop deliveries, deploy the reviewed addon under the configured addons
   path and run `-u my_3d_quote --stop-after-init` on the explicitly selected
   database for upgrades. Restart Odoo and verify the configured company, team,
   access and reconciliation with synthetic data before resuming the worker.
   A failed upgrade calls for recovery using the matching database, filestore
   and code backup. Uninstalling drops the integration ledger and must not be
   used as a delivery rollback.

For recovery from a promotion authorization failure on `18.0.1.0.0`, keep
delivery paused during the approved upgrade to `18.0.1.0.1`. Verify the
installed version, the original lead and receipt, and the scoped Portal
mapping before authorizing a replay. Reconcile the original manufacturing
request using `get_request_status`. If it is absent, use the worker's
review and replay commands for the existing event. They retain the
destination, request identity and prepared payload. After the worker
reconciles or delivers it, verify both receipts refer to the same
opportunity. Keep the queue paused for any scope, authorization or
destination conflict.

## Data and security model

- `my_3d_quote.installation` binds a stable external installation reference to
  one company, team and account. The RPC checks group membership, the caller's
  bound active mapping, the account's company and the team's current settings.
  It discards caller-provided context and uses fixed models and writable fields.
- `my_3d_quote.binding` has a unique installation/estimate/contact key and
  points to the native `crm.lead`. Contact identity is SHA-256 of the validated
  email case-folded as in SQLite. This identity groups the two intents for
  one estimate. Mailbox ownership requires separate verification. CRM staff
  retain control of contact links and lead merges.
- `my_3d_quote.receipt` has a unique installation/request key and one row per
  binding/intent. It keeps the normalized, versioned technical/commercial
  snapshot and submitted contact, notice version/time and attribution in
  structured JSON. The administrator can inspect receipts under **Delivery
  Receipts**. There is no manufacturing binary, G-code, credential, estimate
  token or private pricing configuration in the ledger.
- Creation uses native CRM type, team, company and contact fields. Submitted
  contact information is recorded on the CRM item, with no email-based
  partner lookup, update or subscription. Promotion updates the CRM type and
  pins the existing team to prevent automatic rerouting. It preserves manual
  notes, the assigned stage and any contact link explicitly made by CRM staff.
  Extra manufacturing contact/notes on a promoted lead remain on the receipt.
  Existing exact, unambiguous UTM campaign/medium/source names can be linked
  at creation. Unknown names, term and content stay as submitted receipt
  metadata. No new UTM records or marketing actions are created. Marketing
  consent is separate evidence only.
- ACLs grant Settings administrators configuration access and read-only
  receipts/bindings, filtered by their allowed companies. The technical group
  gains no generic addon or CRM CRUD rights. Global CRM and contact rules
  intersect any other rules for integration accounts: direct CRM access is
  denied and only the account's own contact is visible, including when another
  contact is company-neutral. Other users continue under their native rules.
  Narrow elevated operations are reachable only within authorized RPC paths.
  Use a separate account for humans and do not assign custom privilege groups
  to the integration account. There is no addon HTTP controller.

## RPC contract v1

Authenticate against Odoo's external API and send the API key as the credential
in `execute_kw` on `/xmlrpc/2/object`. Use model `my_3d_quote.installation` and
the following positional arguments, omitting `context`:

| Method | Positional arguments |
| --- | --- |
| `receive_request` | `[payload]` |
| `get_request_status` | `[installation_reference, request_reference]` |

The payload uses strict dictionary keys. Omit optional values when absent
(including nulls in the source snapshot). Booleans must be booleans. IDs are
32 lowercase hexadecimal characters and digests are 64. Use plain strings and
finite numbers. Numbers are bounded at 10¹⁵ in absolute value, including signed
rotations. Quantity and original size are positive 32-bit integers. Angles are
degrees and dimensions are millimetres. Print time and filament mass must be
positive. Price, dimensions and optional filament statistics are nonnegative.
All lengths below are character limits.

| Object | Required keys | Optional keys |
| --- | --- | --- |
| Payload | `schema_version` = 1, `installation_reference`, `estimate_reference`, `request_reference`, `kind` = `email_estimate` or `manufacturing_quote`, `contact`, `estimate` | `original_filename` (STL basename, 255), `manufacturing_file_reference` (manufacturing only, equal to `request_reference` if supplied) |
| `contact` | `email` (ASCII mailbox, 254), `privacy_acknowledged` = true, `privacy_notice_version` (80), `privacy_recorded_at` (UTC Unix seconds), `marketing_consent` | `full_name` (120, required for manufacturing), `attribution`; manufacturing also allows `company` (160), `phone` (40), `additional_requirements` (2000, plain text) |
| `attribution` | — | `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content` (128 each) |
| `estimate` | `material`, `quality`, `machine_id` (120 each), `quantity`, `dimensions_mm`, `rotation_degrees` (each with `x`, `y`, `z`), `print_time_seconds`, `filament_g`, `price`, `currency` (three uppercase letters), `configuration_revision`, `original_stl` (`sha256`, `size_bytes`), `provenance` | `filament_mm`, `filament_cm3` |
| `provenance` | `application` (`version` up to 80, `source_sha256`), `technical_configuration_sha256`, `profiles_sha256` (`printer`, `process`, `filament`), `slicer` (`name` up to 80) | Within `slicer`: `build` (`version`, `architecture`, 80 each), `runtime_filament_sha256` |

`request_reference` is the SQLite `lead_requests.id`. Keep event IDs and
client-supplied idempotency keys at the source. For worker mapping, use `snapshot_json` for
all estimate facts. Project dimensions and rotation from `estimate.orientation`,
machine from `estimate.machine_selection.selected_machine.id`, time and mass from
`estimate.slicing` and price from `estimate.pricing.selling_price_eur`. Preserve
the recorded slicer values without multiplying them by quantity. Currency,
provenance and original STL metadata live alongside the inner estimate.
Configuration revision and contact evidence come from the request row. Do not
forward the whole SQLite row, raw client inputs, the notice text, authorization
secrets, the private pricing digest, BLOBs or paths in the CRM payload. Include the
sanitized original basename when captured on a manufacturing request. Include the manufacturing reference
only if the authorized BLOB is available when first preparing a delivery.
Preserve that decision for retries. The reference is opaque and can outlast the
BLOB.

Before calling `receive_request` with that reference, use
`upload_manufacturing_chunk` on the same installation, passing the request
reference, SHA-256, total size, offset and base64 chunk. The default 50 MiB STL
limit is supported with 128 KiB chunks before base64 encoding and a shorter
final chunk when needed. The private gateway must admit those XML-RPC envelopes
and allow the new method if it uses an allowlist. Resend the first chunk to
recover the recorded offset, and retry a lost final response through the existing
receipt lookup. A verified file is linked as a binary `ir.attachment` on the
`crm.lead` opportunity before the existing CRM creation or promotion automation
runs. A receipt replay does not recreate an attachment removed by downstream
automation. No drive transfer is performed by the addon.

## Receipts and worker requirements

- `processed` means the request was recorded. `already_processed` means an
  exact normalized replay or a successful lookup. Both return
  `request_reference`, `crm_id` and current `crm_type` (`lead` or
  `opportunity`). A replay can therefore return a newer CRM type.
- `not_found` is only returned by lookup, for a reference with no receipt in
  the caller's installation.
- `conflict` with code `request_payload_changed`, `request_identity_changed`
  or `estimate_payload_changed` is a permanent mismatch. Replaying a request
  ID with changed data, changing IDs for an existing intent, or supplying
  unequal technical snapshots for the two intents is rejected.
- `needs_review` with code `crm_record_unavailable` means a bound CRM item
  was deleted, moved to another company/team, or archived before a new action.
  A lookup of an archived item still in scope can show its existing receipt.
  Do not auto-recreate or move a CRM item. The receipt is kept.
- Odoo returns a `ValidationError` RPC fault (XML-RPC code 2) for a malformed
  payload/reference and an `AccessError` (code 4) for a prohibited mapping/account.
  An invalid credential fails at native authentication (code 3 on object RPC).
  Faults do not echo submitted values from
  addon validation. Treat other server failures and network interruptions as
  uncertain outcomes; reconcile by request reference before retrying.

Every delivery uses one Odoo transaction for the CRM action, binding and
receipt. A PostgreSQL row write serializes deliveries for each installation.
Under Odoo's repeatable-read isolation, a concurrent stale writer is retried
by the object RPC service. Database uniqueness remains the final invariant.
Only a manufacturing request can promote a lead. Late email requests record
their own receipt without changing an existing opportunity.
During promotion, the addon flushes pending CRM computations on the bound
lead inside the existing company-scoped operation. With CRM automation
active, Odoo can read earlier stored field values such as `lead_properties`
while recomputing them. Finishing that work before the savepoint closes
lets the cursor return to the restricted Portal context after the CRM work
is complete. This uses the original binding and does not change model access
grants, automation rules or the delivery transaction.
[Odoo 18 object RPC transaction handling](https://github.com/odoo/odoo/blob/18.0/odoo/service/model.py)

The [private MM-010C.2 worker](COMMERCIAL_DELIVERY.md) preserves delivery
identities and payloads through leases, timeout recovery and restarts. It uses
`get_request_status` to reconcile uncertain outcomes and exposes bounded
operational state for permanent failures. Private ingress and key lifecycle
controls belong to the activation procedure.

MM-010D adds an independent [transactional email queue](TRANSACTIONAL_EMAIL.md)
with a separate receipt per request and notification role. The shared Portal
account has no direct mail permissions. The installation email profile is off
by default. The addon scopes SMTP error log protection to native queue
messages associated with a quote email receipt. Production relay logs
require separate validation before enabling the profile.

## Validation and limitations

After obtaining the official `odoo:18.0` and `postgres:16` images, run
`odoo_addons/run_tests.sh`. It provisions only disposable test resources on a
Docker internal network, installs the addon, runs Odoo transaction tests and
exercises concurrent authenticated XML-RPC from within the Odoo container.
The RPC tests also promote a lead across separate calls with an active
CRM stage automation. Its domain does not match the test lead and it has
no action. No ports are published. Use synthetic data exclusively.

The addon gives CRM a destination receipt. It does not own retention,
erasure, verified contact workflows, manual CRM merge policies, file retrieval
or mailbox delivery. Align Odoo receipt/CRM retention, deletion and backup
procedures with the source privacy policy before production use. Deleting CRM
records leaves the ledger, and pruning the ledger can permit a duplicate after
a late retry. The native object RPC credential is scoped by Odoo permissions;
deployment should review third-party addons and automation for additional
access or behaviour on CRM create/write. The receipt retains the historical
estimate price and its supplied currency. CRM users manage native
`expected_revenue` in the company's currency.
