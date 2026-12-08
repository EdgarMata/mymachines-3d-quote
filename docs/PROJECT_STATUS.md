# Project status — 2026-12-08

## Current baseline

- **Implemented.** The quotation engine, optional commercial features and
  MM-011A through MM-011F are complete at development level. The MM-011G.1
  preflight plan is committed. MM-011G.2A read-only inventory is complete.
  Isolated qualification and the consolidated private deployment are pending.
- **Validated.** The MM-011F implementation baseline is commit
  `a9b6afa790f25adcf796b64c0ccc90bd39818baa`. Local validation is recorded below.
  The AMD64, ARM64 and Odoo addon and commercial delivery jobs all passed.
  [Continuous Integration run 47510414057](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47510414057)
- **Deployed.** Production remains on the previously approved private quote
  and CRM rollout with the approved email templates installed privately.
  Public commercial forms, transactional email and analytics remain disabled.
  Public launch requires separate qualification and approval.
  [Roadmap](ROADMAP.md)

## MM-012 — manufacturing STL attachment delivery

- Implemented private, resumable STL transfer from the retained manufacturing
  request into a standard Odoo CRM attachment. Integrity is checked by size
  and SHA-256. Delivery receipts prevent recreation after downstream removal.
- Added worker regression coverage for a lost chunk response and Odoo
  coverage for attachment visibility during opportunity creation and
  promotion. The 50 MiB worker transfer passed locally with a synthetic
  XML-RPC destination. Live Odoo and gateway acceptance remain pending.

## OPS-RESOURCE-001 — development resource governance

- Added permanent resource governance, a read-only preflight utility and
  focused tests. Development work uses impact-based validation and retains
  the applicable final integration and release checks.
  [Development resource guide](DEVELOPMENT_RESOURCES.md)
- Five synthetic tests passed. A live WSL check verified Windows and Linux
  space independently and blocked a heavy budget and a missing bulk path.
- Reviewed the project validation harnesses and inventoried the existing
  operational artifacts by read-only metadata. Detailed measurements and
  artifact dispositions remain operator evidence. Existing artifacts,
  Docker resources and host settings were preserved. Any cleanup, transfer
  or VHDX maintenance requires separate approval.
- MM-011G.2C remains the next functional deployment qualification. Its
  off-host strategy and separate execution approval remain in effect.

## MM-011G.2C — off-host ARM64 qualification proposal

- Prepared a standalone ARM64 preflight workflow (`arm64-preflight.yml` and
  `tools/qualification/preflight-arm64.sh`) that can be integrated into `main`
  independently of the proposed Nginx 1.30.8 update and candidate workflow.
  Preflight checks native ARM64 host/daemon architecture, Docker API/Buildx,
  `save/load --platform` CLI flags, isolated bridge gateway (explicit isolated
  probe or `--no-probes`), required tools, non-interactive `sudo`, cgroup v2
  `memory.peak` and deduplicated physical storage pools across Docker root,
  `RUNNER_TEMP`, `/tmp` and `GITHUB_WORKSPACE`.
- Prepared the focused candidate rehearsal and offline inventory scan
  (`qualification.yml`, `native-arm64.sh`, `max-stl.sh` and
  `scan-inventories.sh`). The candidate job uses a dedicated Buildx builder
  removed after loading the three final images, controls `TMPDIR` and per-phase
  timeouts inside the 90/45-minute job limits, verifies image IDs and retains
  checksummed SPDX inventories, OrcaSlicer/Nginx/Alpine metadata and
  service-labelled peak memory. The public scan job retains only `database.json`,
  an aggregate `summary.json` (with explicit scope limitations) and `SHA256SUMS`,
  without publishing detailed vulnerability findings publicly. Exact restricted
  binary retention and private detailed vulnerability triage need separate
  approved paths.
- Proposed a digest-pinned Nginx 1.30.8 frontend base. Both native base
  manifests and their installed Alpine package metadata were checked.
  Separate NPM maintenance remains required. Exact deployment scans,
  licensing, complete native recovery and production acceptance remain open.
- Local workflow lint, shell and Python syntax, and the four Compose
  renders passed. Five focused worker tests passed on a persistent AMD64
  bind. The context check excluded 28 private canaries. The full local
  frontend build timed out in the Node build stage. An AMD64 runtime
  fixture using the previously built static bundles verified Nginx
  1.30.8 startup and passed 19 proxy regressions.
- The new 50 MiB harness passed on a Docker-managed ext4 volume with
  real OrcaSlicer, byte-for-byte retention, atomic capacity rejection
  and the held synthetic email at zero attempts. The earlier WSL bind
  attempt produced a durable request without a JSON response. A direct
  volume mount completed the same assertions with the existing limits.
- Hosted ARM64 candidate qualification passed in
  [Qualification run 47926410294](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47926410294)
  on commit `2a331b5` after normal CI passed in
  [CI run 47925549126](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47925549126).
  Private Grype `0.122.1` (DB `v6.1.10`) triage and qualification artifacts
  were preserved outside Git. Targeted remediation on the remediation branch
  switches `frontend/Dockerfile` to digest-pinned `nginx:1.30.8-alpine-slim`
  with targeted Alpine 3.24 upgrades (`zlib`, `libssl3`, `libcrypto3`,
  `busybox`), pins `python:3.13-slim` with targeted Debian `trixie-security`
  OpenSSL upgrades (`3.5.10-1~deb13u1`) in `backend` and `worker`, adds an
  unobtrusive AGPL-3.0 source/license footer pinned via `VITE_SOURCE_REVISION`
  to both public and admin interfaces, and completes `THIRD_PARTY_NOTICES.md`
  (including verified MIT license for `webgl-constants 1.1.1`). Runtime
  verification, final security acceptance, NPM/TLS maintenance, private ARM64
  image retention and production deployment remain pending.
  [Workflow, artifact and acceptance plan](MM011G_DEPLOYMENT_QUALIFICATION.md#mm-011g2c-off-host-arm64-qualification)

## MM-011G.2B — isolated AMD64 qualification

- The inventory and completed credential rotation were published as a
  documentation-only update in commit `f57a81b`.
  [CI run 47531924220](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47531924220)
- Built the frontend, API and worker on AMD64 and used writable ext4-backed
  storage. Production and external delivery services stayed outside the test
  networks. Verified real OrcaSlicer configuration and profile activation,
  exact-byte rollback, workspace recovery and persistent SQLite contention.
- The isolated HTTPS candidate passed private ingress, trusted forwarding,
  session cookies, Origin and CSRF, login rate and body limits, and production
  feature gates. The synthetic TLS setup models the required proxy behavior.
  The actual deployed NPM configuration needs separate qualification.
- The 50 MiB synthetic manufacturing upload stored the exact payload. A
  separate constrained database run returned the expected capacity rejection
  on the second insert and preserved the first request. The high-cost 49-part
  real slice hit the existing deadline. Native ARM64 resource and artifact
  qualification remain open.
- The disposable Odoo worker recovered a committed delivery after a lost
  response without submitting it again. The focused run passed with its
  original timeouts and assertions after an initial run failed. The isolated
  SQLite restore also verified the administration, configuration, analytics
  and commercial schemas, exact profile data and the retained 50 MiB STL.
- Restored the matching synthetic Odoo PostgreSQL database and filestore.
  The restored worker found the committed receipt for an ambiguous lease by
  lookup alone and held a changed destination for review. A receipt created
  after the checkpoint stayed in the original environment. Revoked restored
  administration sessions. The previous application revision produced the
  same real quote in legacy JSON mode, and its worker opened a copy of the
  restored commercial schema 3.

## MM-011G.2B — native ARM64 qualification stopped on shared storage

- The I/O safeguard stopped an isolated native build during backend
  dependency installation. The laboratory storage shared a physical pool
  with production. Health probes stayed within the approved baseline.
  Operational measurements and recovery evidence are held in the
  restricted operator record.
- All three jobs passed in CI run `47531924220`. Its ARM64 frontend and
  backend inventories are available. No deployable candidate image set
  was retained there or produced on the qualification host.
- Native runtime measurements, exact NPM trust, coordinated recovery
  and exact-artifact security and license review remain open. Resume on
  a separate native ARM64 host with writable ext4 and independent storage.
  MM-011G.3 remains blocked.
  [Qualification results and maintenance proposal](MM011G_DEPLOYMENT_QUALIFICATION.md#qualification-results)

## Operational maintenance — Odoo worker API key rotation

- Rotated the production CRM worker's RPC-only key for the same Portal
  identity on 2026-12-05, keeping the installation scope, gateway, destination
  binding and temporary lifetime policy. The replacement uses the existing
  worker-only mount. Its exact expiry is in the restricted operations record.
- Authenticated an existing CRM receipt lookup over the private HTTPS route
  before resuming the worker. The existing worker was healthy 26.4 seconds
  after the pause request. Verified the new bind mount, revoked only the old
  key, and repeated the receipt lookup from the live worker. Removed the
  temporary protected recovery copy.
- Both CRM receipts and all three sent email receipts were preserved,
  including the original mail content, Message-IDs and policies. Both held
  email events remained unattempted. No new CRM records, contacts, receipts
  or mail queue entries were observed during the window. Quote, Odoo and
  unrelated services stayed running.
- Track the next expiry and obtain separate approval for its renewal. The
  isolated qualification and existing activation requirements remain pending.
  [Credential rotation procedure](MM011G_DEPLOYMENT_QUALIFICATION.md#separate-odoo-api-key-rotation)

## MM-011G.2A — read-only production inventory

- Confirmed the private quotation stack on native ARM64 with OrcaSlicer
  2.4.2, a healthy delivery worker and Odoo 18 with addon `18.0.2.0.2`.
  Two CRM receipts match across the source and destination. Three email
  receipts have native state `sent`, and both historical email events remain
  held. The inventory used metadata and aggregate checks without enabling
  features or initiating delivery.
- Confirmed external HTTPS and the existing authentication gate. The inner
  HTTP proxy rewrites the upstream scheme to HTTP. Explicit edge header
  normalization, trusted proxy peers and bounded login buffering must be
  qualified before enabling administration.
- Commercial SQLite remains at schema 3 on persistent local storage.
  Observed headroom supports isolated testing of the proposed defaults.
  Persistent contention, peak writes and real slicer resource usage remain
  unqualified, as does a combined restore of all target stores and associated
  destination evidence. Existing backup and earlier restore evidence are
  available for comparison.
- Verified the then-current credential expiry date of 2026-12-16 through
  Odoo metadata. The separate rotation is recorded above. The
  [isolated qualification procedure](MM011G_DEPLOYMENT_QUALIFICATION.md#mm-011g2b-isolated-qualification-procedure)
  is authorized. The inventory made no production changes.

## MM-011G.1 — consolidated deployment preflight

- Verified the documentation baseline `ef8df04f1d577296ab584d690463db84f9c6e10f`
  against the GitHub `main` ref and confirmed CI on the approved implementation.
  Validated local Compose rendering for development and production, each with
  and without the delivery overlay using placeholder inputs.
- Prepared the [private deployment qualification plan](MM011G_DEPLOYMENT_QUALIFICATION.md)
  covering artifacts, restricted administration ingress, storage and profile
  migration, recovery and reconciliation, and a staged rollout. The inner
  Nginx HTTP listener's scheme forwarding requires qualification with the
  actual outer TLS terminator and ASGI proxy trust before enabling administration.
- The documentation-only preflight was published as commit `9590327`.
  [CI run 47515619339](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47515619339)

## MM-011F — storage, security and audit administration

- The protected Storage page reports main files, allocated and reusable pages,
  sidecars, filesystem headroom and the manufacturing and profile payloads
  already included in their databases. The temporary workspace census is
  bounded. Existing retention and recovery mechanisms protect in-flight work
  and unresolved delivery evidence. The panel reports process-local cleanup
  evidence and leaves backup verification and exceptional maintenance to the
  private operator procedure.
- Development defaults support a 50 MiB upload, a 256 MiB aggregate
  manufacturing payload budget, a 512 MiB commercial main-file budget and
  a 90-day manufacturing retention period. Explicit values keep their
  authority. Incompatible values block new manufacturing capture without
  blocking anonymous quotations. The defaults do not authorize deployment.
- The shared draft supports optional storage preferences without changing
  the configuration document v1 digest for existing revisions or migrating
  any SQLite schema. Applying an approved proposal requires coordinating
  startup settings and verifying allocation, retained data and headroom.
- Security shows the effective backend controls, aggregate administrator
  sessions and paginated immutable configuration operations. The private
  operator commands remain authoritative for provisioning and revocation.
  Production release gates and the separate Odoo credential lifecycle
  continue to apply.
- The writable-volume regression run passed 80 tests. An exact 50 MiB
  synthetic STL passed upload and manufacturing capture. A second capture
  against a 64 MiB page budget failed atomically and preserved the original
  BLOB and request records. All 30 frontend tests passed and the production
  Docker images built locally. Eight targeted checks passed on the final
  backend image. Chromium verified the legacy capacity warning, exact shared
  draft edits, session counts and audit history. Seven synthetic Light, Dark
  and mobile previews remain outside Git.
- The complete Docker integration procedure passed against the final images.
  It excluded all 28 private context canaries, verified production startup
  isolation and passed all 11 Nginx tests. Real OrcaSlicer quotes reproduced
  the synthetic pricing update and rollback of EUR 10, EUR 27.25 and EUR 10.
- The final review verified that the two local filesystem views share the same
  available space, added approaching-capacity warnings and bounded workspace
  recovery to 128 entries per bucket per sweep. The corrected frontend passed
  31 tests and 39 focused backend tests passed. The full integration result
  above predates these focused review changes.
  [Storage and security administration](STORAGE_AND_SECURITY_ADMINISTRATION.md)

## MM-011E — integrations and analytics administration

- The protected Integrations page shows effective development capabilities and
  aggregate CRM, customer email and internal email queue states. Odoo email
  acceptance means durable queue placement. SMTP and inbox evidence remain
  with Odoo and the relay. The application cannot verify the worker heartbeat,
  credential provisioning or live connectivity.
- The protected Analytics report and Dashboard show retained consented
  activity, with UTC intervals, version 1 counts and nullable activity ratios.
  Reporting can distinguish disabled collection, missing storage and empty
  results. Reports have bounded execution time and remain read-only.
- The shared draft supports independent analytics and campaign attribution
  preferences, up to 32 approved campaign tuples, retention and storage
  limits. An active revision supplies reviewed non-secret values for an
  approved, coordinated API and worker deployment. Effective runtime settings
  still come from startup provisioning. Production public collection and
  delivery restrictions remain in force.
- Configuration SQLite remains at version 2, the configuration document at
  version 1, commercial SQLite at version 3 and analytics SQLite at version 1.
  Existing configuration revisions and commercial records keep their
  original history. Worker credentials, installation bindings and private
  storage paths stay outside portable revisions.
- The five focused reporting and configuration tests passed against the final
  backend image with a writable Docker volume. The frontend passed 26 tests.
  Both Docker images built successfully, including TypeScript and Vite.
  The pinned OrcaSlicer regression preserved the in-flight configuration
  and historical receipt, with synthetic prices of EUR 10, EUR 27.25 and
  EUR 10 across activation and rollback.
- The complete `run_commercial_checks.py` procedure passed against the final
  implementation images. It excluded all 28 private context canaries, verified
  production configuration isolation, passed all 11 Nginx smoke tests and
  repeated the real OrcaSlicer pricing update and rollback without rebuilding
  the backend.
- Chromium verified protected reports, the shared draft, generated campaign
  URLs and Dashboard totals with synthetic data. Eight Light, Dark and mobile
  previews are available outside Git.
- The final review added exact day and MiB display and input conversions with
  smaller units for irregular values. Production browser analytics stays
  gated and reports flag omitted campaign groups. All 29 frontend tests and
  12 focused backend tests passed. The full integration result above predates
  these focused review changes.
- Live diagnostics need a safe worker-side status mechanism. All existing
  production, email relay and public privacy release gates remain pending
  wherever they have not been independently satisfied.
  [Administration](ADMINISTRATION.md) · [Commercial analytics](COMMERCIAL_ANALYTICS.md)

## MM-011D — managed OrcaSlicer profiles

- The optional private profile library uses an explicit configuration-store
  migration from SQLite schema 1 to 2. The configuration document stays
  at version 1 and the commercial database stays at version 3.
- Supported JSON presets create immutable versions and share content by
  SHA-256. The active revision, draft, history and estimate provenance
  retain their previous records. Missing historical bytes remain unavailable.
- Installation, catalogue associations, controlled calibration, export and
  retirement use the protected configuration API. Existing revision
  validation and activation require exact combination evidence for new
  managed references. OrcaSlicer remains pinned at 2.4.2.
- The protected calibration and real estimate checks passed with the
  pinned engine. A process change from 0.20 mm to 0.28 mm changed a
  synthetic quotation from 60 layers and 625 seconds to 43 layers and
  466 seconds. An estimate already in flight kept the original inputs,
  and rollback restored the original statistics.
- The local management and administration regression run passed 29 tests.
  All five profile-specific tests also passed against the final field policy.
  The frontend passed 23 tests.
- Docker integration passed the complete configuration-isolation, HTTP
  contract and pricing rollback procedure. All 11 Nginx tests passed and
  all 28 private context canaries were excluded. Chromium verified the
  protected import, draft association, calibration and activation flow.
  Seven synthetic Light, Dark and mobile previews are kept outside Git.
- Final review limited grandfathering to exact profile combinations in
  previously activated revisions, preserved legacy basenames and guarded
  the engine record and final retirement with SQLite triggers. Eight
  focused tests passed on the rebuilt image, including replacement protection,
  schema-1 compatibility and the original real slicing and rollback sequence.
  The Docker context check again excluded all 28 private canaries.
- Production qualification remains pending. The initial import policy is
  limited to approved 0.4 mm Prusa-family CLI presets and compatible complete
  filament and process presets. Existing release gates remain in force.
  [Print profile management](PRINT_PROFILE_MANAGEMENT.md)

## MM-011C — structured Machines, Materials and Pricing administration

- The three operator pages edit one shared draft. Structured saves check
  the complete candidate and its approved profiles before changing the
  draft. Explicit validation records the verified fingerprints. Activation
  and rollback remain in Configuration History.
- Machines include stable IDs, dimensions, nozzle, default and priority
  controls, separate availability and profile flags, costs and live cost
  indicators. Materials use matching installed filament profiles and
  catalogue qualities. Pricing edits the existing EUR inputs and
  distinguishes the failure adjustment, target margin and minimum order.
- The configuration and commercial SQLite schemas remain at versions 1
  and 3. Development checks used synthetic data. The management and
  administration suites passed 24 tests on a named Docker volume, and
  the frontend passed 21 tests.
- Both Docker images built locally. The complete configuration-isolation,
  HTTP contracts and price rollback check passed with all 11 Nginx tests.
  The pinned OrcaSlicer image reproduced the synthetic EUR 10.00,
  EUR 27.25 and EUR 10.00 pricing sequence.
- Chromium exercised priority changes, machine duplication, material
  addition, invalid input, navigation protection, a two-session draft
  conflict, repair of invalid draft references and explicit activation.
  Seven Light, Dark and mobile screenshots use synthetic data and are
  kept outside Git.
- Final review made the Pricing validation summary follow the current
  field values and guarded pending rollback confirmations against newer
  unsaved local edits. All 22 frontend tests passed, including the
  summary regression. Chromium confirmed both corrections, and the
  rebuilt frontend passed the Nginx bundle and deep-link smoke test.
- Production qualification and public release gates remain pending.
  Approved profile installation and immutable profile bundles are part
  of MM-011D. [Configuration management](CONFIGURATION_MANAGEMENT.md)

## MM-011B — versioned configuration management

- Implemented explicit JSON bootstrap, an optional private revision store,
  optimistic drafts, atomic activation, immutable history, audited rollback
  and protected import/export. Administration exposes a bounded JSON editor
  and active revision information. Management defaults to disabled.
- Managed estimates pin one active pricing and catalogue revision and the
  verified profile bytes. The commercial schema stays at version 3 and
  preserved estimates retain their recorded values and provenance.
- Nine management tests passed on a named Docker volume, including real
  OrcaSlicer prices of EUR 10.00 during activation, EUR 27.25 for the next
  estimate, and EUR 10.00 after rollback. The historical estimate stayed
  unchanged. The managed active pointer and rollback provenance survived
  backend container recreation.
- Local regression checks passed 120 backend tests, all 27 restricted worker
  tests, all 17 frontend tests and the production frontend build. Chromium
  exercised draft editing, validation, comparison, activation and rollback
  through the authenticated interface. Light and Dark previews use synthetic
  values and are kept outside Git.
- The complete Docker configuration-isolation, HTTP contracts and price
  rollback check passed before final review, including all 11 Nginx tests.
- Final review enabled recursive triggers on configuration-store connections
  so SQLite replacement writes also enforce revision and audit immutability.
  The rebuilt backend passed 22 management and administration tests on a
  named Docker volume, including the replacement regression and real
  OrcaSlicer activation and rollback. The Docker context check admitted the
  required build inputs and excluded all 28 private canaries.
- Production qualification remains pending. MM-011C uses the same draft
  API for structured forms. MM-011D owns immutable profile bundle management.
  Existing public release, dependency security and SQLite contention gates
  remain in force. [Configuration management](CONFIGURATION_MANAGEMENT.md)

## MM-011A — administration and shared appearance validated locally

- CI run `47315483314` failed to compile the frontend on AMD64 and ARM64
  because the root Docker context omitted the administration source and
  appearance script. The delivery job passed. The hotfix admits those
  inputs explicitly and adds Docker context and final-image assertions.
  The npm audit findings are tracked separately in the
  [dependency backlog](ROADMAP.md#frontend-npm-audit--2026-12-04).
- CI run `47317804112` passed the native builds and failed the static
  smoke test because it treated the appearance script as the quote bundle.
  The updated smoke test checks the appearance script and follows the
  bounded, same-origin Vite module graph to both applications. It also checks
  administration deep links and rejects HTML returned for scripts. The full
  CI configuration-isolation, HTTP contracts and price rollback step passed
  locally on AMD64 with the pinned OrcaSlicer image. All 11 Nginx checks passed
  and the synthetic price returned from EUR 27.25 to EUR 10.00.
- CI run `47322136804` passed AMD64 and ARM64 and exposed SQLite lock
  contention in the delivery job on tmpfs. With a writer holding a lock, a
  schema-v3 reader reproduced `SQLITE_BUSY` at the redundant schema
  `BEGIN IMMEDIATE`. Current-schema connections now skip that transaction.
  Initialization and upgrades still acquire the write lock and recheck the
  version before migrating. A named Docker volume also reproduced contention
  during page-budget setup and legitimate write-lock acquisitions. Connection
  setup and write-lock acquisition for migrations and the outbox now allow
  up to six attempts for `SQLITE_BUSY` before a transaction begins, keeping
  the 100 ms SQLite timeout per attempt. Transaction bodies, commits and RPC
  calls retain their existing handling.
- The unchanged competing-worker test passed 50/50 repetitions on restricted
  tmpfs both before and after the hotfix. On a named Docker volume it passed
  0/50 before and 30/30 after. Additional concurrent initialization and
  reader tests passed 50/50 each on tmpfs and 10/10 each on the named volume.
  The exact restricted CI worker command and the named-volume worker suite
  both passed all 27 tests, including the original 21. The 60 snapshot,
  commercial request and analytics tests also passed, covering schema-v1
  migration alongside the worker's schema-v2 regression. Production storage
  remains a separate qualification.
- Added shared System, Light and Dark appearance, a responsive administration
  layout with ten routes and an authenticated dashboard. Unavailable metrics
  and planned sections are labelled. The public quotation flow keeps its
  existing pricing and provenance.
- Added private single-operator provisioning, scrypt verification, expiring
  server-side sessions, revocation, same-origin and CSRF checks, and bounded
  login attempts. The administration SQLite schema is version 1 and has a
  separate private storage path. Administration defaults to disabled.
- Local validation passed 30 focused backend tests, 17 frontend tests and
  the frontend production build. Chromium validation used a synthetic STL
  with real geometry analysis and a fixture estimate. It covered theme
  switching with a loaded model, consent and commercial form appearance,
  a shared preference across both areas, sign-in and logout, and mobile
  navigation. Seven screenshots were captured outside Git.
- The final review added server-side HTTPS enforcement, a reusable
  authenticated mutation dependency and a 256 KiB SQLite page budget.
  The login form sends credentials through its explicit JSON POST and
  excludes the password from native form submission. The focused backend
  and public contract suites passed 33 tests after the security changes.
- MM-011B can use this foundation for immutable coherent configuration
  revisions and atomic activation. Private ingress and deployment
  qualification remain pending. Existing commercial, security, privacy
  and public launch gates remain in force.
  [Administration architecture](ADMINISTRATION.md)

## MM-010E — commercial analytics and attribution foundation

- Added independent measurement and campaign choices in the synthetic
  development preview. The server gates both choices, binds approved
  attribution to the authorized estimate and records commercial conversions
  from committed requests and delivery receipts.
- Versioned event counts use a separately bounded private SQLite file.
  The operator CLI reports activity over a selected interval, optionally
  by campaign. Existing commercial schema and delivery contracts are
  compatible. Production collection and all provider integrations remain
  disabled. The report contract is available for future MM-011 integration.
  See [Commercial analytics](COMMERCIAL_ANALYTICS.md).
- The focused backend suites passed 88 tests with temporary SQLite
  storage in memory. The existing worker lease concurrency test exhausted
  its short lock wait on the local container filesystem before and after the
  change. All 14 frontend tests and the build passed. The browser
  observation test verifies opt-out and omission of the page referrer.

## MM-010D.5 — private template deployment complete

- Deployed addon `18.0.2.0.2` and approved template version 2 from the
  approved commit after all three CI jobs passed. The PostgreSQL and
  filestore archives passed verification, including all 1,402 referenced
  files. The recovery point retains the previous addon. Both Odoo portals
  passed HTTPS checks within 26 seconds of the Odoo stop.
- The quotation application, CRM worker and authenticated private RPC
  passed their checks. The original CRM opportunity and both CRM receipts
  matched their baseline. The three delivered email receipts, Message-IDs
  and stored bodies matched their pre-upgrade records. The two historical
  email events remained held with zero attempts. There were no unresolved
  admitted email events and no new quote email submissions.
- The production registry loaded the scoped SMTP privacy hook. The
  preserved email profile computed the expected version 2 policy
  fingerprint. Pin that fingerprint in the private worker before any
  approved future email admission. Email delivery and commercial forms
  remain disabled.
- Functional development of MM-010D is complete. It delivered independent
  customer and internal notifications, durable queue acceptance and
  reconciliation, scoped SMTP logging privacy, and private deployment of
  the approved redesign. The maintainer confirmed receipt of the three
  original transactional messages.
- Production relay privacy and access, controlled synchronous SMTP
  rejection, Gmail and Outlook rendering of version 2, mailbox ownership
  verification, public email abuse controls, automated admission, final
  VAT and commercial pricing approval, and the MM-013 design refinement
  remain required before the relevant public features are activated.
  MM-010E and MM-011 development may proceed independently.

## MM-010D.4 — transactional email branding validated locally

- Addon `18.0.2.0.2` and template policy version 2 share a MyMachines
  wordmark, frontend colours, tagline and contact footer. The estimate
  highlights price, the manufacturing confirmation highlights receipt,
  and the internal notification organizes the request for review.
- Six focused addon tests passed, including both MIME alternatives,
  escaping, optional fields, numeric formatting and reconciliation of
  receipts from the previous policy. Synthetic previews passed desktop
  and narrow Chrome layout checks. Gmail and Outlook rendering of the
  redesigned templates still requires client verification.
- At the time of this review, production used the previous addon. The
  maintainer confirmed receipt of all three pre-redesign emails. Production relay privacy and
  controlled SMTP rejection, final VAT and commercial pricing policy,
  public email ownership verification and abuse controls, and automated
  admission of legitimate public requests remain open.

## MM-010D.3C — three controlled SMTP submissions completed

- Verified the saved production mail profile and pinned its policy in a
  one-off run of the existing worker image. Two new synthetic requests used
  a separate private SQLite queue, with CRM delivery disabled in that run.
  Exactly three email receipts were accepted by Odoo, one per expected role.
- A verification error held the three native queue records before the mail
  cron attempted them. After confirming that no submission had occurred,
  submitted the same records once. All three reached native `sent` and
  reconciled over authenticated RPC with distinct Message-IDs. The maintainer
  confirmed receipt of all three emails. The standard
  CRM worker, original CRM receipts and two historical held events were
  preserved. The mail profile and worker email delivery are disabled again.
- The log scan found no test recipient or body markers or SMTP traces. The
  one-off Odoo send did not retain SMTP INFO diagnostics. Odoo's calculated
  envelope matched the expected routing. The effective relay envelope and
  relay log privacy await operator verification. A separate
  authorized synchronous rejection test on the relay is still required.

## MM-010D.3B — production addon upgraded with email disabled

- Upgraded only the Odoo addon to `18.0.2.0.1` from the approved commit.
  Verified the matching PostgreSQL and filestore archives and all 1,402
  referenced files. Preserved the previous addon with the recovery point.
  Both Odoo portals passed HTTPS checks within 27 seconds of the Odoo stop.
- The quotation application and CRM worker passed their health checks and
  the private authenticated RPC lookup passed. The original CRM opportunity
  and both receipts matched their baseline. The two historical email events
  remained held with zero attempts. The email profile and worker delivery
  remained disabled, with no quote email receipts or messages in Odoo.
- Verified the privacy hook with the production registry and confirmed the
  restarted service loaded its registry. The installed custom mail addon
  rewrites Return-Path for the proposed sender domain. Its reviewed mail
  overrides contain no logging calls. Native failure records and relay logs
  still require access and retention review before a controlled send.
- Controlled activation still requires an approved profile and test inbox,
  relay operator access and an approved rejection mechanism. Plan three
  accepted messages in the first window and the rejection in a separate
  rolling-hour window. Production SMTP behaviour and relay log privacy
  remain unverified. See [Transactional email](TRANSACTIONAL_EMAIL.md).

## MM-010D.3A — scoped SMTP log privacy verified locally

- Addon version `18.0.2.0.1` uses the existing email receipt to identify
  quote mail in Odoo's native sender. Protected logs retain the queue ID,
  outcome, fixed failure category and validated SMTP status when available.
  Native queue failure fields remain available to authorized operators.
- On the isolated Odoo `18.0-20261124` and PostgreSQL 16 containers, all 13
  addon tests and the authenticated CRM XML-RPC scenario passed, including
  five concurrent replay cases. A loopback SMTP sink verified multipart
  delivery, safe diagnostics for a 550 recipient rejection and a 421
  connection rejection, and no retry after a disconnect during submission.
  The mixed and concurrent queue tests verified that ordinary mail kept
  its diagnostics and a caller-supplied context flag could not enable the
  filter. Replaying a failed quote email returned the same queue record.
- A disposable upgrade from `18.0.2.0.0` preserved the disabled profile,
  CRM and email receipts, and the IDs, Message-IDs, failure reasons and
  states of four historical mails. Five focused worker tests also passed,
  including preservation of held SQLite events during migration.
- Production email remains disabled. Before activation, approve the sender
  profile and a controlled inbox, and verify one acceptance and one forced
  rejection against the effective Odoo and relay logs, including forwarded
  copies. Confirm envelope routing, bounce handling, access and retention.
  See [Transactional email](TRANSACTIONAL_EMAIL.md#relay-verification-before-activation).

## MM-010D.2 — private deployment complete with email disabled

- Deployed the approved ARM64 application and worker and upgraded the Odoo
  addon to `18.0.2.0.0` after verifying matching database and filestore
  archives and a consistent SQLite v3 recovery point.
- Preserved the existing CRM opportunity, both receipts and both held email
  events. The worker and application passed private health checks. Production
  email delivery, public forms, analytics and marketing remain disabled.
- An isolated loopback SMTP sink accepted all three multipart messages.
  A controlled rejection recorded recipient data and the raw relay reply
  in the native Odoo failure log. Private email activation remains blocked
  pending scoped log privacy remediation and approval of the mail profile
  and controlled test delivery.

## MM-010D — transactional email implementation

- Added three English transactional templates and an optional Odoo native
  mail queue integration. The existing worker uses independent customer
  and internal leases and destination receipts. Queue acceptance and SMTP
  submission remain distinct.
- Email is disabled by default. Private admission requires a reviewed
  request and a pinned administrator mail profile with approved recipients.
  Existing held events are ineligible for automatic delivery. Unresolved
  admitted messages hold their source evidence.
- The isolated Odoo suite passed 13 tests and the focused Docker worker
  suite passed 21. Authenticated RPC accepted all three messages into the
  native queue, and the controlled mail sink verified HTML and plain-text MIME.
- Production email settings, forms and historical events were not changed.
  Private activation requires a scoped sender/relay review and controlled
  sink validation. See [Transactional email](TRANSACTIONAL_EMAIL.md).

## MM-010C — private Odoo integration accepted

- Upgraded the production addon to `18.0.1.0.1` from the approved correction
  after verifying a fresh database and filestore recovery point.
- Reconciled and replayed the original synthetic manufacturing event. The
  same lead became an opportunity with its CRM stage, notes and contact
  association preserved. Both Odoo receipts matched their source events and
  both email events remained held with zero attempts.
- Verified the private worker, the existing quote deployment and both Odoo
  portals. The recovery produced no email or external webhook action.
  Public commercial forms, email delivery, analytics and marketing remain
  disabled. Key rotation and queue monitoring remain operational tasks.

## MM-010C.3C.4-FIX — CRM promotion with active automation

- Reproduced the Portal read denial on the matching Odoo image in two
  independent RPC transactions. The promotion savepoint flushed a deferred
  `lead_properties` computation in the restricted RPC environment. Native
  automation read the old field value before evaluating any action. An
  active, action-free stage rule reproduced the error. The neutralized
  validation database had its CRM automations disabled.
- Version `18.0.1.0.1` flushes the bound lead in the existing scoped CRM
  context before the savepoint closes. Nine addon tests, authenticated RPC
  tests with active automation and 17 focused worker tests passed.
- Upgraded the isolated copy and reconciled the same failed manufacturing
  event with its original request identity and payload. The same lead became
  an opportunity, both receipts reconciled, and duplicate delivery preserved
  the manual stage, notes and contact. Portal access and company isolation
  checks passed. Production upgrade and replay still require approval.

## MM-010C.3C.4 — production worker validation stopped

- Provisioned a time-limited key for the dedicated Portal account and verified
  the private HTTPS route, container health, and an empty production outbox
  before generating synthetic requests through the estimate and capture
  services. Public commercial forms and email delivery stayed disabled.
- A synthetic estimate request created one CRM lead and an Odoo receipt.
  The manufacturing request for the same estimate failed authorization during
  promotion. Odoo logged a CRM read ACL denial. The worker is stopped, the
  original automation filter has been restored, and the SQLite queue and
  Odoo receipt are preserved. Both email events remain held.
- The CRM audit confirmed one synthetic lead, no manufacturing receipt and
  no changes to unrelated CRM records. The production quote and Odoo services
  passed health checks. Investigate promotion with the production-equivalent
  automations before approving reconciliation or a worker restart.

## MM-010C.3C.3 — private RPC isolation and deployment recovery

- Validated certificate-verified HTTPS through a dedicated private RPC
  gateway. A worker-image probe reached the two approved Odoo POST endpoints
  and confirmed that other proxy destinations, direct service connections
  and alternate HTTP request targets were blocked.
- Updated the protected rollout procedure to stop after deployment failure
  and recovery. Eleven mocked scenarios passed. The production quote
  containers were not replaced and commercial delivery remains disabled.

## MM-010C.3C.2 — private HTTPS and quote rollout

- Deployed the approved ARM64 quote images with private SQLite schema 3
  storage. A synthetic estimate passed with real OrcaSlicer. Commercial
  request endpoints returned HTTP 404 and the delivery worker remains disabled.
- Verified the private HTTPS route to Odoo with certificate chain and hostname
  validation. The shared reverse proxy still serves other destinations on that
  route. Destination isolation and persistent network attachment remain
  prerequisites for worker activation.

## MM-010C.3C.1 — production Odoo addon installation

- Created and verified a fresh database and filestore recovery point during
  the approved Odoo maintenance window. The dump's attachment references
  matched the corresponding files and checksums.
- Installed `my_3d_quote` 18.0.1.0.0, restored Odoo service and configured the
  dedicated company-scoped CRM team, Portal account and installation mapping.
  Existing CRM data and global group settings passed the setup checks.
- API key provisioning, private delivery networking, quote rollout and worker
  activation remain separate approval gates.

## MM-010C.3B — isolated restore and integration validation

- Verified a matching database and filestore backup against its manifest, then
  restored both into isolated ARM64 services using matching Odoo and PostgreSQL
  images. All referenced attachment files matched the restored database checksums.
- The neutralized clone passed addon installation, scoped Portal authorization,
  lead creation and promotion, duplicate replay, and worker timeout
  reconciliation. Existing CRM, contact and company records compared unchanged.
- SQLite migration and the focused worker tests passed in the unprivileged
  ARM64 worker image. Validation resources are retained for review. MM-010C.3C
  production installation and activation require separate approval.

## MM-010C.2 — private Odoo delivery worker

- Implemented SQLite schema 3, atomic leases, immutable delivery payloads,
  destination-bound replay, retry scheduling and receipt lookup. Unresolved
  Odoo events hold their source data. The optional Compose worker is disabled
  by default and production forms remain blocked.
- A separate AMD64 CI job validates the worker image, focused tests and
  disposable Odoo integration. The existing native quote matrix is preserved.
- Local AMD64 verification passed 17 worker tests in the unprivileged image
  and 36 focused capture/storage regressions. Disposable Odoo 18 and
  PostgreSQL passed all nine addon tests, five concurrent XML-RPC scenarios
  and the worker end-to-end test. A deliberately lost reply after Odoo
  committed was reconciled from SQLite without resubmitting the request.
  Both Compose overlays validated.
- GitHub's filtered Actions listing returned no runs for `c165272`, but commit
  check runs and the [direct run](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/46931102017)
  confirm that its push CI completed successfully on AMD64 and ARM64.
- MM-010C.3 private qualification, deployment and activation remain pending.
  See [Commercial delivery](COMMERCIAL_DELIVERY.md).

## MM-010C.1 — Odoo 18 Community CRM addon

- Implemented the separate `my_3d_quote` addon with per-installation company and
  team routing, authenticated receipt/reconciliation RPC, and transactional CRM
  lead/opportunity creation, promotion and replay handling.
- Passed clean installation and nine addon tests on disposable Odoo Community
  18.0-20261124 and PostgreSQL 16.16 (AMD64). Five authenticated XML-RPC
  scenarios each sent four concurrent deliveries and confirmed one opportunity
  with two independently reconcilable receipts. Invalid credentials and direct
  CRM access were rejected.
- Existing frontend tests passed (11/11). The lightweight Python container
  passed 214/218 backend tests. The four real-slicer tests need the full
  backend image with OrcaSlicer and remain unverified on this workstation.
- The source application's production actions remain hard-disabled. MM-010C.2
  adds the dedicated outbound worker as described above. Email delivery and
  the private rollout remain separate. See [Odoo integration](ODOO_INTEGRATION.md).

## MM-010B.2 — local lead capture and commercial requests

- MM-010B.1 is committed/pushed as `5ef1a68`; no deployment or new native CI result
  is inferred here. MM-010B.2 adds optional responsive local preview forms after
  the estimate price, private lead records, durable email/Odoo events held at
  awaiting_integration, transactional manufacturing STL BLOBs and idempotent replay.
- Production is hard-gated: capabilities remain false and actions return 404 even
  if reserved provider switches are true. MM-010B.2 implemented local capture
  only. The private VPS stays on the separately recorded frontend/backend commits.
- Schema 1 migrates to 2 without losing snapshots. Only explicit manufacturing
  requests retain the exact authorized original STL; anonymous/email-estimate
  actions do not. Local preview defaults: 90-day request/file retention, 10000
  requests and 32 MiB aggregate file bytes, within the existing 64 MiB main DB cap.
  The aggregate budget cannot accommodate a maximum-size 50 MiB supported STL,
  even on empty storage: anonymous estimation still works, but manufacturing
  retention of a file larger than 32 MiB is rejected with 413. No storage limit
  is changed here. Validated configurable capacity and protected storage management
  are mandatory MM-011 requirements before public launch.
  Request privacy terms and marketing choices are recorded separately. The public
  notice version changes when retention terms change. See [Commercial requests](COMMERCIAL_REQUESTS.md).
- Final local AMD64 validation: baseline 194 backend tests passed; the reviewed
  backend image passes 218/218 (194 preserved plus 24 commercial request tests),
  including real OrcaSlicer. Frontend 11/11 (four existing plus seven transport/
  state tests), Nginx 19/19 plus four startup checks, HTTP 11/11, fifteen build-context
  canaries, strict production startup and same-image price update/rollback passed.
  Both image builds (including frontend TypeScript/Vite), Nginx syntax, both Compose
  files and whitespace checks passed. New frontend modules pass targeted lint;
  the existing App.tsx set-state-in-effect lint debt is unchanged and not suppressed.
  Browser access was unavailable, so no complete visual/interactive approval is
  claimed. New native ARM64 CI/VPS validation remains separate. No workflow edit
  was needed: the existing native CI invokes the expanded backend/npm/Nginx suites.
- Existing MM-008B soak/boundary gaps and MM-011 pre-launch gate remain. Actual
  delivery, email ownership checks, approved production privacy/consent procedures,
  native ARM64 and browser/VPS qualification are pending. No commit/push/deployment
  or remote access is authorized by implementation of this milestone.

## Current deployment and commercial direction

- The maintainer confirms successful private deployment at https://quote.my-machines.com,
  with frontend commit `2580ace` and backend commit `90a55fa`. This records the
  supplied deployment result, not a new inspection, deployment or CI verification.
- MM-008B remains incompletely qualified: the unexecuted VPS soak test and remaining
  boundary tests are pending, not passed. Earlier local checks do not certify
  ARM64/shared-service load safety, hard storage quotas or absolute upload/geometry
  deadlines. Historical "not deployed" entries below describe their original review.
- The open-source tool remains useful without registration or integrations. The
  hosted instance also supports MyMachines customer acquisition: future actions
  are Email Me This Estimate and Request a Manufacturing Quote.
- MM-010A is approved: direct FastAPI-to-Odoo, SQLite initially, a dedicated future
  commercial worker and small `my_3d_quote` Odoo module; n8n is optional. MM-011's
  protected Settings Panel is mandatory before public launch.
- MM-010B.1 adds startup-validated disabled-by-default switches, private bounded
  SQLite snapshots, expiring hashed tokens and a public capabilities endpoint.
  No forms, contact storage, worker/delivery, email, analytics, Odoo changes or
  Settings Panel are implemented. The maintainer approved the milestone's source commit and push;
  no installation of it on the VPS is implied. See [Commercial foundation](COMMERCIAL_FOUNDATION.md).
- Local AMD64 verification: 164 existing backend tests passed before changes;
  the rebuilt backend image passes 194 tests (164 preserved plus 30 snapshot/config/
  lifecycle regressions), including real OrcaSlicer and identical capture-off/on
  quotes. Four frontend tests, eighteen Nginx integration tests plus four startup
  checks, eleven built-image HTTP tests, fifteen real build-context canaries,
  strict commercial startup and same-image synthetic price update/rollback pass.
  Backend build, Nginx syntax, both Compose files and whitespace checks pass.
  Existing CI discovers the new tests on both native architectures; new ARM64 CI
  and VPS validation have not been executed. Operational logs remain outside Git.


Snapshot based on maintainer-observed results. Verify current code and CI before acting.

## Completed
- Public source repository: https://github.com/EdgarMata/mymachines-3d-quote (AGPL-3.0).
- Docker builds for native AMD64 and ARM64 with verified OrcaSlicer 2.4.2 downloads.
- GitHub Actions CI for both architectures, including synthetic STL end-to-end slicing and machine/pricing regressions. The maintainer confirmed successful MM-001 CI for commit `4468b16` on AMD64 and ARM64 (20 tests).
- Automatic SPDX JSON SBOM artifacts for each image and architecture; CI #6 succeeded and all four artifacts were present.
- Project license and third-party notices included in images; OrcaSlicer license and source documentation included in backend. Vite generates `THIRD_PARTY_LICENSES.md` during production build; local build identified 15 MIT-declared JavaScript dependencies and confirmed the file inside the frontend image.
- Commit `d25bcf2` (`Generate third-party JavaScript license notices`) built natively on an ARM64 deployment host. Backend and frontend running in private test deployment; backend healthy; frontend and `/api/options` HTTP 200.
- OrcaSlicer CLI and all nine tests passed in the private ARM64 validation.
- Private browser access via SSH forwarding; `/analyze` and `/estimate` returned HTTP 200 and maintainer confirmed reference quote matched expectations.

## In progress / not yet done
- Public API hardening. MM-001 is committed and pushed as `4468b16`. Upload protection is implemented and tested: shared validation for all four endpoints, 50 MiB default file limit, positive integer configuration validation, safe display filenames, fixed temporary filenames, pre-parser request-body protection and a 51 MiB Nginx limit. MM-002 geometry/parameter validation is committed and pushed as `b8c7654`; the maintainer reports successful CI with 58 tests. MM-003 is committed and pushed as `6b832f6`; the maintainer confirms successful native AMD64/ARM64 CI (84 backend and three frontend tests). MM-004 temporary storage is committed and pushed as `bd56450` (115 backend tests). MM-005 public API contracts are committed as `3449f55` (136 backend and three frontend tests); the maintainer confirms MM-001–005 CI on native AMD64/ARM64. MM-006 ingress protection is committed/pushed as `1218b57`; the maintainer confirms MM-001–006 native AMD64/ARM64 CI. MM-007 private commercial configuration is committed as `0d2608c`; the maintainer confirms successful native AMD64/ARM64 CI. MM-008A validation and its Nginx test synchronization correction are committed as `461202a` and `90a55fa`. The maintainer has since begun private MM-008B VPS validation and reported the static-file permission defect recorded below. MM-008B qualification remains incomplete; no new deployment or image publication is authorized by the static-file fix approval.
- Licensing review for redistribution of Docker binaries remains incomplete. SBOMs are inventory, not compliance proof; extracted OrcaSlicer and bundled frontend dependencies require separate coverage. Verify profile/resource provenance, applicable license notices and corresponding-source obligations.
- Manual GHCR publication workflow exists, requires successful CI, but has not been executed. Public images are not yet published. Publication rebuilds images; do not claim byte-identical artifacts to CI builds.
- Private deployment uses locally built images and an untracked override. No automatic deployment or public endpoint yet.
- Real commercial pricing and physical print profile validation remain pending. Do not treat demo prices as approved sales prices.
- The Odoo addon and outbound worker are implemented. Private integration
  rollout remains pending.

## Known security findings
After local MM-007: nested public response allowlists protect HTTP output, including raw slicing costs, profiles, operational flags and unknown internal fields. Geometry validation cannot guarantee topology repair, printability or bounded CPU time. Heavy work runs in bounded threads with fail-fast admission and a slicer deadline, but there is no hard global request/geometry deadline. Frontend Nginx now limits per-IP/global rates and active API requests using exact trusted-peer identity; receive timeouts reject inactivity, not continuously slow uploads. Real NPM peer/header/edge policies and load validation remain pending. API diagnostics omit raw exceptions and submitted validation values; infrastructure access logs can still contain IPs/query strings. Public labels, compatibility and final prices are intentional disclosures. Quantity is bounded before geometry work. Shared workspaces preserve immediate cleanup and recover recognized unlocked orphans; unrecognized/legacy or incomplete-metadata directories require explicit operator review. This is not a disk quota or secure-erasure guarantee. MM-007 validates an external backend-only commercial snapshot, requires it in production and excludes private inputs from images; actual operator pricing approval and deployment/load validation remain pending. CORS, schema hiding and rate limiting are not authentication or absolute DDoS protection.

## Local verification — 2026-11-25
- Before changes: all nine existing tests passed in the local Docker backend, including real OrcaSlicer integration.
- After changes: all 20 tests passed using read-only source/test mounts in the existing Docker backend image. This includes 11 new upload/request-limit tests. Nginx configuration syntax passed in the local frontend image.
- MM-001 final review: verified multipart temporary-file cleanup after interruption, streaming limits without or with understated Content-Length on all four endpoints, and generic validation errors. No credentials, private commercial prices or host access identifiers are included in the accompanying documentation.
- MM-001 source commit and push are authorized by the maintainer. Image publication, deployment and subsequent implementation stages remain outside this authorization.

## MM-002 — implementation and final review
- Binary/ASCII structural preflight, facet count and finite raw values checked before Trimesh loading. Shared mesh validation rejects corrupt, empty and wholly degenerate geometry; non-watertight usable surfaces remain eligible for slicing.
- Default limits: `MAX_STL_TRIANGLES=1000000`, `MAX_QUANTITY=100` (minimum 1). Both settings are validated at startup. Existing upload/request limits are unchanged.
- Finite rotations and configured material/quality pair compatibility checked before geometry processing. The validated mesh is reused for orientation, preserving Three.js XYZ transforms, machine-selection statuses and pricing formulas.
- Before changes: all 20 tests passed in the local Docker backend. After changes: all 58 tests passed in the local Docker backend (20 existing and 38 new), including real OrcaSlicer binary/ASCII estimates. Docker Compose validation and `git diff --check` passed. Boundary tests use reduced configured limits with synthetic geometry to exercise below/at/above cases without storing large fixtures.
- Final-review corrections: require valid positive print time/material mass before pricing; validate complete numeric G-code tokens; permit planar analysis in the dimension guard; use exact duplicate merging outside Trimesh's safe int64 quantization range. No new physical size cap is introduced. The existing MM-001 mock slice fixture now includes positive filament mass; its assertions are unchanged.
- Additional regressions cover real OrcaSlicer handling of a zero-volume surface, empty/malformed/non-finite slicing statistics, extreme finite input/oriented binary export and forged/multi-solid triangle counts. Original MM-001 tests remain functional.
- Commit and SSH push for the reviewed MM-002 changes are authorized. No image publication, VPS action or concurrency/timeout/rate-limit implementation is part of this step.

## MM-003 — implementation and final review
- Shared pre-multipart admission for all four heavy endpoints; default one active request, no waiting queue, HTTP 503 / Retry-After 5 when busy. Whole synchronous pipelines use the bounded executor; health/options stay accessible.
- Cancellation does not release admission while a real worker is active. Temporary directories remain owned by the worker until work and process cleanup finish.
- Default 60-second slicer subprocess deadline; typed safe HTTP 504 after process-group termination and direct/adopted descendant reaping. Linux child-subreaper support uses the standard library. Compose init is enabled and one Uvicorn worker is explicit; production CPU/RAM limits are unchanged.
- Nginx upstream read inactivity timeout is 90 seconds. UI messages handle 503/504, including HTML responses; no automatic retry was added.
- Baseline: 58 tests passed in Docker before changes. Final suite: all 84 tests passed in the source-mounted local Docker backend (58 pre-MM-003 and 26 MM-003 tests), including concurrency/cancellation/process-tree regressions and real OrcaSlicer quotes. Development/production Compose validation, Nginx syntax and `git diff --check` passed. Existing synthetic slicer tests now patch the process runner instead of `subprocess.run`; their assertions are preserved.
- Frontend build and three error-message tests pass. Full lint has a confirmed pre-existing set-state-in-effect error in `App.tsx`; new helper/test files pass targeted lint. Bundle-size warning remains pre-existing.
- Final-review improvements: bounded simultaneous stdout/stderr capture (1 MiB tail per stream), non-reaping parent-exit observation before signaling, and regressions for atomic release, parser/cleanup/launch failures, disconnects, concurrent groups and unrelated child ownership. All original 74 backend checks and three frontend checks are preserved.
- CI runs the three frontend tests with Node 24 in both existing native architecture jobs. Full frontend build passes; the existing lint error is recorded in the roadmap without suppressing the rule.
- MM-003 source commit and SSH push are authorized after final checks. No GHCR publication, VPS access, rate limiting or MM-004 work is included. Slow uploads/abuse, hard geometry deadlines, cross-process admission and real VPS load validation remain pending.

## MM-004 — implementation and final review
- Audited multipart spills, original/oriented STLs, G-code/JSON, slicer home/cache/temp, stdout/stderr and Nginx temporary storage in disposable local Docker containers. Existing anonymous/unlinked multipart and Nginx body-file cleanup is preserved; Nginx nonpersistent body-file mode is explicit. Inventory and ownership policy: [Temporary storage](TEMPORARY_STORAGE.md).
- Shared owned workspaces reuse immediate TemporaryDirectory cleanup. Versioned sibling metadata and Linux file locks support safe startup/periodic orphan recovery without deleting active work. Locks passed to the slicer protect surviving children after abrupt backend exit; MM-003 admission/cancellation/group reaping is preserved.
- Settings: `TEMP_FILE_RETENTION_SECONDS=3600` and `TEMP_CLEANUP_INTERVAL_SECONDS=300`, both positive integers checked at startup. Eligibility is separate from actual sweep/deletion time; completed files are not retained for an hour. Paths are application-generated; descriptor-based no-follow traversal and symlink-resistant deletion restrict recovery to recognized application directories.
- Child-only cwd/home/XDG/temp isolation contains normal helper output in the slicer workspace. No new dependency, volume, tmpfs, pricing/profile/machine-selection change, resource-limit change or permanent model storage. New cleanup logs contain no paths, client filenames or exception text. Normal unlink is not physical secure erasure.
- Baseline: all 84 backend tests passed locally in Docker before implementation, and all 109 initial MM-004 tests passed again before final review. Final suite: all 115 backend tests passed in the source-mounted local Docker backend (109 preserved and six final-review additions), including real OrcaSlicer binary/ASCII estimates. All three frontend tests, frontend production build, current Nginx syntax, development/production Compose validation and `git diff --check` passed. CI already discovers the new backend tests; no workflow change is needed. Native AMD64/ARM64 CI remains a separate check. Existing frontend lint debt and bundle warning remain unrelated.
- Remaining risks: unrecognized/legacy or incomplete/mismatched metadata is preserved, failed permissions/I/O may require operator action, no hard disk quota, no total geometry deadline, proxy buffering/slow uploads/abuse and representative deployment load/storage validation remain pending. Recovery requires the Linux runtime and trusted application roots; this is not a native-code sandbox.
- Final-review corrections: recovery revalidates the opened marker after acquiring its lock, rejecting removed/replaced entries; short ownership-metadata writes fail before model processing starts. Added regressions cover creation before marker/lock, stale opened markers, short writes, descriptor closure, off-event-loop cleanup, repeated lifespans and startup permission failures. Locks do not use PIDs, and existing surviving-child/cancellation/process-group tests are preserved.
- The maintainer authorized the reviewed MM-004 source commit and SSH push after mandatory checks. No GHCR publication, VPS access or MM-005 work is included. Native AMD64/ARM64 CI for this change remains separate from local verification.

## MM-005 — implementation and final review
- Audited all seven ordinary endpoints, their success/error/automatic-validation paths, review/incompatibility states, Swagger/ReDoc/OpenAPI, CORS and actual frontend consumers. Inventory and exact public fields: [API contracts](API_CONTRACTS.md).
- New nested Pydantic allowlists protect geometry, orientation, machine selection/display, options, slicing and pricing without changing services' internal cost/profile/readiness data. Removed public material cost, profile filenames, operational/profile-readiness flags, candidate counts and unnecessary submitted MIME metadata. Preserved final prices, selected machines, geometry/orientation, public catalogue and all frontend-consumed fields. Replaced known-path deletion with response projection.
- Constant safe 422 request-validation responses do not echo inputs/context; reviewed HTTP messages preserve statuses, and unexpected/invalid-response failures return generic JSON 500. Pure ASGI handling preserves MM-001 through MM-004 lifecycle/admission behavior. New diagnostics contain registered route/type only, without raw exceptions/model bodies/slicer output. Infrastructure access logging is a separate documented limitation.
- Production Compose sets `APP_ENV=production`: legacy routes and docs/schema disabled by default, empty CORS origin list. Development retains legacy utilities/docs and localhost Vite origins. Validated `ENABLE_LEGACY_ENDPOINTS`, `ENABLE_API_DOCS`, `CORS_ALLOWED_ORIGINS` overrides allow controlled testing. Credentials disabled; same-origin Nginx works unchanged. No authentication or MM-006 rate limiting is added.
- Baseline: all 115 backend tests passed in Docker before changes. Existing regression objectives are preserved: the real MyCloner test checks profile selection inside the service and its absence from HTTP; a synthetic path/cleanup fixture now supplies the valid slicing fields required by the public contract. No pricing/profile/selection algorithm or dependency changes.
- Final local verification: all 133 backend tests passed in Docker (115 preserved and 18 new), including real OrcaSlicer binary/ASCII estimates, nested-field injection, safe errors, finite response validation, production/dev overrides and disabled legacy routes during busy admission. All three frontend tests and production build passed; Nginx syntax, both Compose files, `git diff --check` and whitespace checks on all new files passed. The existing bundle-size warning remains. Native AMD64/ARM64 CI and a real-browser deployment check are separate from these local results; no workflow change is required because CI already discovers the tests.
- Final-review correction: generic HTTPException 503 handling now includes the same safe `Retry-After: 5` as admission instead of discarding it. Three additional regressions verify all declared route models, controlled status/header responses and nested review/null/optional-field protection. Nullable optional TypeScript print-time/layer fields match the Pydantic models. No success Response/JSONResponse bypass exists in the current routes; direct error responses contain reviewed details only.
- Final-review automated checks: all 136 backend tests passed in Docker (133 preserved and three new), including real OrcaSlicer; all three frontend tests and build passed, as did Nginx, both Compose configurations and diff/whitespace checks. The existing bundle-size warning remains. Current CI discovers the backend additions; the nine Nginx checks are opt-in and separate from that count.
- Local production-mode HTTP verification passed all nine opt-in Nginx smoke tests using existing local images, read-only current backend source/tests and freshly built frontend assets. Covered SPA/bundle, options/health, analysis/rotations, real OrcaSlicer PLA/PETG estimates, quantity/quality, review/incompatibility, safe errors, proxy upload limit and busy Retry-After. Production legacy/docs paths return 404. Existing development containers were not replaced.
- Browser-control access was unavailable. Visual/interactive browser approval remains pending, with manual steps in API_CONTRACTS.md. HTTP/static-asset checks do not establish WebGL, file-picker, message rendering or button behavior. Public-response filtering also does not prevent inference of internal costs/margins from observed public prices.
- The maintainer authorizes the reviewed MM-005 commit and SSH push after mandatory automated checks; browser validation can remain explicitly pending for functional approval. No GHCR publication, VPS access, MM-006 or MM-007 implementation is included. Local verification does not establish native ARM64 CI or deployment/load results.

## MM-006 — local implementation

- Baseline `3449f55`: clean main, matching local origin/main; all 136 backend tests passed in Docker before changes. Maintainer-confirmed MM-001–005 native CI is separate from local MM-006 verification.
- Audit found no frontend request/active-connection limits, implicit receive timeouts and unverified forwarded-IP propagation. Behind NPM, using only the TCP peer would merge public budgets. The intended chain and actual trust requirements are documented in [Abuse protection](ABUSE_PROTECTION.md); no real VPS/NPM addresses are invented or stored.
- Native Nginx pools: analyze 30/min/IP burst 5, estimate/legacy upload/slice shared 10/min/IP burst 2, options 60/min/IP burst 10, other API 60/min/IP burst 5; global 10/s burst 20. All use nodelay, safe JSON 429 and no guessed Retry-After. Active complete API requests: five/IP and twenty globally. Only bodyless GET/HEAD health probes bypass counters, preventing body uploads disguised as health checks.
- Default direct mode trusts no header claims. Production requires an operator-owned exact immediate-proxy allowlist and validated nonempty trust at startup; normalized X-Real-IP/X-Forwarded-For replace arbitrary chains and Forwarded is removed. NPM must overwrite X-Real-IP using its verified client address. Public deployment must confirm actual peers and distinct/spoofed IPv4/IPv6 clients; internal SSH-only overrides explicitly retain direct mode.
- Body inactivity 30s, header receive 10s and idle keepalive 15s; 50/51 MiB byte limits, request buffering/unlinked body cleanup, 60s slicer deadline, 90s upstream read timeout and all MM-001–005 backend behavior remain unchanged. No pricing/profile/machine-selection change or new dependency/service is introduced.
- UI options/analyze/estimate handle JSON/HTML 429 through the existing error helper. Busy state clears through existing finally blocks; selected inputs/manual retry remain, with no automatic retry loop or viewer redesign. Aborted orientation requests can still consume credits; repeated clicks may receive 429.
- Local automated checks: all 136 backend tests passed again in Docker, including real OrcaSlicer; all four frontend error tests passed (three preserved, one added), production build and targeted helper/test lint passed. Fourteen native Nginx integration tests passed, covering actual production rates/recovery, normalized paths, trusted/untrusted/direct proxy identities, spoofing, IPv6, five/global twenty active requests, global rate, idle/continuously slow uploads, header/keepalive timeouts, 413/503/504 and startup trust. Nginx syntax and both Compose files passed. The existing App.tsx lint debt and large-bundle warning remain.
- All nine real-Orca Nginx smoke tests passed again against the final rebuilt frontend image and a separate production-mode backend, using bounded test-only 429 pacing. Existing local development containers were not replaced. The final image also refused production startup with the empty default trust file as intended. Diff/whitespace checks passed, including new files; both Compose files validated (production with explicit syntax-check variables, not a deployment).
- CI now runs the native Nginx integration suite in both existing architecture jobs after image build; no publication workflow changes. Updated CI execution and browser functional approval remain pending.
- Remaining limits: NAT budgets, IPv6 rotation, per-instance shared zones/restart resets, distributed/global-slot starvation, incomplete headers, continuously active slow bodies, outer NPM buffering, no hard storage quota/total geometry deadline, single-process backend admission and real VPS/load validation. These controls do not guarantee privacy erasure, authentication or DDoS immunity.
- The maintainer authorizes the MM-006 source commit and SSH push to GitHub after mandatory final checks. No GHCR publication, VPS access, actual NPM change or MM-007 work is included. Updated native CI and internal browser approval remain separate from local test results.

### MM-006 final review

- Reject ambiguous/list/duplicate X-Real-IP values with a controlled 400 before body processing. Missing or malformed numeric literals share the TCP peer budget; equivalent IPv6 spellings and accepted IPv4 port forms share their canonical binary key. Direct IPv4/IPv6 spoofing cannot rotate identity.
- Expanded native integration from 14 to 18 passing tests while retaining existing objectives. Added shipped-entrypoint/native-parser checks for valid IPv6, invalid IPv6, broad trust and directive injection. Path checks now include repeated/encoded slashes, dot segments, redirects and real FastAPI double-encoding regressions.
- Upload admission waits for 100 Continue instead of fixed parser-timing sleeps; readiness/release use bounded polling. Runner names both containers, removes both plus its generated fixture on ordinary exit/signals, and preserves the test exit code. An intentionally failed real test runner returned 37 unchanged and left neither container nor fixture. SIGKILL/host failure still requires external teardown. Tests use no external network/pulls, new secrets, privileged containers or host networking.
- NPM recreation procedure explicitly revokes old peers, keeps traffic closed during address changes, verifies current exact egress/header policy and recreates frontend after replacing the private file. A single-file bind mount can retain the previous inode, so reload alone is insufficient after atomic replacement. No real infrastructure settings/addresses were accessed.
- Frontend review preserves manual retry, finally-based state recovery and latest-orientation cancellation. Burst 5 covers ordinary successive orientation clicks; only sustained/repeated rapid changes spend the available analysis credits. No concrete new UI regression justified changing viewer behavior; browser approval remains pending.
- Final mandatory results: 136/136 backend tests in Docker with real OrcaSlicer, 4/4 frontend tests, 18/18 native Nginx tests plus four native startup checks, and 9/9 real-Orca HTTP functional tests including double-encoding checks. Frontend production build, targeted error-helper/test lint, Nginx syntax, both Compose files and diff/new-file whitespace validation passed. Existing App.tsx lint debt and the bundle-size warning remain unrelated. Updated AMD64/ARM64 CI results are not inferred from this local run.

## MM-007 — private commercial configuration (local)

- Baseline: clean main at `1218b57`, matching the local origin/main reference; 136 backend tests passed in Docker before changes. The maintainer reports successful native MM-001–006 CI. No private business values or VPS files were accessed.
- Consolidated existing demonstration general/machine/material costs in `config/pricing.demo.json`, replacing the two old commercial JSON files. Active Orca material prices remain PLA 16 EUR/kg and PETG 20 EUR/kg; removed unused MATERIALS constants were not quotation inputs. Public pricing names move into printing.json; technical profile bytes, densities, selection rules and pricing formulas/rounding are unchanged. Final review adds only an explicit finite-intermediate/result guard to the calculation.
- Strict startup snapshot through PRICING_CONFIG_PATH: complete versioned JSON, finite typed nonnegative costs, positive lifetime, failure/margin in [0,100), exact catalogue references, duplicate/unknown-field rejection and finite unit-cost checks. Production requires an external file marked private and rejects bundled/symlinked demo selection; explicit invalid development paths also fail without fallback. Diagnostics never print private paths/keys/values. No dynamic reload or new cost component/dependency.
- Backend-only read-only production bind mount uses PRICING_CONFIG_HOST_PATH; frontend receives none. Per-operation filament copies override only cost and retain Orca computation/rounding plus MM-004 cleanup. Runtime copies may contain private prices until removal; external operator files are not janitor targets.
- Public-input Docker context allowlist and explicit config COPY exclude other JSON; private/local Git ignore patterns are extended. Real Docker context testing detected directory-negation reinclusion, then verified the corrected rules with six synthetic canaries. Existing Orca version/checksums/architectures are preserved; its installation now precedes application COPY for cache reuse.
- Added 21 backend tests (157 total), preserving all 136 existing checks. They cover external/demo/startup/error/type/rate/reference boundaries, cache behavior, public/legacy non-disclosure, real private material-cost slicing and unchanged profiles/time/mass. Additional Docker checks exercise final-image demo inventory, missing/invalid/bundled-demo startup rejection, read-only external healthcheck and all nine real-Orca Nginx HTTP tests. Four frontend and eighteen Nginx tests plus four native Nginx startup checks remain unchanged.
- CI now runs commercial context/image/production-HTTP checks in both existing native jobs; unit discovery includes the additions. No secrets/privileged modes/host ports are added. The manual publication workflow is unchanged and uses the restricted context; it was not executed. Updated CI/browser/VPS validation remains distinct from local tests.
- See [Commercial configuration](COMMERCIAL_CONFIGURATION.md) for the complete inventory, units, explicit operator marker, validation, permissions, candidate creation, maintenance/draining, recreation after atomic file replacement, rollback and private backups. Numeric values cannot reveal whether configuration is real; deliberate public-file edits/force-adds and price inference remain risks. Existing storage/quota/geometry/global-timeout/single-process/slow-upload limits remain.
- The maintainer authorizes the reviewed MM-007 source commit and SSH push after mandatory checks. No GHCR publication, VPS access, actual commercial prices, Odoo/admin interface or MM-008 work is included.
- Initial local verification: all 157 backend tests passed against the rebuilt image (136 preserved, 21 new), including real OrcaSlicer and unchanged-price/time/mass/profile regressions. All four frontend tests, frontend production build/targeted helper lint, 18 Nginx integration tests plus four native startup checks, and all nine production HTTP tests with external synthetic pricing passed. Six canaries were excluded by the real Docker context; missing/invalid/bundled-demo production startup failed safely and valid read-only external startup became healthy. Both Compose files and diff/new-file whitespace checks passed. Temporary test containers/probe images/canaries were removed. Existing App.tsx lint debt and bundle warning remain; new native CI and real browser/VPS validation remain pending.
- Final review (2026-11-26): all 157 existing backend tests passed before corrections. Finite settings can overflow when scaled by quantity or duration; pricing now rejects non-finite intermediate hours/costs/results before the minimum floor or response. No arbitrary monetary ceiling or formula/rounding change. Six additional tests cover aggregate overflow, zero-labour NaN, safe failed-quote responses, large representable prices, nested duplicate keys and original/runtime profile cleanup for PLA/PETG failures/timeouts. Final total: 163/163 backend tests in Docker with real OrcaSlicer. A separate comparison confirmed 180 complete pricing results match the previous function across all five machines; its calculation AST differs only by the finite guard.
- Final Docker update/rollback: an external synthetic read-only file produced 10.00 EUR, an increased minimum produced 27.25 EUR after backend-only recreation, and restoration/recreation reproduced the complete original public price object. The same immutable backend image ID was verified throughout; frontend container stayed unchanged and proxy health recovered. Atomic host replacement retained the old bound inode/snapshot until recreation. Disposable containers/network/probe image and six canaries were cleaned up.
- Final mandatory checks passed: 4/4 frontend tests, frontend production build and targeted helper/test lint, 18/18 native Nginx integration tests plus four native startup checks, 9/9 real-Orca production HTTP tests, six real-context exclusion canaries, production startup gates, both local image builds, Nginx syntax, both Compose files and Git diff/whitespace checks. CI executes the expanded isolation/update/rollback driver in both native architecture jobs; new remote CI results remain pending. Existing App.tsx lint debt, bundle warning and browser/VPS/load validation remain separate limitations. No image publication or deployment was performed.

## MM-008A — local load, security and resilience validation

- Started from clean main at `0d2608c`; the maintainer confirms MM-001–007 native AMD64/ARM64 CI. All 163 existing backend tests passed in Docker before changes, including real OrcaSlicer. Validation and the final review remain local; deployment is separate.
- Added an explicit opt-in harness using only Python standard library and existing backend dependencies. Disposable containers reproduce production CPU/RAM, worker, concurrency and slicer-timeout settings, use synthetic external pricing, an isolated internal network and actual distinct loopback TCP origins. Independent duration/memory/storage guards protect the workstation. Helpers are snapshotted with hashes and images fixed per run. Metrics, image IDs, raw logs and large generated fixtures stay outside Git; no intensive job is added to push CI.
- Found and fixed a reproducible medium-impact storage-recovery defect: a failed Trimesh filename export could retain a deleted STL descriptor until cyclic GC, causing following operations to fail on full storage. Orientation now owns the binary stream explicitly. The new regression failed before correction and passes afterward; real ENOSPC injection confirms immediate descriptor/space recovery and a successful following analysis. No geometry, pricing, profile, selection or architecture change.
- Completed same-IP/distinct-origin concurrency groups of 1/2/5/10/20, then five further 20-origin repetitions against the corrected image. Observed one slicer process group, available health during work, bounded expected 429/503 and subsequent successful admission. A separate 40-request/20-origin burst demonstrates the unchanged shared rate budget in addition to per-IP limits. One initial unexpected 502 was not reproduced in the controlled rerun or targeted repetitions; its cause remains unproven and recorded for proxy-chain investigation.
- Completed a short controlled soak with analysis, real estimates and deliberately rejected STL. Warmed RSS/FD/thread observations were stable in the final run; no progressive owned-file accumulation was observed. This does not establish absence of leaks or day-long stability. Completed active-upload limits, progressing/inactive/interrupted bodies, cancellation, quantity/invalid geometry/multipart and large-body rejection cases. Nginx logs 408 and may close without a wire response for inactive bodies; progressing bodies can outlive inactivity timeouts as documented.
- Corrected-image fault checks passed: controlled temporary-storage exhaustion and following recovery, CLI failure, injected unresponsive process group returning 504 through Nginx at the configured deadline, health/busy admission during the timeout, backend kill/restart, fresh-orphan retention, accelerated eligible-orphan startup cleanup and a following real quote. Final checks found no slicers, zombies or owned workspaces left. The hung CLI is synthetic; ordinary quotations use real OrcaSlicer.
- Progressive binary-grid analysis completed through 500,000 facets. The 1,000,000-facet case and a dense near-build-volume solid estimate were stopped by workstation safety guards before completion. These are incomplete qualification cases, not successful production-cap tests or observed application OOMs. No arbitrary production limit was changed. A near-50-MiB over-facet STL and declared oversized bodies are rejected before full geometry processing. Existing ASCII regressions passed, and progressive valid whitespace-padded ASCII models through the upload byte boundary were accepted; not every large topology/encoding was stress-tested.
- See [Load and resilience testing](LOAD_AND_RESILIENCE_TESTING.md) for methodology, acceptance/stop criteria, private evidence, findings and prioritized proposals. Storage isolation/budgets, absolute upload/outer-edge policy and real shared-service resource qualification are release gates. A terminable total geometry/processing budget needs a separately approved design if worst cases exceed the accepted resource envelope. Current CPU/RAM, facet/rate/time limits remain provisional; no Redis, Celery, distributed controller or preventive architectural change is introduced.
- Prepared MM-008B preconditions and progressive private ARM64 procedure covering NPM identities/buffering, browser flows, host/app CPU/RAM/disk, Odoo/PostgreSQL impact, interruption thresholds, recovery and explicit public-exposure gates. It was not executed. No VPS access or image publication occurred. Local assessment: READY WITH CONDITIONS for the next approved private validation; public exposure remains unapproved.
- Final regression gate: 164/164 backend tests in Docker with real OrcaSlicer (163 preserved plus one ENOSPC regression), 4/4 frontend tests, frontend build, both image builds with dependency-cache reuse, 18/18 native Nginx integration tests plus four startup checks, 9/9 real-Orca HTTP tests, six Docker-context canaries, strict commercial startup and same-image update/rollback all passed. Nginx syntax, both Compose files, targeted existing frontend helper/test lint and diff/whitespace checks passed. The existing push CI will discover the new cheap regression; intensive loads remain opt-in. Existing App.tsx lint debt and bundle warning are unchanged. New native CI, full-cap high-cost models and real browser/VPS approval remain separate.
- Final review: the exact current ENOSPC regression fails against the original orientation implementation because its stream remains open. Six synthetic binary/ASCII cases produce identical STL bytes and metadata before/after the correction. A repeated real limited-filesystem failure frees space immediately and permits a following analysis before GC. Helpers remain excluded from the Docker build context/runtime images; the private report/index, raw measurements and generated geometry are not staged. Evidence retrieval is documented in [Load and resilience testing](LOAD_AND_RESILIENCE_TESTING.md). The [prepared MM-008B runbook](MM008B_PRIVATE_VALIDATION.md) adds commands for installed-version capture, private native builds, quote-only update, tunnel checks, monitored unfinished cases and rollback. The maintainer accepts READY WITH CONDITIONS for private validation and authorizes this source commit/SSH push after regression checks; this does not authorize MM-008B execution or public exposure.

### MM-008A native ARM64 CI follow-up

- Commit `461202a` passed AMD64 CI; [run 45884912027](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/45884912027) failed native ARM64 in one of eighteen Nginx tests. The later backend/commercial/HTTP steps were skipped on ARM64, not passed. Full job logs were inspected. The test, runner, production Nginx configuration and CI workflow are byte-identical to `0d2608c`; no new ingress-policy change explains this failure.
- The historical test completed in milliseconds, making its two-second body timeout an unsupported explanation. Local reproduction with the unchanged fixture and a preceding burst confirmed that 100 Continue could mask final rate rejections: the helper returned twenty sockets while only sixteen or seventeen uploads remained active, and the next request correctly returned 200. No timeout occurred in those reproductions. The historical CI did not retain its disposable proxy logs, so this reproduced mechanism is not proof of that run's exact rejection reason. No production limiter defect has been demonstrated.
- Local correction isolates capacity assertions from rate credits, adds upstream admission/liveness acknowledgement, retains a buffered-upload variant with the production timeout, and confirms server-side release before checking recovery. All twenty active, 21st-request 429, health access and subsequent admission assertions remain. Production Nginx/rates/limits, pricing and API behavior are unchanged. The existing runner accepts targeted unittest selection and prints bounded synthetic module-status logs/version before failure cleanup; CI still runs all eighteen tests without automatic retries.
- Operational evidence remains outside Git. The maintainer accepts the investigation/fix and authorizes the reviewed five-file source commit and SSH push. Final approval requires successful native AMD64 and ARM64 CI; local AMD64 success cannot establish ARM64 behavior or the exact cause of the historical failure. Deployment, image publication, VPS access and MM-008B execution remain unauthorized.
- Local AMD64 validation passed: twenty-five independent targeted invocations and seven complete eighteen-test suites, each retaining four native startup checks; five targeted and two complete runs used the final failure-cleanup revision. The same preceding-burst perturbation passed in three corrected runs. A test-only cap of twenty-one deliberately failed the 21st-request assertion in both buffered/streaming subcases, confirming that rate rejection cannot mask a disabled capacity assertion. An invalid test selection retained exit 1 and emitted diagnostics before teardown. All 164 backend tests with real OrcaSlicer, four frontend tests, nine HTTP tests, six exclusion canaries, commercial startup/update/rollback, frontend/both image builds, Nginx syntax, both Compose files and whitespace checks passed. No temporary test resources remained; production configuration is unchanged.

### MM-008B private validation follow-up — public static file permissions

- Private ARM64 VPS validation has started, as reported by the maintainer. The confirmed MM-008B result recorded here is the public static-file permission defect below; earlier private deployment successes and local MM-008A checks do not establish completion of MM-008B. The unexecuted VPS soak test and remaining boundary tests are pending, not passed. No additional VPS test results or resource measurements are asserted here.

- The maintainer reported ARM64 frontend 403 responses for public SVG assets and license/notices copied as root-owned 0600 files. The build preserved restrictive input modes: Docker COPY retained the source permissions, and Vite copied public SVG files without normalizing their modes. This is not ARM64-specific: an isolated local AMD64 context with those four source files at 0600 reproduced all four HTTP 403 responses. The original cause of the deployed checkout's restrictive modes was not investigated remotely.
- The frontend Dockerfile now normalizes only regular files/directories under `/usr/share/nginx/html` to 0644/0755 after every public COPY. Ownership remains root, giving the Nginx worker read/traverse access without write access. Symlinks are not followed. No Nginx config, private configuration, backend path, build-input allowlist, pricing/profile or security-limit change is made.
- Added one focused built-image HTTP regression for favicon.svg, icons.svg, LICENSE and THIRD_PARTY_NOTICES.md, with status/content checks and no retry. It fails on the original restrictive-source image and passes on the corrected image built from the same sources. The existing native CI commercial-check driver discovers it automatically; the nine previous HTTP tests are preserved, for ten total. No workflow or dependency change is needed.
- Local AMD64 checks passed: all public image files/directories at 0644/0755, direct UID 101 read access, normal frontend image build, 164 backend tests before/after (including real OrcaSlicer), four frontend tests, eighteen native Nginx tests plus four startup checks, ten HTTP tests, six context-exclusion canaries, commercial startup/update/rollback, Nginx syntax, both Compose files and whitespace checks. Source checkout permissions were preserved. Evidence stays outside Git. The maintainer authorized the four-file fix commit and push; native AMD64/ARM64 CI for that commit remains a separate gate. No deployment, publication or VPS access is authorized or performed for this fix, and the corrected image has not been validated on the VPS.
- Remaining limitations include the pending soak/boundary qualification, no hard storage quota, no absolute deadline for continuously slow uploads or geometry processing, admission limited to one Uvicorn process, and unverified behavior under representative VPS load. Local checks do not certify ARM64 deployment stability or resource safety alongside other VPS services.
