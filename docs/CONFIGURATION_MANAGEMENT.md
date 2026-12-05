# Versioned configuration management

MM-011B manages pricing and printing inputs together. The backend reads a single
active revision before each managed options, analysis or estimate operation.
SQLite provides a durable pointer and serializes activation across API processes
on the same local volume. The existing JSON installation remains the default.

## Operator bootstrap

Set `CONFIGURATION_STORAGE_DIR` to an absolute, owner-only directory outside
application and public roots. Give it a parent that already exists. Keep it
separate from `ADMIN_STORAGE_DIR`, `COMMERCIAL_STORAGE_DIR` and
`COMMERCIAL_ANALYTICS_STORAGE_DIR`. Run as the OS account that owns and will
open the store. Supply the same legacy pricing file, catalogue, profile tree
and OrcaSlicer settings used by the existing installation.

```sh
python -m app.configuration_operator bootstrap
```

Bootstrap loads the effective legacy pricing and catalogue, retains machine
selection order, checks the approved profile files and checks that every
previously enabled printer uses identical profile bytes. If a legacy deployment
uses a different external printer profile, qualify its installation in the
approved profile tree before retrying. Production bootstrap requires the same
explicit external private pricing JSON as legacy startup. Demonstration pricing
is available only in development. A second bootstrap leaves the existing
revision intact.

After bootstrap and approval, set `CONFIGURATION_MANAGEMENT_ENABLED=true`
for the backend process. Upgrading the code leaves JSON mode active by default.
An invalid or missing storage directory setting prevents startup when
management is enabled. With valid settings, an uninitialized, corrupt or
incompatible store fails closed on configuration-dependent requests. Its
health endpoint and the private administration remain available for diagnosis.
Later revision activations require no backend restart. Apply deployment
changes only within the approved rollout process.

## Configuration and storage schemas

The revision document has `schema_version: 1`. Its `pricing` field uses the
existing commercial pricing schema. `catalogue` holds the printing defaults,
machines, availability, materials, qualities and profile basenames.
`machine_order` explicitly records selection priority when the default printer
does not fit. The `integrations`, `analytics` and `storage` sections each
start with `schema_version: 1`. Analytics and Storage accept optional typed
`preferences` objects. Leaving them absent preserves the canonical legacy
document and its revision digest. The integrations section remains reserved.

Validations cover exact pricing coverage for machines and materials, finite
rates and positive technical dimensions, valid defaults, unique material
quality references, and the required printer profiles for enabled machines.
Ready machines must have compatible process and filament profiles. The verifier
checks the configured nozzle, printer envelope and process layer height
against the installed profile files. Catalogue names and labels can appear
in public options. Keep their public text suitable for customers.

The dedicated `configuration.sqlite3` uses SQLite schema version 1 for
legacy profile references and a 16 MiB main-file page budget. Optional
managed profile initialization upgrades it to version 2 with a 48 MiB
page budget. See [Print profile management](PRINT_PROFILE_MANAGEMENT.md). Allow additional space for SQLite journals and
consistent recovery. The store retains at most 128 revisions, 1,024 audit
events and one current draft. A configuration document is limited to 64 KiB.
A tracked profile file is limited to 256 KiB and the combined input bytes to
2 MiB. Capacity failure rolls back the operation. Historical revisions and
audit records are retained, so capacity exhaustion requires an approved
archival or schema evolution procedure in a future milestone.

Deployment flags, runtime paths, credentials, administrator authentication,
commercial delivery and analytics data use their existing separate boundaries.
The revision engine never consumes changes to the reserved sections as feature
switches.

## Draft and activation lifecycle

1. Create a draft from the current revision or import a portable document.
2. Save the draft with its current optimistic token. Each successful edit
   invalidates the validation state and gives the draft a new token.
3. Validate the entire document against the current profile files and compare
   it with the active revision. Validation records the verified fingerprints
   against the saved draft token.
4. Explicitly activate the validated draft. The backend revalidates the
   document and fingerprints, then acquires the SQLite write lock and rechecks
   both the active source revision and draft token inside the transaction.
5. The transaction inserts an immutable revision, moves the single active
   pointer, appends the audit event and consumes the draft. A failed operation
   rolls back all those changes.

The first successful activation wins when two sessions submit the same draft.
A stale request receives HTTP 409. A draft based on a superseded revision can
be discarded explicitly. Short contention retries apply only before a write
transaction, using the existing SQLite busy policy. Validation and profile
reads stay outside the write transaction.

Store connections enforce the revision and audit triggers for updates,
deletions and SQLite replacement writes. Each activation records an opaque
revision ID, canonical document and profile digest, description,
creation and activation timestamps, operator role and
source revision. Bootstrap records the private operator role. The current
single-administrator foundation gives browser mutations one administrator
identity. Persistent audit entries record draft creation, import, editing,
validation, discard, activation and rollback without copying draft contents.

## Runtime pinning and provenance

The active pointer and immutable revision are read together. Managed requests
validate the revision digest and pin the exact bytes recorded in its manifest.
Schema 1 reads files by basename from approved category directories and rejects
symlinks at the directories and file entries. Schema 2 reads immutable
content-addressed BLOBs and verifies the pinned engine and dependencies.
The read bytes must match the activated manifest. Each operation pins those
bytes with its commercial and catalogue models through the existing
operation-local context. Slicing copies the pinned bytes into its owned
temporary workspace and records the exact source and runtime fingerprints.
Activation during a quote only changes later operations.

Options, analysis and estimation each pin their own revision. Estimation
revalidates selections and computes machine compatibility again, so a change
after analysis cannot admit an obsolete selection. A customer with obsolete
options may need to reload the quote page. Profile changes or a missing store
produce a controlled unavailable response. The public API continues to
return its existing allowlisted quotation and capability fields.

Persisted snapshots record the managed revision ID using the existing
commercial schema-v3 foreign key, alongside the exact technical provenance.
Legacy snapshots and receipt contracts remain readable. Switching revisions
does not recalculate or rewrite persisted estimates or commercial events.
With managed profiles enabled, the same manifest resolves to the exact
immutable application-owned bytes. Legacy profile references still resolve
through the approved profile directory in schema 1. See
[Print profile management](PRINT_PROFILE_MANAGEMENT.md) for initialization,
qualification, immutable bundles and rollback.

## Rollback, import and export

A rollback validates the selected historical document against the current
supported schema and exact available profile bytes. It creates a new revision
with the selected document and a reference to the original revision.
The active source ID is checked in the write transaction. Intervening revisions
and audit entries remain available. A profile mismatch or stale source leaves
the current pointer intact.

The portable JSON envelope contains `format_version: 1`, `configuration`
and `profile_hashes`. Manifest keys are relative, such as
`processes/standard.json`. Export excludes credentials, customer records,
absolute deployment paths, local audit metadata and private database files.
Commercial price inputs are sensitive and require authenticated operator
handling. A compatible import requires the approved profile bytes to be
available locally and creates a draft. Saving a draft retains expectations
for previously recorded profile references. Schema 1 verifies files against
the approved profile tree. Schema 2 verifies the stored bytes and requires
calibration evidence for newly eligible profile combinations before activation.

## Administrative API

Routes are under `/api/admin/configuration` in the browser. The backend
applies the existing session dependency on reads and the exact trusted origin
and CSRF dependency on mutations. Responses use `Cache-Control: no-store`.
JSON request bodies are limited to 128 KiB and duplicate keys, unknown
fields and invalid versions are rejected. The existing Nginx API rate limits
also apply to rapid sequences of administration requests. Reload the current
state after a limit response before deciding whether to repeat a mutation.

| Method and suffix | Operation |
| --- | --- |
| GET root and `/active` | Active revision and draft, or active metadata only |
| GET root with `?editor=true` | Also return the active configuration and bounded installed filament profile choices |
| GET `/compare?draft=…` | Compare a saved draft token with its active baseline |
| GET `/history` | Revision and audit history with separate bounded offsets and page size |
| GET `/export?revision=…` | Export a selected revision or the active revision when omitted |
| POST `/draft`, PUT `/draft` | Create from `active_id` or update with the current `token`. `structured: true` checks the complete candidate before saving |
| POST `/validate`, `/activate`, `/discard` | Act on a saved draft `token` |
| POST `/import` | Create a draft from a versioned `document` and `active_id` |
| POST `/rollback` | Restore `revision_id` with expected `active_id` |

## Deployment and next milestones

Before an approved activation, qualify the authenticated HTTPS ingress,
private volume access, restart and backup recovery, storage headroom, profile
availability and concurrent quotation and activation on the actual volume.
Keep consistent private backups of the SQLite database and profile tree.
Restrict read access to exported pricing files and maintain separate session,
commercial and analytics backups. An installation restore must verify that
the active revision and approved profile fingerprints match before reopening
ingress.

## Structured editing

Machines, Materials and Pricing work on the same draft document and token.
Without a draft the pages display the active configuration. **Save to draft**
preserves the other sections and checks the whole candidate and its installed
profiles before updating the saved draft. A failed check preserves the previous
saved draft. The explicit validation step records the profile fingerprints and
issues a new token. Configuration History compares the draft with the active
revision and owns activation and rollback. A stale token returns HTTP 409.
The form keeps the local edits visible while the operator decides whether to
reload and reapply them. The forms preserve the existing configuration kind
and display demonstration status prominently.

### Machines and operating costs

Machines have a stable ID, display label, public pricing name, build volume and
nozzle diameter in millimetres. The selected default has first preference when
eligible and the priority controls order the other candidates. Operational
availability is independent of profile readiness and quotation permission.
A machine is eligible for automatic quotes when it is operational, profile
ready and permitted to quote. Validation checks the approved printer envelope,
nozzle and the material and quality compatibility of ready machines.

A new machine can be saved offline without a profile. Duplication copies
technical inputs and costs and starts offline with readiness and quoting off.
Printer profile selection includes the current configuration references and
installed managed versions when enabled. Keep retired machine records and disable them if needed.

Machine costs use EUR for purchase and residual values, hours for lifetime,
EUR/h for maintenance, watts in the form for average operating power,
and minutes for setup per job and post-processing per piece. The document
stores average power in kilowatts. The display calculates these indicators
locally from the edited values and shared draft rates.

| Indicator | Calculation |
| --- | --- |
| Depreciation per hour | max(purchase cost − residual value, 0) ÷ lifetime hours |
| Maintenance per hour | Entered maintenance rate |
| Electricity per hour | Average power in kW × electricity rate in EUR/kWh |
| Machine operating cost per hour | Depreciation + maintenance + electricity |
| Setup labour per job | Setup minutes ÷ 60 × labour rate |
| Post-processing labour per piece | Post-processing minutes ÷ 60 × labour rate |

The hourly machine total excludes materials, labour, failure allowance,
margin and the minimum order. Values are rounded for display only.

### Materials and global rates

Materials have a stable profile-matched ID, customer-facing label, EUR/kg
purchase cost, filament profile and a selection of existing printing qualities.
The default quality must stay supported by the default material. Addition
and duplication require an installed filament profile for an unused ID.
Profile choices show approved-directory basenames and material IDs, subject
to a bounded scan. Saving verifies profile contents and compatibility with
ready printers. Density and physical properties stay in the technical profiles.

Pricing uses EUR only. It sets electricity (EUR/kWh), labour (EUR/h),
failure and margin (percentages from 0 to less than 100) and minimum order (EUR).
The pricing engine divides materials and machine operating costs by
`1 − failure rate`, then adds setup and post-processing labour once.
It divides expected cost by `1 − target margin` to obtain the selling
price before applying the minimum order. A target margin is a share of the
selling price. A markup is a share of cost.

MM-011D adds [versioned profile bundles](PRINT_PROFILE_MANAGEMENT.md),
protected installation and technical qualification. MM-011E adds typed
analytics preferences and read-only integration status. The preferences follow
the shared draft, audit and revision lifecycle. The deployment remains the
runtime authority and integrates the approved values for both API and worker.
Private paths, destination bindings and credentials stay outside configuration
exports. MM-011F adds storage preferences and protected runtime and audit
views. Storage proposals stay in the shared revision workflow. Applying new
limits requires a separately approved deployment and allocation checks.
[Storage and security administration](STORAGE_AND_SECURITY_ADMINISTRATION.md)
Review the [revision and audit capacity procedure](STORAGE_AND_SECURITY_ADMINISTRATION.md#security-sessions-and-audit)
before preparing an activation or rollback close to a limit.
The existing release gates remain in the [roadmap](ROADMAP.md).
