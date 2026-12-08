# Roadmap — MVP release gates

## MM-010D and next commercial gate

Local-only lead capture now includes both voluntary actions, bounded private STL
retention for manufacturing, schema migration, idempotency, privacy evidence and
held delivery events. Anonymous quotation remains free without registration.
Production actions remain hard-disabled; never expose a development preview to
actual traffic. See [Commercial requests](COMMERCIAL_REQUESTS.md).

MM-010C.1 adds the [Odoo 18 Community CRM addon](ODOO_INTEGRATION.md) with
destination idempotency, receipt lookup and a company/team mapping per
installation. MM-010C.2 implements the [private delivery worker](COMMERCIAL_DELIVERY.md)
with bounded retries, reconciliation and recovery. MM-010C.3 covers private
deployment qualification and activation. MM-010D adds a separately gated
[transactional email queue](TRANSACTIONAL_EMAIL.md) using the existing Odoo
mail infrastructure. MM-010D functional development is complete and the version 2
templates are deployed privately with email delivery disabled. The public
email release gates remain pending. MM-010E adds opt-in first-party
[commercial analytics](COMMERCIAL_ANALYTICS.md) and approved campaign
attribution in the synthetic development preview. The administration panel
uses the private reporting contract. Production measurement and public launch
require separate qualification. The remaining MM-008B tests are pending.

## Current baseline and approved commercial milestones

Production remains on the previously approved private rollout. The quotation
engine and optional commercial features are implemented. MM-011A through
MM-011F are complete at development level. The MM-011G.1 preflight plan is
committed and MM-011G.2A read-only inventory is complete. MM-011G.2B isolated
qualification has AMD64 evidence. The native ARM64 build was stopped by
the shared host's I/O guard. MM-011G.2C prepares a manual hosted ARM64
rehearsal and a dedicated off-host path for retaining the exact images.
Native qualification, proxy and dependency decisions, and the production
import gate remain open before MM-011G.3. MM-008B soak and public release
gates remain pending.
[Current baseline and validation](PROJECT_STATUS.md#current-baseline)

- **MM-010A — Commercial Integration Architecture:** approved direct FastAPI-to-Odoo
  delivery, SQLite, a future dedicated worker and small `my_3d_quote` Odoo module.
  n8n remains optional; no generic CRM/plugin framework.
- **MM-010B.1 — Commercial Foundation and Estimate Snapshots:** committed as `5ef1a68`; implementation
  of validated switches, bounded private SQLite metadata, authoritative provenance,
  expiring hashed tokens and truthful public capabilities. All integrations default
  off. No anonymous STL/G-code archive. See [Commercial foundation](COMMERCIAL_FOUNDATION.md).
- **Remaining MM-010 release gates:** approve the production contact/privacy/retention contracts and validate
  outage recovery, multi-company isolation, duplicate prevention, deletion and
  abuse controls before enabling each action.
- **MM-011 — Protected Settings Panel: mandatory before public launch.** Manage
  commercial/material/machine/energy/labour/maintenance/amortization costs, margins,
  minimum orders, machine availability, print profiles, integrations, analytics and
  campaign settings. Reuse private validation with immutable revisions, protected
  persistence, audit, import/export without credentials, rollback and controlled
  atomic activation of quote inputs without manual container restarts. Each
  estimate must pin a coherent revision. Internal costs and secrets stay out
  of public responses. Deployment controls follow a separate approval procedure.
  Before public launch, also provide validated configurable commercial storage
  capacity and protected storage management: usage visibility, retention/cleanup
  controls and an approved deletion procedure. MM-011F provides coherent
  defaults for the 50 MiB upload, including a 256 MiB payload budget and a
  512 MiB SQLite main-file budget. Private volume capacity, journal headroom,
  contention and recovery still require deployment qualification.

### MM-011 delivery stages

- **MM-011A:** Shared appearance, protected navigation, single-operator
  authentication and the dashboard foundation.
- **MM-011B:** Immutable coherent revisions, private storage, atomic activation
  and persistent configuration audit history. See
  [Configuration management](CONFIGURATION_MANAGEMENT.md).
- **MM-011C:** Structured Machines, Materials and Pricing editors with shared
  draft validation and activation through Configuration History.
- **MM-011D:** Print Profiles, including approved installation, compatibility
  and immutable profile bundles for managed configuration. See
  [Print profile management](PRINT_PROFILE_MANAGEMENT.md) for the initial
  supported OrcaSlicer preset policy and rollout qualification.
- **MM-011E:** Protected integration evidence and outbox summaries, private
  analytics reports and revisioned preferences for approved campaigns. Applying
  approved analytics preferences requires coordinating the API and worker
  deployment. Existing collection and activation gates still apply.
- **MM-011F:** Protected Storage and Security reports, immutable configuration
  audit view and revisioned storage preferences. See
  [Storage and security administration](STORAGE_AND_SECURITY_ADMINISTRATION.md).
- **MM-011G:** Final validation and approved consolidated deployment.
  Follow the [isolated qualification procedure](MM011G_DEPLOYMENT_QUALIFICATION.md#mm-011g2b-isolated-qualification-procedure)
  in an isolated environment. Qualify private HTTPS and operator access,
  persistent storage, profile migration, recovery and preservation of CRM
  and email receipts before requesting a maintenance window. Complete exact
  artifact, security and license review. Track Odoo worker credential expiry
  and obtain separate authorization for each rotation.

In a later administration usability refinement, make the
Configuration History comparison easier to review. Show human-readable field
names, relevant units and clearly labelled previous and proposed values.
Present newly added machines and materials in compact summaries. Keep the
technical JSON comparison available for advanced review.

In a later administration refinement, add a compact integration
queue overview and 7-, 30- and 90-day analytics presets. Add time-series charts
when enough activity has been recorded to support them. Design a safe worker
heartbeat and scoped live connectivity diagnostics that keep destination
credentials in the worker.

#### Future print profile compatibility

- **Machine-specific profile mapping.** Resolve printer, filament and
  process combinations by selected machine, material and customer-facing
  quality. Keep material and quality selections simple. Standard quality
  could use different process profiles for Prusa MK3S, MyCoreXY and
  MyGiga1M3.
- **Extended OrcaSlicer compatibility.** Progressively qualify additional
  printer families, nozzle diameters and preset dependencies beyond the
  initial Prusa-compatible 0.4 mm import policy. Preserve the supported
  settings policy and require explicit qualification for each addition.

Both enhancements can follow the initial Prusa MK3S commercial pilot. The
pilot still requires its existing technical, operational and commercial
qualification.

The [administration architecture](ADMINISTRATION.md) documents the foundation,
provisioning and private deployment prerequisites.

The settings milestone does not waive pending security, licensing, price/profile
qualification or private VPS resilience gates.

The production worker key was rotated on 2026-12-05. Track the next expiry in
restricted operational records. Apply approved analytics settings through a
coordinated API and worker deployment. Public
activation still requires [consent, withdrawal and erasure](COMMERCIAL_ANALYTICS.md#future-integrations-and-release-gates)
and [mailbox ownership, abuse and automated admission controls, relay privacy,
controlled SMTP rejection and Gmail and Outlook rendering](TRANSACTIONAL_EMAIL.md#public-release-gates).

### Commercial qualification and public release

- **MM-012:** Validate real costs, approve pricing and agree commercial
  conditions, including VAT policy. Manufacturing STL delivery to the
  existing Odoo attachment workflow is implemented. Validate the Odoo
  automation handoff and private RPC limits before deploying it.
- **MM-013:** Run the commercial pilot after the relevant technical and
  operational checks and approvals.
- **MM-014:** Public launch after the roadmap gates and release approval.
- **MM-015:** Future online ordering and payments.

MM-013 includes a future transactional email design refinement:

- Integrate the official MyMachines logo.
- Refine typography, spacing and visual hierarchy.
- Present technical information more compactly.
- Verify rendering in Gmail, Outlook, mobile clients and dark mode.
- Introduce human-readable commercial references.
- Add safe links to internal CRM records if technically feasible.

Production relay log privacy and controlled SMTP rejection remain required
for email activation. Public launch also requires email ownership verification,
abuse controls and automated admission of legitimate public requests.

## Core quotation development history

These entries record evidence at the time of each review. See
[project status](PROJECT_STATUS.md) for the current deployment and validation state.

1. MM-001 — Secure STL Upload Validation: implemented and locally verified. Shared extension, empty-file and bounded-read checks protect all four endpoints. The default file limit is 50 MiB with validated configuration; the complete request limit is 51 MiB, aligned with Nginx and enforced during reception even without Content-Length. Client filenames are display metadata only. Tests cover exact boundaries, oversize rejection, malicious names and multipart cleanup after interrupted reception. MM-002 adds geometry/parameter checks and generic processing errors; a full response allowlist review remains pending. No deployment is implied by completion of this source change.
2. MM-002 — Geometry and Printing Parameter Validation: implemented, reviewed and tested; not deployed. Shared binary/ASCII structural preflight and finite usable geometry checks; configurable 1,000,000-facet limit; finite rotations; configurable quantity maximum (default 100, minimum 1); material/quality pair checks. A validated mesh is reused for orientation. Non-watertight models with usable surface remain allowed; automatic pricing requires valid positive slicing time and material mass. Extreme finite coordinates use overflow-safe merging and checked binary export. Synthetic regression tests and real binary/ASCII OrcaSlicer estimates cover the new path. See architecture for acceptance policy and known limits.
3. MM-003 — Processing Concurrency and Slicer Timeouts: implemented and reviewed; not deployed. Pre-parser admission defaults to one heavy request with no queue; busy requests get 503 / Retry-After 5. Bounded worker threads keep the event loop available and retain leases after cancellation until actual completion. Slicer deadline defaults to 60 seconds, with process-group kill/reaping and safe 504 responses. One Uvicorn worker and Nginx 90-second read allowance are explicit. No total request/geometry deadline or distributed concurrency gate is introduced; assess these separately before scaling. Final review adds bounded stdout/stderr capture and verifies atomic lease transitions, process-group isolation and failure recovery. Frontend error tests run in the CI matrix. See architecture/deployment for cancellation and process-group limitations.
4. MM-004 — Temporary File Lifecycle and Cleanup: implemented and reviewed; not deployed. Preserves immediate TemporaryDirectory cleanup and MM-003 cancellation/process ownership. Shared versioned workspaces, sibling ownership metadata and file locks support startup/periodic recovery; inherited slicer locks protect surviving children after backend exit. Defaults: orphan eligibility after 3600 seconds, sweep interval 300 seconds. Eligibility is not a maximum retention deadline; active work is always skipped. Slicer home/XDG/system-temp outputs stay inside its workspace; no model/G-code archive, generic /tmp sweep, persistent volume or dependency is added. Existing framework/Nginx automatic cleanup is preserved. Final review revalidates opened metadata after locking, rejects short identity writes before processing, and tests creation phases, descriptor release and app lifespan responsiveness. See temporary-storage documentation for inventory, permission/legacy/crash-window limits and normal unlink semantics. Hard disk quotas and real deployment storage/load validation remain pending.
5. MM-005 — Public API Contracts and Internal Data Protection: implemented and reviewed; not deployed. Nested Pydantic response allowlists cover all seven business/diagnostic endpoints, including optional legacy routes. Raw slicing costs/profile names, internal paths/readiness flags and future unknown fields stay internal. Existing price/selection/status/UI behavior is preserved. Controlled request/response/HTTP errors avoid input/context/raw-exception echo; diagnostics retain route/type only. Production Compose explicitly selects production defaults: legacy routes and Swagger/ReDoc/OpenAPI disabled, cross-origin access empty. Development utilities and local Vite origins remain available; overrides are validated. Final review preserves Retry-After for generic 503 errors and adds route/list/null/optional-field checks plus local production-mode HTTP smoke tests. Browser-control access was unavailable; real-browser functional approval remains pending. See [API contracts](API_CONTRACTS.md) for exact fields, audit, manual steps and limitations. Schema hiding/CORS are not authentication, and response filtering does not prevent cost inference from public prices.
6. MM-006 — Abuse protection and rate limiting: implemented and final-reviewed; not deployed. Native frontend Nginx per-IP rates/bursts, five active API requests/IP, global rate/active-request budgets and controlled JSON 429. Exact trusted immediate peers may supply canonical X-Real-IP; arbitrary forwarded headers cannot rotate budgets. Default direct mode trusts none; production requires a private operator allowlist and fails on empty/broad trust. Receive inactivity/header/keepalive controls preserve buffering, byte limits and MM-001–005 behavior. Frontend handles 429 with manual retry. Native proxy-chain/abuse tests are integrated into both existing CI architecture jobs; the maintainer confirms successful MM-006 native AMD64/ARM64 CI. See [Abuse protection](ABUSE_PROTECTION.md). Actual NPM peer/header/edge controls, browser approval and real-load deployment verification remain pending.
7. MM-007 — Private commercial configuration: implemented and final-reviewed; not deployed. A strict, complete versioned JSON snapshot is validated before startup. Production requires an explicit private external file and rejects bundled demo selection; development retains unchanged demo results. Backend-only read-only mount, no dynamic reload, safe diagnostics and per-operation Orca filament-cost override preserve the existing algorithm/profiles. Public build-input allowlists, synthetic context/image/startup/API tests and both native CI jobs protect against accidental inclusion. Final review adds finite intermediate/result checks without monetary caps and same-image synthetic Docker update/rollback with atomic replacement. See [Commercial configuration](COMMERCIAL_CONFIGURATION.md). Operator price approval, private rollout/backup/rollback and real browser/load validation remain pending. MM-008A local validation is documented below; no deployment is implied.

8. MM-008A — Load, Security and Resilience Validation: opt-in bounded local Docker harness and private evidence collection; no production feature or architecture changes. See [Load and resilience testing](LOAD_AND_RESILIENCE_TESTING.md) for progressive scenarios, safety stops and limitations. Final review confirms the descriptor fix, preserved binary/ASCII output and private evidence exclusion. READY WITH CONDITIONS is accepted for future private validation, not public exposure. The [MM-008B command runbook](MM008B_PRIVATE_VALIDATION.md) is prepared only. Large-model capacity, temporary storage, continuously slow uploads and the unexplained isolated 502 require evidence-based release decisions. MM-008B execution and public exposure remain subject to explicit approval.

All numerical limits above are provisional engineering proposals, not approved commercial policy. Validate representative real models and simultaneous requests; adjust with maintainer approval.

## Next: release and deployment
- Resolve applicable third-party license, source availability and resource provenance requirements. Public source availability alone is not a complete binary distribution audit.
- Publish approved multi-architecture images to GHCR, verify manifests and immutable commit tags. Improve traceability between tested and released images as needed.
- Automate deployment with least-privilege credentials, verified SSH host keys, serialized releases, health checks and rollback by immutable tag. Docker access is privileged. Never expose deploy secrets to untrusted PR jobs.
- Validate private ARM64 deployment, resource usage under realistic load, service isolation and restart/recovery. Confirm no adverse effect on other hosted services.
- Configure public DNS, reverse proxy, TLS, upload/timeouts and rate limits only after maintainer approval. Verify externally; provide a visible source/license link as applicable.

## Later / backlog
Odoo Sales beyond the MM-010 CRM scope; customer/order portal; validated commercial prices and physical print qualification; new materials/machines/features. Do not expand scope until current release gates are addressed.

## Technical debt and remaining validation
- Review the frontend npm audit findings in a separate dependency update.
  See [Frontend npm audit](#frontend-npm-audit--2026-12-04).
- **Administration follow-up.** Add individual administrator accounts,
  role-based permissions and multi-factor authentication in a later security
  milestone. Review frontend bundle size and lazy loading of the 3D viewer
  separately. Sidebar icons and additional mobile navigation refinements are
  optional design follow-up.
- **Native slicing validation.** The MM-011A local container used a read-only
  workspace and lacked OrcaSlicer. Its native estimate test could not qualify
  slicing or establish a regression. The native AMD64 and ARM64 CI jobs use
  the backend image with OrcaSlicer for integration coverage.
- **Production slicing under contention.** In MM-011E, the first local run of
  `test_real_quote_pins_revision_and_historical_receipt_across_activation`
  reached the existing OrcaSlicer timeout during observed host I/O pressure.
  Repeating that test in isolation and the complete Docker integration run
  succeeded with their original timeout and assertions. The local observation
  does not establish a cause or qualify production resource contention.
  Measure latency and timeout rates under representative concurrent load and
  storage activity during production qualification.
- **Commercial SQLite lease contention.** The lease-fencing test exhausted
  the 100 ms busy wait on the local container's writable filesystem before
  and after MM-010E, and later in CI run `47322136804` on tmpfs. The CI
  failure occurred when an already migrated database acquired a write lock
  for its schema check. A local held-writer test reproduced that unnecessary
  contention. The hotfix skips the schema transaction for version 3.
  A named Docker volume also exposed contention during connection pragmas
  and necessary migration and outbox locks. Each of these pre-transaction
  stages retries `SQLITE_BUSY` up to five times, with 500 ms of backoff
  in total and the existing 100 ms SQLite timeout per attempt. Longer
  contention can still surface as a storage error. The worker continues
  polling and reconciles an expired lease before another send. The unchanged
  lease test went from 0/50 to 30/30 on a local named Docker volume and
  passed 50/50 on restricted tmpfs with the fix. Production qualification
  still requires representative concurrent capture, cleanup and delivery
  on the deployment volume, with lock wait and transaction duration
  measurements and recovery after storage or worker interruption.
- Existing frontend lint failure: `react-hooks/set-state-in-effect` in the model-analysis effect of `frontend/src/App.tsx`. Reproduced from the pre-MM-003 `HEAD`; resolve in a focused viewer/state refactor without disabling lint rules. It is unrelated to concurrency/timeout error handling.
- MM-006 limits ingress rates/active requests and inactive uploads, but continuously slow bodies can occupy slots indefinitely. NPM may buffer before frontend controls apply; actual edge controls require deployment review. Partial-header attacks, NAT/shared budgets, IPv6 rotation, multi-instance budgets and distributed starvation remain limitations. No absolute upload deadline, disk quota, authentication or DDoS guarantee is added.
- No hard total request or geometry-processing timeout. Cancellation cannot forcibly stop a Python worker thread.
- Admission is local to one Uvicorn process; multiple workers/replicas require a separately designed shared limit.
- Representative resource/latency/load validation on the shared ARM64 VPS remains pending explicit deployment/test approval. Local synthetic tests are not a production load benchmark.
- MM-004 recovery intentionally leaves unrecognized/legacy folders and incomplete or mismatched metadata for approved operator review. Permission failures can postpone deletion; retention is not a disk quota or secure erasure guarantee. A crash before ownership metadata is complete can leave an unrecognized directory. Proxy buffering and active slicer output still need realistic disk-use validation.
- MM-005 intentionally exposes public machine IDs/labels/volumes, compatibility outcomes and final prices. Necessary review outcomes may imply availability; hiding raw flags does not hide that behavior. Public-labelled configuration must contain public data. Server/proxy access-log query/IP retention/redaction needs deployment review; API diagnostics omit exception payloads. CORS and hidden docs provide no authorization boundary.

### Frontend npm audit — 2026-12-04

The MM-011A lockfile produced 13 package findings in `npm audit --json`
(9 moderate, 3 high, 1 critical). The `--omit=dev` report retained only
`cross-spawn`. npm reports remediation available for all 13 entries.
The MM-011G.1 refresh returned the same counts and added an advisory range
that raises the `cross-spawn` remediation floor.
[Deployment artifact review](MM011G_DEPLOYMENT_QUALIFICATION.md#dependency-and-license-decisions)

| Affected package | Exposure | Candidate remediation for dependency review |
| --- | --- | --- |
| `cross-spawn` 7.0.6 (critical) | Production dependency graph through `@react-three/drei` → `cross-env`, also used by ESLint. The reported process-spawning risks apply on Windows. | Resolve to 7.1.1 or later within the supported 7.x range and verify the resulting lockfile. [Critical advisory](https://github.com/advisories/GHSA-ghv9-86vm-4v8m), [high advisory](https://github.com/advisories/GHSA-m6qr-m48x-3xhh), [advisory through 7.1.0](https://github.com/advisories/GHSA-w3gc-668g-rf8f) |
| `vite` 8.3.1 (high) | Development server and editor integration. The production container serves static assets with Nginx. | Update to at least 8.3.3 in the 8.3 branch and retest the development server and production build. [Vite advisory](https://github.com/advisories/GHSA-9jrq-w75r-8gcw) |
| `source-map-js` 1.2.1 (high) | Build tooling through PostCSS. | Resolve to 1.2.2 or later. [Advisory](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) |
| `zod` 4.6.5 (high) | Development tooling through `eslint-plugin-react-hooks`. | Resolve to 4.6.6 or later. [Advisory](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) |
| `minimatch` 10.2.6 and eight dependent lint packages (moderate) | ESLint, `@eslint/config-array`, `typescript-eslint`, and the `@typescript-eslint` packages `eslint-plugin`, `parser`, `type-utils`, `typescript-estree` and `utils`. | Update the lint dependency chain to support `minimatch` 11.0.8 or later. Review compatibility before crossing the current parent packages' 10.x ranges. [Advisory](https://github.com/advisories/GHSA-c859-jr93-m5j4) |

The production dependency graph includes platform-specific build and CLI
dependencies. The final Linux image copies only static output from the Node
build stage and runs Nginx. Prioritize the Windows toolchain finding and confirm
the updated dependency graph with full and production-only audits during the
separate review.
