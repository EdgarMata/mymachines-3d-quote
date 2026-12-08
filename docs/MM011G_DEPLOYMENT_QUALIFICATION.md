# MM-011G — Consolidated private deployment qualification

MM-011G.1 prepared the plan. MM-011G.2A completed the authorized read-only
inventory. MM-011G.2B isolated qualification, production changes and public
activation each require their own authorization. Keep evidence, identifiers,
private paths, network topology, pricing, configuration and backups in the
operator's private records.

## Verified baseline

- At preflight start, the working tree was clean. Local `main`, `origin/main`
  and the GitHub `main` ref checked over HTTPS matched
  `ef8df04f1d577296ab584d690463db84f9c6e10f`. The direct change from
  `a9b6afa790f25adcf796b64c0ccc90bd39818baa` affected only `AGENTS.md`,
  `README.md` and files under `docs/`.
- Both native architecture jobs and the Odoo addon and commercial delivery
  job passed on the implementation commit.
  [CI run 47510414057](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47510414057)
  The documentation commit also has a successful
  [CI run 47512603116](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47512603116).
- `docker compose config --quiet` passed locally with placeholder inputs on
  the development and production manifests, each with and without the
  optional delivery overlay. This checks rendering and requires no services
  to start. It leaves the host-specific overrides, mounts and networks to
  qualification.
- The previous private rollout records a working quote application and CRM
  worker, addon `18.0.2.0.2`, template policy version 2, three delivered
  messages and commercial forms and email delivery disabled. Treat those
  records as historical reference for comparing the live inventory.
  [Project status](PROJECT_STATUS.md#mm-010d5--private-template-deployment-complete)

## Target deployment and artifact selection

| Component | Required change or verification |
| --- | --- |
| Frontend | Update together with the API. Serve the static quote and administration bundles, `appearance.js` and SPA deep links. MM-011G.2C proposes a digest-pinned Nginx 1.30.8 Alpine base. The `node:24-alpine` build stage supplies the bundles. Qualify routing and private HTTPS before enabling the admin API. |
| Backend | Use the matching FastAPI image based on `python:3.13-slim` with one Uvicorn process. The official OrcaSlicer AppImage is pinned at **2.4.2**, with separate SHA-256 checks for native AMD64 and ARM64. Preserve the private pricing mount, effective quotation limits and approved profiles. |
| Worker | Qualify the compatible `backend/worker.Dockerfile` image (`python:3.13-slim`). Update the worker if the current artifact cannot be verified against the candidate contracts. Only this process gets the read-only Odoo secret mount and the existing private RPC network. It has no published ingress, a read-only root filesystem and bounded tmpfs. Preserve its destination binding and existing approved CRM scope. |
| Persistence and settings | Keep the existing commercial store. Provision separate private admin and managed configuration stores. Keep optional analytics storage independent if already required for approved evidence. Review API and worker settings together. |
| Administration and profiles | Provision the private operator and explicitly stage managed configuration and the immutable library before enabling their switches. Preserve effective private prices and exact profile bytes. |
| Operations pages | Verify protected Integrations, Storage, Security and audit reporting. The Analytics page shows effective gates. Production browser analytics reporting remains unavailable by design, even if a preview database exists. Leave measurement and attribution disabled. |
| Odoo | The installed addon `18.0.2.0.2` matches the target contracts. Preserve the existing installation scope, private RPC gateway and disabled email profile. Prove the candidate worker against the same addon release in isolation. An Odoo upgrade would require its own approval. |

Use [development Compose](../docker-compose.yml) for local work. It builds
from source and publishes development ports on the host. For the private
production stack use [production Compose](../docker-compose.prod.yml) with
reviewed private overrides and, when needed, the
[delivery overlay](../docker-compose.delivery.yml) and `commercial-delivery`
profile. Production has no published backend port. The frontend bridges the
application and reverse-proxy networks. The production manifest requires the
approved private pricing JSON, exact-IP NPM trust file and an image tag.
Record the rendered service graph privately without dumping secrets.

Select the native platform and pin each approved image to its immutable digest
(or record the immutable local image ID and verified archive for a local-only
transfer). Record source commit, platform, base-image digests, SBOM, build
provenance and the OrcaSlicer checksum. Verify the same artifacts on the
qualification and target platforms. Reuse an approved pair if available, or
request approval for a private build and artifact transfer. Capture the old
images before replacement. The manual [publication workflow](../.github/workflows/publish.yml)
requires successful CI for the exact `main` revision being dispatched and
publishes both a commit tag and `latest` for frontend and backend. It has
no worker artifact. Implementation CI success alone neither publishes an
image nor authorizes use of that workflow. See the
[OrcaSlicer source and checksums](../third_party/orcaslicer/SOURCE.md) and
[Docker image digests](https://docs.docker.com/dhi/explore/security-concepts/digests/).

## MM-011G.2A read-only inventory

Record the following in a restricted operator log. Mark unavailable evidence
as unknown and defer write-dependent checks to a separately approved stage.

1. Capture live platform, Docker and Compose versions, project and service
   topology, approved override names, current image IDs, digests and provenance,
   health and restart status, known-good rollback artifacts, and the health of
   both Odoo portals and other services sharing the host.
2. Inventory the actual client access restriction, TLS termination and redirects,
   NPM listener and private access policy, immediate proxy peers and header
   handling, inner Nginx routing and Uvicorn trust, host and network reachability,
   request limits and buffering. Verify the effective configuration or obtain
   approved private evidence when a value cannot be observed read-only.
3. Identify mounted volumes, filesystems and shared pools, actual owner and
   permissions, private configuration origins and profile versions, database
   schemas, sizes, sidecars, allocated pages, quotas and free space. Record
   existing resource limits and available operational measurements separately
   from measurements still needed in qualification.
4. Identify effective production feature gates, service settings and storage
   limits using an allowlist of non-secret fields. Record configuration mode,
   revision availability and the engine/profile provenance. Inventory the
   locations and verification status of existing backups and previous rehearsal
   evidence. Privately check availability of the original prices and profile
   bytes from the approved sources.
5. Record redacted outbox/receipt counts and state summaries, unresolved leases,
   attempts, held or admitted email, and whether destination-side evidence is
   available. Verify the already approved installation, company and team scope,
   worker-only credential mount metadata, credential expiry metadata, installed
   addon version, private RPC route and policy binding evidence where read-only
   access permits. Preserve delivery and email policy identities in private
   evidence. A local worker heartbeat alone cannot confirm destination access.

Use existing read-only observations, or a method reviewed for read-only access
to the state in question. Some application status commands can open writer
stores, and signing in creates a session. Defer those actions and any delivery
or recovery operation to a separately approved stage. Avoid reading or
printing credential contents, raw request or message data, environment dumps
and customer-specific records. Do not copy production data or secrets out of
the host under the inventory authorization.

### Sanitized inventory findings

- The running frontend, API and worker share an older approved ARM64
  application revision. The backend build metadata confirms OrcaSlicer 2.4.2.
  The quote frontend serves static assets, the API responds to `/options`,
  both Odoo portals responded to static HTTPS checks, and the worker reports
  healthy. The retained prior image set is a rollback candidate. It needs a
  compatibility rehearsal with the selected recovery state.
- The quote origin redirected HTTP to a valid HTTPS endpoint and required
  authentication for the frontend and API. NPM terminates TLS and the HTTP
  application listener sends its own scheme to ASGI. Existing outer header
  handling and proxy trust require explicit review for the quotation vhost
  before using forwarded scheme or client identity for administration. Keep
  the private access restriction and enforce bounded sign-in request buffering
  at the relevant proxy layers. The application services expose no host ports.
- The shared commercial store uses local persistent Linux storage with
  owner-only permissions and schema 3. The deployed release's effective 32 MiB
  payload and 64 MiB main-file budgets are below the proposed 256/512 MiB
  budgets. The API and worker currently use the same commercial limits.
  Observed filesystem and memory headroom are point-in-time. Qualify SQLite
  locking, multipart spooling, journal and backup growth, proxy buffering and
  real slicing before approving new limits or shared-host capacity.
- Odoo 18 has addon `18.0.2.0.2`. The checked installed source matches the
  target CRM and email contracts. Both CRM receipts matched across the
  source and scoped destination. All three native email receipts had state
  `sent`, with two historical source email events held and unadmitted.
  Preserve the destination, role and original policy evidence. No test RPC
  delivery, sign-in or email admission was performed.
- Current backup artifacts and their manifest cover the Odoo database and
  filestore. A separate earlier restore is documented and has successful
  verification markers. The newest set was inventoried by metadata. Its
  restore and a current combined quotation and Odoo recovery point remain
  unverified. Retain the prior SQLite checkpoint and image rollback targets.
- Implementation CI exposes native frontend and backend SPDX inventories,
  including ARM64 image identifiers. A deployable matching set and complete
  provenance are still required. The worker needs its own native artifact
  inventory and SBOM. The packaged slicer and native dependencies need
  corresponding source review tied to the exact artifacts. Keep coverage and
  image security disposition distinct from the npm audit.

## Private administration and trusted HTTPS

Prefer retaining the existing private NPM access restriction for the entire
quotation origin during the private pilot, if MM-011G.2 verifies it. Cover
`/admin` and `/api/admin` and both route families' descendants, including
trailing slashes and direct navigation. Require the existing approved private
connection or access policy before reaching either route family. Restrict host
ports and Docker networks so clients cannot reach the inner frontend or
backend around that restriction. Before opening quotation to the public, deny
both administrative route families at the public edge and retain a separate
private operator ingress with its own exact same-origin administration
configuration. Hidden navigation and static SPA files confer no authorization.

The production manifest already requires exact-IP proxy trust for client
identity. It does not configure end-to-end administration HTTPS trust. The
current inner Nginx listens on HTTP and sets `X-Forwarded-Proto` to `$scheme`.
If NPM terminates TLS and talks HTTP to it, this becomes `http`. The backend
rejects production administration unless ASGI reports `https`. For that
layout, stage a reviewed configuration that derives scheme from the verified
TLS terminator and conveys it only through the trusted proxy chain:

- NPM terminates verified HTTPS and writes canonical client identity and
  scheme headers from that connection, overwriting client-supplied values.
- Inner Nginx verifies the immediate NPM peer (before real-IP rewriting),
  retains the exact-IP client trust model and sends only the verified client
  identity and scheme to the backend. Assert the trust mapping at restarts
  and whenever proxy peers change. Never trust a shared bridge range.
- Configure Uvicorn to accept proxy information only from the actual inner
  frontend peer. Prove that forwarded headers from untrusted sources cannot
  supply HTTPS or enter a trusted client's rate-limit bucket. Verify redirect
  and protected-route behavior for plain HTTP. Keep the existing quotation
  ingress limits and cap the body of `/api/admin/login` before proxy
  buffering, consistent with the application's 2 KiB limit.

Set `ADMIN_ORIGIN` to the canonical private HTTPS browser origin, without a
trailing slash or explicit default port. Protect the `ADMIN_STORAGE_DIR` mount.
After verifying an existing store's identity or freshly provisioning a new
one, qualify `ADMIN_ENABLED` within that private path only. The API requires a
valid session for protected reads and also checks exact Origin and a session-bound
CSRF token for mutations. Sign-in requires exact Origin. Verify the host-only
`__Host-` cookie (`Secure`, `HttpOnly`, `SameSite=Strict`, path `/`), absolute
eight-hour expiry, logout and revocation. Sign-in admits eight verifications
per 60 seconds per store, two at a time per API process, and the store retains
at most 16 sessions. Keep authentication bodies, tokens, cookies and CSRF
headers outside diagnostic logs.
[Administration controls](ADMINISTRATION.md#sessions-and-authorization) ·
[Proxy identity](ABUSE_PROTECTION.md) ·
[Nginx real-IP module](https://nginx.org/en/docs/http/ngx_http_realip_module.html)

## Private stores and migration

Mount entire owner-only directories on local Linux storage with reliable
SQLite locking. Use mode `0700` for directories and `0600` for store files and
private artifacts. Keep the stores separate, outside the checkout, build
context, images and web roots. Match the effective user and group of every
writer. The delivery overlay sets the API and worker to `10001:10001` so both
can use the same commercial directory. Verify ownership and read or write
access safely in the actual runtime. Avoid recursive ownership changes on
shared or unrelated paths. Provision the private parents before the operator
commands. Restrict backups and any temporary copies to the same operator scope.

| State | Deployment and recovery contract |
| --- | --- |
| Administration, schema 1 | `ADMIN_STORAGE_DIR` and `admin.sqlite3`, 256 KiB main-file page budget plus journal. Provision a fresh store interactively as the backend runtime user with `python -m app.admin_operator provision`. The command on an existing store replaces its verifier and revokes sessions. Treat that as a separate credential action. After restoring, revoke all sessions with `python -m app.admin_operator revoke-sessions` before reopening ingress. |
| Configuration, schema 2 | `CONFIGURATION_STORAGE_DIR` and `configuration.sqlite3`. Schema 1 uses a 16 MiB main-file budget and schema 2 uses 48 MiB. Plan for immutable configuration revisions, drafts, audit and profile BLOBs together. Preserve the original approved profile tree for rollback to a legacy image as well as the managed database. Reserve audit, revision and page capacity for activation and rollback. |
| Commercial, schema 3 | API and worker share `COMMERCIAL_STORAGE_DIR` and `estimates.sqlite3`. Preserve estimates, retained STL BLOBs, requests, outbox leases, reconciliation evidence, CRM receipts and email queue receipts with their policy and destination bindings. Verify the old and new artifacts' compatibility on a restored copy. |
| Analytics, schema 1 | Separate optional `COMMERCIAL_ANALYTICS_STORAGE_DIR` and `analytics.sqlite3`. Existing eligible evidence has its own backup, capacity and retention. The default configured budget is 8 MiB and retention 30 days. Keep preview state in the isolated environment and leave production collection, attribution and production browser reports gated. A missing optional store needs no initialization for this rollout. |
| Transient state | Private API processing workspaces and multipart spooling, proxy request buffers, plus worker scratch. The delivery overlay provides a 512 MiB `/project/tmp` tmpfs to the API and a 16 MiB `/tmp` tmpfs to the worker. Verify the actual spooling locations, filesystem and cgroup accounting. Recover abandoned workspaces through the existing lease-aware bounded sweep. |

**Configuration order for the approved maintenance stage**

1. Identify the effective current mode and store. Keep management switches
   disabled on an uninitialized store. Use the approved private `PRICING_CONFIG_PATH`,
   effective printing catalogue and original installed printer, filament and
   process files. Verify pinned OrcaSlicer 2.4.2, profile selection and flags,
   byte fingerprints and the actual enabled printer overrides. A mismatch or
   missing approved active input blocks bootstrap. Never substitute demo prices
   or newly installed profiles.
2. From the approved backend image, in the intended environment and as its
   runtime user, run `python -m app.configuration_operator bootstrap` for a new
   store. The command builds schema 1 from the effective inputs and checks that
   enabled printer overrides match the approved copy. If the store is already
   at schema 1, use its existing active revision. Verify the canonical quote
   options and price parity against the current installation in isolation.
3. Take a consistent schema 1 checkpoint and preserve its original profiles.
   Run `python -m app.configuration_operator initialize-profiles` with the same
   approved engine and profile inputs. The migration to schema 2 is atomic and
   validates the current bytes. It retains available historical originals and
   reports unavailable revisions. Review every unavailable revision as a
   historical rollback limitation. Approve deployment only when the active and
   designated rollback bundles are verifiable. Preserve original IDs, digests,
   historical estimates and draft state. If schema 2 already exists, verify it
   and its provenance in place and skip initialization.
4. Set `CONFIGURATION_MANAGEMENT_ENABLED` and `MANAGED_PROFILES_ENABLED` only
   after the expected schema, parity and active bundle checks. Verify that an
   estimate pins a coherent revision, price and bundle. Test an exact-byte
   rollback in isolation and preserve the original runtime inputs for recovery.
   [Configuration bootstrap](CONFIGURATION_MANAGEMENT.md#operator-bootstrap) ·
   [Profile migration and recovery](PRINT_PROFILE_MANAGEMENT.md#initialization-activation-and-recovery)

**Capacity and settings**

Review the development defaults of 50 MiB per STL, a 51 MiB request body budget,
256 MiB manufacturing aggregate payload, 512 MiB SQLite main file and 90 days
of manufacturing retention. Existing explicitly configured limits take
precedence. Apply reviewed commercial page, payload and estimate, request and
manufacturing retention settings consistently to the API and worker. Retain the
request for at least as long as both the estimate authorization and the
manufacturing retention period. Check effective limits at both layers after
restart. Startup settings are deployment-controlled. Saved preferences are
proposals and existing expiry timestamps and unresolved records remain in
place. Smaller legacy budgets may leave manufacturing unavailable without
changing anonymous quotation. Capacity qualification does not open production
forms. [Storage settings and limits](STORAGE_AND_SECURITY_ADMINISTRATION.md#preferences-and-deployment)

Size allocation for current data, anticipated retained rows, journals or WAL
and shared-memory files, uploads, workspaces, proxy buffering, logs, images and
both recovery and restore copies. Account for reservations and competitors on
the same backing store. Payloads are included in their databases. Free-space
views can share a pool, so count actual available capacity once. A SQLite page
budget is not an OS quota. Set qualification thresholds from measured peak
space and memory on the intended layout and allow for bounded concurrent
capture, delivery, cleanup and monitoring. MM-011F observed about 479 MiB
peak RSS in the combined local test process, 50 MiB of multipart spooling and
about 62 MiB of main-file allocation during a capacity-rejected write. The
local test used a stubbed slice and includes client request copies. Measure
actual API, OrcaSlicer, NPM/Nginx and worker peaks and journal growth in the
isolated deployment layout. The application allows one heavy processing slot
per API process by default and a 60-second slice deadline. The inner proxy
allows 90 seconds of upstream read inactivity. Recheck effective limits rather
than using these values as a host capacity forecast.
[Storage accounting](STORAGE_AND_SECURITY_ADMINISTRATION.md#storage-accounting) ·
[Processing limits](DEPLOYMENT.md#processing-admission-and-slicer-timeout-mm-003)

## Recovery checkpoint and isolated restoration

During the authorized window, close quotation and operator ingress to new
work and quiesce the delivery worker. Let in-flight quote processing drain.
Allow already started deliveries to reach a known result within the approved
bounds. An interrupted RPC is uncertain even if its process stopped. Record
outstanding leases and attempts and preserve their reconciliation state.
Stop the application writers and background cleanup before the coordinated
checkpoint. Frontend maintenance handling, NPM, Odoo and unrelated services
can stay available if the relevant quote paths are closed and the approved
Odoo recovery procedure can produce consistent evidence. Any change to shared
services or any production Odoo stop requires its own authorization.

At one recorded cutoff, capture the private stores and required sidecars with
a supported consistent procedure such as the SQLite Backup API with writers
paused. Capture approved pricing, catalogue and original profiles, image
identity and archived rollback artifacts, deployment and proxy configuration,
trust and feature-gate settings, mount and ownership metadata and secret-store
references. Keep permitted private content encrypted and access-restricted.
Record source schemas, retained counts and relevant immutable identifiers and
fingerprints in the private checkpoint manifest. Capture synchronized outbox and
receipt evidence for CRM and email, including attempts, held and admitted
states, frozen mail policy, native queue state and accepted Message-IDs. Obtain
a verified, matched Odoo PostgreSQL and filestore recovery point with the
corresponding addon source and matching integration evidence through the
approved Odoo procedure. If the destination evidence cannot be tied to the
source checkpoint, keep delivery paused until it is reconciled. A file copy
or a matching checksum establishes only part of the backup verification.
[SQLite Online Backup API](https://www.sqlite.org/backup.html) ·
[Odoo integration](ODOO_INTEGRATION.md)

Rehearse restoration in an isolated network with no production egress. Use
synthetic data for qualification unless a separately approved private copy is
needed to verify recoverability. Use isolated credentials and a synthetic
Odoo destination for delivery exercises. Restore volumes with their correct
ownership and check integrity, foreign keys, schema versions and retained
record counts. Compare private configuration, payload and bundle digests.
Start both the candidate and the proposed rollback stacks as applicable.
Validate HTTPS and session recovery, the quote API and a real synthetic slice,
known configuration and profile activation/rollback, lease recovery and
idempotent receipt reconciliation. Test that the source and simulated
Odoo destination recover to compatible states. Record the actual restore
steps, observations and time taken, along with any gaps. Independently
validate any production checkpoint created at rollout before relying on it.

**Rollback and records after the checkpoint**

- Hold ingress and workers again and capture the failure-state volumes and
  evidence before restoring anything. Prefer the verified compatible previous
  images and settings with the newest intact data. Confirm source schema 3
  compatibility. A backend expecting schema 1 cannot open a schema 2 managed
  configuration store as schema 1. Use a rehearsed compatible stack, the
  verified legacy JSON/profile inputs if parity was established, or a targeted
  configuration restore. Preserve the newer revisions, profiles and audit
  evidence for reconciliation. Roll back coordinated API and worker settings
  together.
- If a commercial point-in-time restore is necessary, compare the pre-change
  and failure-state snapshots. Account for all later estimates, requests,
  retained payloads, outbox records, policy bindings and destination receipts.
  Preserve records with a reviewed supported recovery procedure. No automated
  restore sequence here merges later live records. Keep writes paused when a
  supported reconciliation path has yet to be verified. Never overwrite the
  only remaining copy of a post-checkpoint record.
- Resolve uncertain deliveries through the existing scoped receipt lookup on
  the original installation for the same request and, for mail, the same
  role and policy. Match durable receipts before permitting any authorized
  replay. If an authoritative lookup shows a missing receipt, verify replay
  eligibility against the original frozen event before individual approval.
  Hold ambiguous results and leave historical held events untouched. A queue
  acceptance receipt is not evidence of SMTP submission or inbox delivery.
  Never rewind Odoo automatically as part of application rollback. A shared
  Odoo point-in-time restore can affect unrelated activity and requires its
  own authorization and reconciliation.
  [Delivery and reconciliation](COMMERCIAL_DELIVERY.md) ·
  [Transactional email](TRANSACTIONAL_EMAIL.md)

## Focused qualification matrix

Use the successful implementation CI, MM-011F capacity evidence and prior
private Odoo checks as supporting evidence. The following checks close gaps
specific to the candidate artifacts, intended storage and ingress. Perform
load, write, failure injection, expiry and recovery checks in isolation with
synthetic inputs. For an authorized rollout, use bounded compatibility checks
and read-only evidence on existing production records. Keep production
mail, CRM record creation for tests and historical email admission outside
this qualification. Avoid repeating visual or SMTP regressions without an
identified risk.

| Qualification | Evidence and pass condition |
| --- | --- |
| Private mounts | Inventory actual filesystem and resolved volume, API/worker UID and GID, owner-only modes and absence of public or image-layer copies. A controlled isolated restart preserves access for intended processes. |
| Disk headroom | Record available space on each backing pool, allocations, main files, sidecars, temporary work areas and space for recovery and a restore. Measured worst approved overlap and retained data fit with a documented reserve. |
| Persistent SQLite contention | Run `test_lease_fencing_with_competing_workers_and_recovery` and the focused persistent-storage checks on an equivalent Linux volume. Preserve bounded lock waits and assertions. Record the filesystem and queue transitions. Earlier timeouts on a local filesystem, CI tmpfs and a named volume informed the hotfix. The in-memory pass does not qualify an installed Linux volume. Require correct lease fencing and explained contention within the tested retry bounds. [SQLite backlog](ROADMAP.md#technical-debt-and-remaining-validation) |
| Concurrent capture, cleanup and delivery | Exercise separate API and worker processes against the same isolated store while cleanup runs. Successful captures persist complete atomic state. Rejected writes leave no partial records. Active leases and retained evidence survive. Compare CRM and email receipts against the isolated destination. |
| Maximum STL retention | Admit a valid synthetic 50 MiB STL through the candidate HTTP path in the isolated preview. Verify exact retained bytes, capacity-bound rejection and atomic rollback at configured limits, plus retention under pending deliveries. Keep production form capabilities off. |
| Real OrcaSlicer and resources | Use the intended native architecture and real pinned slicer on an ordinary and a representative high-cost synthetic case. Record elapsed time, API and slicer memory, cgroup events, proxy buffering, worker load, disk and tmpfs peaks. Validate busy and timeout cleanup, available reserves and absence of shared-service degradation. |
| Workspace recovery | In isolation, interrupt processing and restart. Detect stale workspaces, keep live leases intact, observe bounded cleanup and verify scratch reuse. |
| HTTPS and proxy trust | From the planned private client path, verify canonical HTTPS and correct ASGI scheme and client identity. Verify private path restrictions, rejection of untrusted proxy assertions and absence of direct exposed frontend/backend access around the edge. For a future public ingress, verify administrative paths are denied there independently of anonymous quote access. |
| Admin session and API | Verify shell and deep links after private access checks, session required for protected reads, cookie flags, origin and CSRF enforcement, login size and rate limits, expiry, logout and restore revocation. Verify admin responses are uncached and credentials never appear in diagnostics. |
| Managed configuration | Exercise explicit bootstrap on protected inputs and compare options, canonical price and currency, availability and profile mapping. The initial candidate matches the approved quote behavior and can activate and roll back coherently. |
| Profile migration | Check schema 1 to 2 on a restored copy, inventory active and available historical hashes, validate that an in-flight estimate pins its bundle, and verify exact-byte rollback with the candidate engine. |
| CRM and email evidence | Compare source outbox and destination receipt states before and after the approved maintenance. Preserve historical estimates and requests, CRM and email receipts, stored mail, Message-IDs, held events and the original policy bindings. Confirm no unplanned sends, duplicates or replay. |
| Worker destination | Verify private RPC scope, certificate trust, unchanged installation/destination binding and the worker's local heartbeat. Use existing scoped receipt evidence or a separately approved read-only lookup. Exercise lost-response reconciliation and mismatch review against the synthetic destination. |
| Feature gates and service health | Confirm anonymous quotation and the approved private CRM operation remain available, both Odoo portals and other services stay healthy, and intended private management is reachable only through the authorized path. Confirm public forms, manufacturing requests, mail, production analytics, attribution and marketing stay disabled. |

## MM-011G.2B isolated qualification procedure

Start only after explicit approval. Qualify on a separate Linux host or VM
with native ARM64 and a writable local ext4 bind volume with equivalent
permissions and locking. An AMD64 run can provide functional evidence but
leaves ARM64 resource and artifact qualification open. Use the approved
source with a recorded immutable image set, or build that set outside
production under the isolated authorization. Record base images, platform,
checksums, SBOMs and runtime limits. Establish egress isolation before
starting services. Runtime networks must reach only the isolated peers and
test clients, with no route to production Odoo or external delivery services.
Use dedicated test certificates, synthetic credentials, data stores and
mounts. The completed production credential rotation is separate from this
phase. The isolated Odoo/PostgreSQL destination uses synthetic state and
allows no external SMTP transport.

1. Seed a schema 3 commercial store with synthetic CRM and email receipts,
   held events, a retained STL and an ambiguous prior delivery for recovery.
   Use synthetic private pricing and approved redistributable test profile
   bytes for bootstrapping. Compare the legacy JSON quote baseline against
   managed schema 1 and then schema 2. Test exact-byte profile and configuration
   activation and rollback with the real slicer, including a quote pinned
   before activation.
2. Exercise the existing lease-fencing and contended-finish checks on the
   persistent bind mount. Run API capture, bounded retention cleanup and
   delivery in separate processes. Require preserved leases, durable matching
   receipts and controlled errors within the existing timeouts, including
   reconciliation after an uncertain result. Record SQLite sidecars, page peaks
   and separate CPU, RSS and temporary storage measurements for the API, worker,
   slicer and proxies.
3. Run a synthetic 50 MiB valid STL through the isolated ingress in development
   preview with the target limits. Verify the exact retained payload, atomic
   capacity rejection and ordinary and high-cost real slicing. Exercise
   cancellation or a controlled restart with a live workspace and stale
   scratch data. Verify lease-aware cleanup and measure multipart spooling,
   tmpfs and cgroup peaks with production-equivalent limits. Keep the preview
   profile isolated from the production-mode HTTPS checks.
4. Bring up the proposed private HTTPS chain with locally trusted test TLS and
   the candidate in production mode. Verify the authentication gate and lack
   of direct route exposure, explicit peer trust and forwarding, HTTPS cookies,
   exact Origin and CSRF, session expiry and revocation, and login size and
   rate limits. Check duplicated or unexpected forwarding metadata stays
   ineffective at an untrusted ingress. Production feature gates must stay off.
5. Quiesce the synthetic writers and rehearse a consistent backup and restore
   of the private stores and matching destination data and filestore. Compare
   permissions, schemas, integrity, exact profile and commercial payload bytes,
   retained requests, receipt state and held events. Start the compatible
   rollback target and exercise recovery with a post-checkpoint receipt, an
   ambiguous lease and a mismatched destination. Compare records before any
   replay. Require exact quote/profile rollback and no duplicate deliveries.
   Revoke restored admin sessions before allowing access.

Keep raw logs and measurements private and record pass/fail by the existing
qualification matrix. These tests require no production copy. If a later
check specifically needs actual retained data, state which records cannot be
represented synthetically and seek separate approval for the minimum isolated
copy, its handling and removal before proceeding.

### Local AMD64 evidence

The candidate images were built from the approved sources. The isolated
AMD64 functional tests used a writable ext4 bind and synthetic fixtures.
Profile migration, real slicing across activation and exact-byte rollback,
workspace leases, bounded SQLite contention and private HTTPS administration
passed. At the proposed storage limits, the real 50 MiB input was retained
byte for byte while the API cleaned expired records and a separate worker
recorded a synthetic CRM receipt. The held mail remained untouched. At a
tighter budget, a second insert was rejected atomically. A 16-part model
estimated successfully. The 49-part case hit the existing slicer deadline
and returned a controlled HTTP 504. The local peak measurements include a
50 MiB multipart spool and approximately 435 MiB in the API cgroup, 155 MiB
OrcaSlicer RSS, 61 MiB in the worker cgroup and 63 MiB in the proxy cgroup.
Keep the runtime limits pending measurements under representative native
ARM64 load.

The proxy qualification used an isolated Nginx edge and no published host
ports. Use explicit login locations at both proxy layers so the body cap and
forwarding policy apply together. Qualify the actual NPM and ASGI peer trust
independently. The disposable Odoo test verified reconciliation without
resubmitting the committed request. The AMD64 artifact evidence includes
frontend and worker SPDX inventories and the backend's Debian and Python
package inventory. The embedded slicer and native ARM64 release artifacts
still require the exact-image security and license checks below. Keep scoped
delivery evidence, the next credential expiry and raw qualification data in
restricted records.

The combined recovery rehearsal restored the private SQLite stores and the
synthetic Odoo PostgreSQL dump and filestore into separate volumes. Verify the
owner and permissions of the restored Odoo volume root as well as archived
files before starting Odoo. Wait for the final PostgreSQL listener before
restoring into a newly initialized destination. The rehearsal preserved the
post-checkpoint receipt in its original environment, reconciled an ambiguous
lease by lookup only, and checked that a mismatched destination reached review
without delivery. Restored operator sessions were revoked. The previous
application revision gave the same real quote in legacy JSON mode, and its
worker read a restored schema-3 copy. Verify executable image inputs keep
their required source permissions when building the rollback artifact.

### Native ARM64 shared-host attempt

Health probes passed before and after the shared-host attempt. The laboratory
used a bounded ext4 filesystem backed by the same physical storage as
production. The I/O safeguard stopped the first native build during backend
dependency installation. Candidate artifact export and the native runtime
rehearsal remain pending. The operator record retains the host measurements,
thresholds, configuration and stop evidence. Reuse the AMD64 evidence and
repeat only the outstanding
native checks on a dedicated ARM64 host with writable ext4 and independent
storage. Keep artifact acquisition separate from runtime and transfer the
exact qualified archives privately. Recheck storage and production health
when loading those archives during an approved maintenance window.

[CI run 47531924220](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47531924220)
passed all three jobs. Its ARM64 frontend and backend SPDX inventories are
available. CI retained inventories without deployable image archives or an
ARM64 worker inventory. Preserve the approved source identity, resolved base
digests and slicer checksum, then record the image IDs and archive checksums
after a successful native build. Deploy only the exact reviewed artifact set.

### Qualification results

The AMD64 column covers isolated synthetic evidence. The ARM64 column covers
the outstanding deployment qualification. CI signals are called out where
relevant.

| Qualification | AMD64 | ARM64 |
| --- | --- | --- |
| Build and test approved source in CI | Passed | Passed |
| Protect production during the shared-host attempt | Not applicable | Passed. The stop guard acted and production health checks remained stable. |
| Shared-host build, disk isolation and resource safety | Not applicable | Failed. The I/O stop threshold was reached before the backend image completed. |
| Matching deployable frontend, API and worker, exact provenance and inventories | Not verified | Not verified. CI retained frontend and backend inventories only. |
| Private mounts and runtime network isolation | Passed | Not verified. Only source and build acquisition were staged. |
| Persistent SQLite contention, lease ownership and fencing | Passed | Not verified in the target isolated runtime. |
| Concurrent capture, cleanup and worker reconciliation | Passed | Not verified |
| Exact 50 MiB upload, slicing and retained STL integrity | Passed | Not verified |
| Capacity exhaustion and atomic rollback | Passed | Not verified |
| Ordinary and higher-cost real slicing, timeout and measured runtime peaks | Passed | Not verified. CI real slicing does not include this resource rehearsal. |
| Temporary workspace recovery after interruption | Passed | Not verified in the target isolated runtime. |
| Configuration bootstrap, profile initialization and migration, exact rollback and receipt provenance | Passed | Not verified. CI covers ordinary integration checks. |
| Generic private TLS proxy, trusted scheme, private route families, administrator session and login controls | Passed | Not verified on the intended edge. |
| Exact NPM HTTPS chain and reviewed quotation vhost configuration | Not applicable | Not verified |
| Coordinated SQLite, PostgreSQL and filestore restoration and compatible application and worker rollback | Passed | Not verified |
| Held email and receipt preservation, no replay, ambiguous lookup and destination mismatch | Passed | Not verified with the native candidate. |
| Candidate feature gates and service health | Passed | Not verified. The current production baseline stayed healthy during the attempt. |
| Exact-artifact vulnerability, provenance and license disposition | Not verified | Not verified |
| Production upgrade, delivery changes or restoration | Not applicable | Not applicable |

## MM-011G.2C off-host ARM64 qualification

The ARM64 job in [CI run 47531924220](https://github.com/EdgarMata/mymachines-3d-quote/actions/runs/47531924220)
completed ordinary native builds and tests. The isolated AMD64 rehearsal
supplies affirmative functional and recovery evidence. The ARM64 production-host
attempt stopped at the I/O threshold. Preserve all three records and keep the
production host out of the build path.

### Hosted runner feasibility and budgets

GitHub lists `ubuntu-24.04-arm` for public repositories as a native Linux
VM with 4 vCPU, 16 GB RAM and 14 GB SSD. Measure actual available space
before work begins on each fresh VM, including Docker storage, the test
bind and the scanner import. Record the filesystem type and test SQLite
locks on a writable ext4 bind. An inventory of runner tools, filesystem
type or nominal disk size cannot establish contention behaviour. Docker
layers, builder cache and archives may consume the same pool. Standard
hosted jobs have a six-hour execution ceiling. This workflow budgets 5,
90 and 45 minutes for its respective jobs. Use standard hosted compute for
this repository's own software qualification and review organization
settings, Actions usage and artifact storage before dispatch.
[Hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) ·
[Actions limits](https://docs.github.com/en/actions/reference/limits) ·
[Acceptable Use Policies](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies)

| Workload | Evidence and provisional budget |
| --- | --- |
| Sequential native application builds and focused tests | ARM64 Node, Python and Nginx base layers total approximately 135 MB compressed across their registry manifests. The verified ARM64 slicer AppImage is about 129 MiB and its inspected payload expands to about 375 MiB. On AMD64, the previous API, frontend and worker sizes reported by Docker were approximately 1.64 GB, 94 MB and 176 MB respectively. Budget 4–6 GiB for application images, build cache and intermediate layers. The candidate job requires at least 7 GiB free initially and checks space again between phases. Actual peak remains unmeasured on GitHub. |
| Quote tests and persistent state | AMD64 measured a 50 MiB upload spool, a roughly 435 MiB API cgroup peak and roughly 62 MiB main SQLite file during rejection. The native harness uses a 64 MiB commercial main-file budget for the rejection scenario, a 512 MiB API scratch mount and the existing 60-second slice deadline. Use enough space for journals, proxy buffering and retained data. Record elapsed time and cgroup peaks on ARM64. |
| NPM, Odoo and PostgreSQL rehearsal | The surveyed official ARM64 NPM 2.17.1, Odoo 18 and PostgreSQL 16 descriptors total about 1.32 GB compressed. Reserve an estimated 4–6 GiB for their layers and 2–4 GiB for synthetic state, checkpoints and restore overlap. Pin the actual versions for the next rehearsal and measure those exact inputs. The planned recovery uses version-matched fixtures and a compatible previous application and worker. |
| Exact artifact export and scanner | Allow an estimated 1–3 GiB for sequential compressed image archives and workspace. The earlier downloaded Grype DB occupied about 3.5 GiB during import, before validating it. The scanner has its own VM and an 8 GiB starting free-space requirement for the database, import and report. |

These are planning allowances and observed measurements as labelled. The
14 GB runner warrants a focused rehearsal with explicit checks of the
actual pool. Plan the full rehearsal on an authorized independent ARM64
machine with 4 vCPU, 16 GiB RAM and an initial 40 GiB ext4 SSD allocation.
Measure overlap before reducing that estimate. Reuse an existing spare
ARM64 host if available. A temporary paid runner needs separate approval.

The local AMD64 runtime fixture using the patched Nginx base and existing
frontend bundles passed the 50 MiB checks on a Docker-managed ext4 volume.
The real estimate, retained request and capacity rejection took 2.471,
26.448 and 10.644 seconds respectively. The API and proxy cgroups peaked at
about 373 MiB and 61 MiB. On the initial WSL bind, the request committed and
the gateway returned a non-JSON response. The direct volume run completed
both responses and verified exact bytes and atomic queue state with the
existing limits. A full local frontend rebuild hit its command deadline
during the Node build. Treat the runtime checks and the hosted ARM64 build
as distinct evidence.

### Manual workflow, preflight separation and artifact identity

Preflight and candidate qualification are separated so the runner survey can be
introduced into `main` without merging unqualified application or Dockerfile
changes:

1. **Stage 1 — Preflight-only integration into `main` (separate approval required):**
   Introduce only the standalone [ARM64 preflight workflow](../.github/workflows/arm64-preflight.yml)
   and [preflight survey script](../tools/qualification/preflight-arm64.sh) (plus
   any approved status/documentation pointer). Keep the proposed Nginx 1.30.8
   update in `frontend/Dockerfile` and the candidate workflow outside `main`
   during Stage 1. Because `arm64-preflight.yml` contains no candidate or scan
   jobs and uploads no artifacts, enabling preflight cannot trigger candidate
   execution.
2. **Stage 2 — Candidate qualification integration (separate approval after preflight review):**
   Only after the Stage 1 ARM64 preflight evidence confirms sufficient storage,
   tooling and isolation support, review and integrate the Nginx 1.30.8 update,
   the [qualification workflow](../.github/workflows/qualification.yml) and the
   remaining `tools/qualification/` scripts, then authorize dispatch separately.

The standalone [preflight script](../tools/qualification/preflight-arm64.sh)
checks native ARM64 host and Docker daemon architectures, Docker client/server
API versions, Buildx availability, `docker image save/load --platform` CLI
flags, required commands, non-interactive `sudo`, host cgroup v2 `memory.peak`
availability and physical storage pools (`SOURCE`, `TARGET`, `FSTYPE` and
available bytes for Docker root, `RUNNER_TEMP`, `/tmp` and `GITHUB_WORKSPACE`,
deduplicated by block device so shared pools are counted once). Capabilities
that require an image or container (server-side `--platform` execution,
container `/sys/fs/cgroup/memory.peak`, SQLite contention) are reported
explicitly as `UNVERIFIED`. The isolated bridge gateway check
(`gateway_mode_ipv4=isolated`) creates and immediately removes one uniquely
named disposable Docker network under an `EXIT`/`INT`/`TERM` cleanup trap and
logs that temporary mutation explicitly (`--no-probes` skips it and reports
`UNVERIFIED`).

The full [qualification workflow](../.github/workflows/qualification.yml)
uses `workflow_dispatch` on `main` with read-only contents permissions.
It has no pull-request trigger, persistent checkout credential, production
endpoint or deploy stage. Its `runner` job runs `preflight-arm64.sh`. Candidate
mode (`inputs.scope == 'candidate'`) creates one run-owned `docker-container`
Buildx builder, sequentially builds frontend, backend and worker (pinning
floating `python:3.13-slim` and `node:24-alpine` tags in temporary copies
outside the build context), verifies each loaded image ID against BuildKit
metadata, removes only that dedicated builder and its cache volume to reclaim
BuildKit cache without global Docker pruning, and preserves the three final
candidate images across every test and Syft scan. It re-verifies tag-to-ID
bindings around the Nginx abuse and commercial checks, records
`backend.orcaslicer.json`, `frontend.packages.txt` and service-labelled
`max-stl.memory.txt`, runs persistent SQLite and workspace-recovery tests, and
bounds every phase inside the 90-minute job budget (78 minutes of internal
timeouts plus 12 minutes reserved for checkout, manifest, teardown and upload).
Syft runs with explicit `TMPDIR` inside the run-owned scratch workspace and
checks `max(2 GiB, 2 × image_size + 512 MiB)` free before scanning each image.
Containers use `--network none` or a disposable internal bridge without a
gateway or published ports. Prices, geometry and durable records are synthetic.
Normal CI, local Compose and `publish.yml` still use the floating
`python:3.13-slim` and `node:24-alpine` tags in the repository Dockerfiles;
qualification-only `sed` pinning does not make normal builds reproducible or
replace private retention of the exact tested images.

The separate `scan` job explicitly requires
`github.ref == 'refs/heads/main' && inputs.scope == 'candidate'` and
`needs: candidate`. It downloads only the same attempt's checksummed evidence,
verifies every expected file and `SHA256SUMS` entry, checks image IDs,
architecture and `GITHUB_SHA`, and runs Grype with an owned `TMPDIR`, 8 GiB
initial check and 31 minutes of internal timeouts inside the 45-minute job
budget (14 minutes reserved). To avoid automatically publishing detailed
vulnerability findings on the public repository, the public `scan` job uploads
only `database.json`, an aggregate `summary.json` (counts by severity/fix state,
commit/image metadata and explicit inventory limitations) and `SHA256SUMS`.
Detailed per-package `*.findings.json` files are discarded on the public runner
and are written only when an operator explicitly passes
`--write-detailed-findings <private_dir>` in an approved private environment.
Coordinate full NPM HTTPS, high-cost timeout and concurrent cleanup/worker
cases, detailed vulnerability triage, license review and matching
Odoo/SQLite/filestore recovery on a dedicated host or in an approved isolated
environment with private access to the exact images.
Run the relevant checks on the final retained image set. Reuse the
architecture-independent AMD64 evidence for procedure design and comparison.
The existing publication workflow builds frontend and backend images for
GHCR in its own run. Those builds have their own artifact identities and
leave out the delivery worker. Keep that workflow outside qualification.

The hosted job uploads SPDX and selected identity and scan fields for
seven days. Binaries expire with the ephemeral VM. A later build using
the same Git revision or Docker base digests can resolve different PyPI
or APT inputs. Record the actual installed package inputs and preserve the
tested output. Once approved, retain the exact images from a full
qualification in a restricted operator store. Use `docker image save`
by verified ID and architecture, one archive at a time, and record its
SHA-256, byte length, local image ID, platform manifest and config digest
where available, source commit, base digests, build metadata, SPDX,
advisory dispositions, notices and corresponding source. A signed
manifest or independently verified checksum list binds the archives to
that review. Restore once into a disposable engine and verify the loaded
IDs before release approval.

For an approved retention operation on the dedicated host, use one
manifest-approved image ID and archive name at a time:

```bash
set -o pipefail
test "$(docker image inspect -f '{{.Os}}/{{.Architecture}}' "$image_id")" = linux/arm64
docker image save --platform linux/arm64 "$image_id" | gzip -1 > "$archive"
sha256sum "$archive"
```

Attach the checksum to the signed or independently verified image record.
In the authorized import rehearsal, check the hash before invoking
`docker image load --platform linux/arm64 --input "$archive"`. Inspect the
loaded identity and architecture before assigning the private Compose tag.
Check the Docker API support for the platform options during preflight.

Users with repository read access can download workflow artifacts. Public
repo retention can be configured up to 90 days. GitHub documents artifact
storage allowances by plan, and the upload action limits artifacts per
job. Check the actual account limits and reported sizes. Treat upload as
distribution even with a short expiry. Candidate archives, caches used as
binary handoff, GHCR uploads and transfers to another party require
separate authorization and completed notices and corresponding-source
review. An approved restricted repository or controlled private artifact
store could enable a future exact binary handoff. The current workflow
uses the public repository for inventories and review data only.
[Downloading artifacts](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts) ·
[Artifact retention settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository) ·
[Upload action limits](https://github.com/actions/upload-artifact)

### Off-host acceptance and execution approval

| Evidence class | Existing evidence | MM-011G.2C and remaining acceptance |
| --- | --- | --- |
| Native architecture and ordinary slicing | Passed in CI | Confirm ARM64 host, daemon, base and candidate images. Run real slicing and focused checks on the retained candidate. |
| Filesystem and resource limits | Passed on AMD64 ext4. ARM64 shared-host build stopped. | Check runner filesystem and free space, persistent locking, leases, capacity rejection and 50 MiB retention. Repeat measured high-cost slicing, concurrent capture, cleanup and native delivery on the exact retained set. |
| HTTPS trust and login | Passed on the synthetic AMD64 chain | Check the candidate inner proxy, then qualify the exact proposed NPM build with test TLS, both admin route families, canonical forwarding, exact Origin and CSRF, secure cookies, rate limits and no bypass. |
| Recovery and receipts | Passed with synthetic AMD64 services | Rehearse on retained ARM64 images with synthetic checkpoint, SQLite, PostgreSQL and filestore, old application and worker, original destination binding and receipt lookup without replay. |
| Exact binaries, security and licenses | Partial inventories and targeted matches | Retain and verify final archives. Resolve materially exposed findings and review the native libraries, build inputs, notices and corresponding-source availability. |
| Actual production acceptance | Existing private rollout healthy at inventory time | Separate approval and measured import, disk and runtime checks, HTTPS, production pricing and profile parity, receipt and held-event preservation, and rollback criteria. |

Approval is required before integrating Stage 1 (`arm64-preflight.yml` and
`preflight-arm64.sh`) into `main` and dispatching the ARM64 preflight survey.
Stage 2 (integrating `frontend/Dockerfile`, `qualification.yml` and candidate
scripts) and dispatching `candidate` require separate approval after reviewing
the preflight results, including acceptance of synthetic builds, tests, database
download and 7-day public retention of SPDX inventories and aggregate scan
summaries (without detailed vulnerability findings). Keep the existing CI and
publication workflows intact. Binary retention channel, detailed private
vulnerability triage, any paid infrastructure, NPM maintenance and production
operations require their own decisions.

### Bounded production transfer and import

After separate authorization, stage and verify one checksummed compressed
archive at a time in private storage. Recheck the archive bytes, registry or
config identity and the ARM64 platform against the approved manifest. Budget
the old and new Docker layers, compressed archive, decompression or daemon
temporary storage, active databases, journal growth and recovery copies.
Measure the actual backing pool and rehearse the import with the expected
Docker engine and filesystem before agreeing a window.

Use an authenticated, rate-bounded transfer and separate transfer from
import. Import serially without concurrent builds, scans, large backups or
application replacement. Apply the approved I/O, memory, disk and
service-health limits from the restricted operator record.
Client-side rate controls alone leave Docker daemon writes unconstrained.
Prove that the chosen procedure stops further work safely on pressure and
wait for daemon I/O to settle after any interrupted import. Keep existing
services running and hold the cutover if an import cannot be safely
contained. Verify every loaded image and render the approved production
Compose configuration with the local tags and `pull_policy: never`. Keep
the current images and verified recovery copy throughout the approved
maintenance and acceptance checks.

## Dependency and license decisions

A read-only refresh of `npm audit --json` against the approved frontend
lockfile returned **13 package findings** (9 moderate, 3 high, 1 critical).
`npm audit --omit=dev --json` retained the `cross-spawn` entry. That entry is
present in npm's production dependency graph but its advisories concern the
Windows toolchain. The final Linux frontend image runs Nginx with only built
static assets from the Node stage. The audit output classifies npm dependency
paths, so assess the contents and execution paths of each exact artifact before
assigning deployment exposure.

| Priority and exposure | Required disposition |
| --- | --- |
| `cross-spawn` (critical npm entry) | Prioritize a narrow lockfile update to `7.1.1` or a later compatible 7.x to cover all three reported ranges. Check both npm dependency graphs and affected build/toolchain paths. [Advisory through 7.1.0](https://github.com/advisories/GHSA-w3gc-668g-rf8f) |
| `vite` (high) | Development server and tooling. Review a compatible patched version covering all reported ranges, starting at `8.3.3` in that branch. Keep Vite off production ingress and retest the static build and local development separately. [Vite advisory](https://github.com/advisories/GHSA-9jrq-w75r-8gcw) |
| `source-map-js` and `zod` (high) | PostCSS build tooling and the React Hooks lint dependency respectively. Review narrow resolutions starting at `1.2.2` and `4.6.6`. Verify the dependency paths and retest build and lint as applicable. [PostCSS dependency advisory](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) · [Lint dependency advisory](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) |
| `minimatch` and dependent lint packages (moderate) | Review compatible lint-chain versions that support a patched `minimatch` (the reported ranges end before `11.0.8`). Assess compatibility across parent package ranges before any update. [Minimatch advisory](https://github.com/advisories/GHSA-c859-jr93-m5j4) |

Before the private rollout, review the exact candidate images' architecture
SBOMs and runtime findings against the planned network and threat model.
Include shipped browser code, Nginx and OS packages, the backend Python and
native packages, the worker base, the extracted OrcaSlicer runtime and the
actual NPM/proxy components protecting administration. CI SBOMs support that
review. They do not establish the absence of known vulnerabilities. Treat
unresolved materially exposed high/critical findings and unverified protected
runtime or trust components as private deployment blockers. The currently
identified npm build and lint findings can be tracked separately for private
Linux operation once their scope is verified on the exact build and runtime.
Do not treat developer, build or Windows toolchains as covered by the Linux
runtime conclusion. Resolve or explicitly disposition applicable findings ahead
of public distribution through a focused dependency review. Use native CI
and repeat targeted audits against the resulting lockfiles and image digests.
No package upgrades are part of this plan.

### Native artifact evidence available before a dedicated run

The ARM64 CI frontend inventory records Nginx `1.28.3-r1` on Alpine 3.23.
Alpine lists `CVE-2026-42533` as fixed in `1.28.3-r6` and
`CVE-2026-118899` as fixed in `1.28.3-r8`. Prioritize the regex-map
finding because the frontend ships and proposes regex maps. The TLS
request-body finding primarily requires disposition at the outer edge,
which terminates HTTPS. Review a narrowly scoped patched frontend base
before approving an artifact; repeat native proxy tests against that exact
image. The image serves the static browser application, with the Node
build stage outside the final filesystem. The ARM64 CI API inventory covers
Debian, Python and identified browser dependencies bundled inside OrcaSlicer.
The native worker's inventory remains open. Produce deployment SBOMs from
the exact exported images, including the frontend's bundled application
dependencies and any native files with incomplete scanner metadata.
[Alpine 3.23 security database](https://secdb.alpinelinux.org/v3.23/main.json)

A targeted version comparison checked the 20 PyPI packages in the ARM64
backend CI inventory against 64 published advisory ranges in the Anchore
database built on 2026-12-05 at 06:20 UTC. The checked ranges returned zero
matches. Grype 0.122.1's local database import was interrupted before
validation completed. The targeted result covers the identified Python
packages and their published version ranges. Full OS, Python, bundled
browser code, native library and runtime scans on the deployable artifacts
remain required.

The official ARM64 OrcaSlicer 2.4.2 AppImage was verified against the
repository and upstream SHA-256 and inspected offline. Its extracted native
runtime contains Expat, liblzma, libmspack and zlib. The launcher prepends
the bundled library directory and the ARM64 executable links to all four.
Expat identifies itself as `2.6.1` and liblzma as `5.4.5`. Verify
vendor backports and XML reachability for the bundled Expat, including
`CVE-2026-93990`. Review the packaged zlib against its native advisories
and confirm the source and patch level of libmspack. The quotation CLI
processes STL inputs. Confirm which functions it calls before assigning
exposure to findings in other parsers or desktop functions.
[Upstream ARM64 release asset](https://github.com/OrcaSlicer/OrcaSlicer/releases/expanded_assets/v2.4.2) ·
[Expat upstream changelog](https://github.com/libexpat/libexpat/blob/master/expat/Changes) ·
[zlib security fixes](https://www.zlib.net/zlib.html)

Keep the deployed proxy versions and exact artifact evidence in the
restricted operator record. Check the reviewed candidate's exact images
and packaged backports against the relevant public advisories. Review TLS,
request rewriting and certificate management before rollout and require
independent patch evidence for the TLS and management paths.
[Nginx advisories](https://nginx.org/en/security_advisories.html) ·
[OpenResty 1.29.2.x backports](https://openresty.org/en/changelog-1029002.html) ·
[OpenResty 1.31.9.x backports](https://openresty.org/en/changelog-1031009.html) ·
[NPM certificate-management advisory](https://github.com/advisories/GHSA-4pgp-q8h4-9wxm) ·
[Upstream fix comparison](https://github.com/NginxProxyManager/nginx-proxy-manager/compare/a5db5ed...v2.15.1)

### MM-011G.2C security decisions

Following private Grype `0.122.1` (DB `v6.1.10`) triage of run `47926410294`,
all three repository Dockerfiles pin their verified multi-architecture base
index digests directly in Git so normal CI, local builds, publication and
qualification stay consistent:

- **Frontend:** `node:24-alpine@sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54`
  (build stage, forwarding `VITE_SOURCE_REVISION`) and
  `nginx:1.30.8-alpine-slim@sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900`
  (runtime stage, 21 APKs instead of 71, removing unused `nginx-module-xslt`,
  `libxml2`, `libxslt`, `njs`, `acme`, `geoip`, `image-filter` and `curl` while
  keeping `/docker-entrypoint.d/*` and all required core modules), plus a
  targeted `apk upgrade --no-cache` for `zlib` (`1.4-r0`), `libssl3` /
  `libcrypto3` (`3.5.10-r0`) and `busybox` / `busybox-binsh` / `ssl_client`
  (`1.37.0-r32`) verified in Alpine 3.24 `APKINDEX` for both `aarch64` and
  `x86_64` while keeping `nginx 1.30.8-r1` intact.
- **Backend and worker:** `python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`
  with a targeted Debian `trixie-security` OpenSSL upgrade (`libssl3t64`,
  `openssl`, `openssl-provider-legacy` to `3.5.10-1~deb13u1`, verified for both
  `arm64` and `amd64`).
- **OrcaSlicer 2.4.2 embedded native libraries (`/opt/orca/lib/orca-runtime/`):**
  `libexpat.so.1.9.1` (Expat `2.6.1`), `liblzma.so.5.4.5` (XZ `5.4.5`),
  `libmspack.so.0.1.0` (`libmspack 0.11`, LGPL-2.1) and `libz.so.1.3` (`zlib 1.3`)
  originate from the upstream Ubuntu 24.04 AppImage build. Exact Canonical USN
  backport levels inside the stripped `.so` files cannot be confirmed from
  filenames alone and single-trace observation cannot prove universal
  non-reachability. Exposure to untrusted STL uploads is bounded because
  `/estimate` validates size, facets and finite geometry and re-exports a clean
  binary STL before invoking OrcaSlicer CLI under a 60-second process-group
  deadline, single-slot admission, non-root `10001:10001`, memory/PID limits
  and no external egress (with legacy `/slice` disabled in production). The
  embedded libraries are not modified; risk acceptance for private MVP launch
  remains subject to maintainer sign-off and upstream OrcaSlicer tracking.
- **Requalification boundary:** Runtime remediation is not considered verified
  until the updated Dockerfiles are rebuilt, functionally tested and rescanned
  natively on ARM64; rebuilding from the same commit does not guarantee
  identical image digests.
[Official image definition](https://github.com/docker-library/official-images/blob/master/library/nginx) ·
[Alpine 3.24 security database](https://secdb.alpinelinux.org/v3.24/main.json) ·
[NGINX advisories](https://nginx.org/en/security_advisories.html) ·
[OpenSSL 3.5 release notes](https://openssl-library.org/news/openssl-3.5-notes/)

Separate NPM maintenance is required before approving the new ingress.
NPM `2.17.1` is a migration test target. Its release tag contains upstream
fix `a5db5ed` for `CVE-2026-40519`; the verified ARM64 image config
declares `OPENRESTY_VERSION=1.31.8.1`. Require packaged evidence of the
OpenResty 1.31.9.1 HTTP/TLS fixes or equivalent downstream patches,
including `CVE-2026-118899`, before selecting the production image.
Review the later early-data issue against the packaged backports and
effective TLS settings. Qualify an upstream NPM release supplying this
patch coverage or a separately reviewed compatible rebuild. Keep
management and certificate-management access restricted throughout.
For the maintenance rehearsal, verify consistent backups of the NPM
database, certificate/key files and configuration, and preserve the
old immutable image. Verify restoration on a clone with synthetic
configuration and certificates. Check migration, certificate renewal
provider compatibility, access policies, both administration route
families, necessary ordinary proxy routes, HTTPS and rollback. Qualify
unrelated proxy hosts' continuity before requesting that maintenance.
[NPM 2.17.1 release](https://github.com/NginxProxyManager/nginx-proxy-manager/releases/tag/v2.17.1) ·
[ARM64 release tag fix ancestry](https://github.com/NginxProxyManager/nginx-proxy-manager/compare/a5db5ed...v2.17.1) ·
[OpenResty 1.31.9.1 changes](https://openresty.org/en/changelog-1031009.html)

| Surface | Evidence and narrow disposition |
| --- | --- |
| API OS and Python | The last native CI inventory identifies Debian Trixie, FastAPI 0.141.1, Starlette 1.10.0, Uvicorn 0.54.0 and WebKitGTK/JavaScriptCore `2.54.3-1~deb13u1`. Debian security lists that WebKitGTK version for Trixie. Recheck the final installed versions against Debian and PyPI advisories. Prior Python range comparisons do not cover the OS or ELF payload. Prioritize Python parsers, TLS and image/geometry code reachable from requests. WebKitGTK remains linked by OrcaSlicer and requires a separate CLI reachability and patch check. |
| Delivery worker | Reuse its first-party runtime and Python standard library. The worker Dockerfile installs no application wheels. Scan the native base and bundled runtime, prioritizing outbound TLS, XML-RPC/XML parsing and private SQLite. Avoid transferring any worker credentials. |
| Frontend build and browser | Review the lockfile separately for shipped browser libraries and Node-only build/lint tooling. The older findings for Vite, `cross-spawn` and lint tooling have distinct exposure from the static Nginx container. Correlate browser packages and notices with the exact bundles. |
| OrcaSlicer | The exact AppImage hash and extracted library identities are available. Correlate Expat, liblzma, libmspack and zlib fingerprints to their patch provenance, call paths and license terms. Keep the 2.4.2 pin pending review. Any newer slicer requires pricing, profile and output regressions. |
| Proxy | Compare NPM, its embedded OpenResty build, REST UI and Certbot/plugin dependencies with the actual listener and management exposure. Package inventory and source lineage provide inputs to a decision; qualify the effective runtime and backports before rollout. |

[Debian WebKitGTK tracking](https://security-tracker.debian.org/tracker/source-package/webkit2gtk) ·
[PyPI advisories](https://github.com/advisories?query=ecosystem%3Apip) ·
[OrcaSlicer release assets](https://github.com/OrcaSlicer/OrcaSlicer/releases/expanded_assets/v2.4.2)

### License disposition

The repository is AGPL-3.0. The backend builds from the upstream OrcaSlicer
2.4.2 AppImages and includes the upstream license and source reference.
Confirm exact binary and source correspondence for both architectures,
including required build/install materials. Verify provenance and terms for
adapted OrcaSlicer presets, as well as notices and applicable source obligations
for bundled JS, fonts and other assets, extracted native dependencies, base
OS images and Python dependencies. For the private rollout, verify applicable
corresponding-source access for users interacting with the covered program
over the network and document the notices and source available for the exact
artifact. Review conveyance obligations before transferring an archive to
another party or service provider. Public redistribution separately requires
verifying the corresponding-source mechanism, build/install materials, nested
third-party notices and terms for all images, plus owner approval. The included
project and slicer licenses and upstream release references are available.
Exact-image completeness remains a release gate.
The upstream licenses for Expat, zlib, libmspack and the XZ release
are starting points. Identify the exact imported variants and notices.
For libmspack, review the LGPL library and corresponding source and
verify that the linked library can be replaced under the applicable
license. Preserve the browser bundle dependency notices and any
asset attribution. For the AGPL-covered program, review source access
for remote users and separate conveyance obligations for binary handoff.
[Project license](../LICENSE) · [Third-party notices](../THIRD_PARTY_NOTICES.md) ·
[OrcaSlicer release and source](../third_party/orcaslicer/SOURCE.md) ·
[Expat license](https://github.com/libexpat/libexpat/blob/master/expat/COPYING) ·
[zlib license](https://www.zlib.net/zlib_license.html) ·
[libmspack library license](https://github.com/kyz/libmspack/blob/master/libmspack/COPYING.LIB) ·
[XZ source releases](https://tukaani.org/xz/old.html)

## Separate Odoo API key rotation

The production CRM worker key was rotated on 2026-12-05 through separately
approved maintenance. The replacement kept the previous key's RPC-only scope
and 14-day lifetime. The exact expiry and next renewal date belong in the
restricted operational record. The original key was revoked after the
existing receipt and worker health checks passed. Quote and Odoo services
stayed running. [Operational status](PROJECT_STATUS.md#operational-maintenance--odoo-worker-api-key-rotation)

For each rotation, preserve the dedicated Portal identity, installation,
company and sales team, private HTTPS RPC gateway and worker-only secret
mount. The worker's destination fingerprint is derived from the origin,
database and installation reference. Keep those values, the previous key's
scope and the frozen queue and email bindings.

1. With specific authorization, arrange an overlapping time-limited replacement
   for the same integration identity using the existing private Odoo procedure.
   Record a receipt reference and redacted worker/queue baseline. Leave the old
   key valid for the approved handover period if possible.
2. Quiesce delivery and account for in-flight leases. Keep the previous
   credential briefly in a protected rollback location outside backup scope.
   Transfer the replacement through the private worker-only channel and replace
   the owner-only file atomically. Verify the mounted inode after resuming the
   same worker, because a bind mount can retain the previous file.
3. Use a controlled process with delivery scheduling disabled to verify TLS and
   the existing scoped read-only receipt lookup with the replacement. Compare
   receipt and installation evidence with the baseline. Use no test requests
   that create CRM records or email events.
4. Resume the previously approved private CRM scope only after the receipt
   check succeeds. Keep email held. Confirm worker health and queue continuity,
   then revoke only the previous key through the approved Odoo procedure.
   Verify the remaining key metadata and remove the temporary protected copy.
   On validation failure before revocation, keep delivery paused and restore
   the still-valid previous key. If the previous key is unavailable and the
   replacement cannot be validated, hold the queue and obtain new authorization
   without changing bindings.
   [Scoped identity and RPC](ODOO_INTEGRATION.md) ·
   [Worker configuration](COMMERCIAL_DELIVERY.md)

## Staged rollout and decisions

### Proposed quotation ingress changes

Qualify this configuration in an isolated copy of the exact NPM runtime.
Keep the current private access policy for the whole quotation origin,
including `/admin`, `/api/admin` and their descendants. Apply changes only
to the quotation virtual host. Preserve authenticated HTTP-to-HTTPS handling,
the existing TLS policy and unrelated NPM hosts. Use the actual TCP peer
as the client identity when NPM is the direct TLS listener.

At the quotation TLS virtual host, replace the forwarding directives in the
normal application location and the explicit `^/api/admin/login/?$` location.
The quotation locations must use this policy in place of NPM's stock
`proxy.conf` forwarding directives. Verify the effective configuration with
`nginx -T` in the isolated lab. Preserve the private access list in both
locations. Clear edge-only Basic credentials after the access decision.
This private pilot keeps commercial endpoints disabled. Any future route
requiring application bearer authorization needs its own ingress review.

```nginx
proxy_set_header Host $host;
proxy_set_header Authorization "";
proxy_set_header X-Real-IP $realip_remote_addr;
proxy_set_header X-Forwarded-For $realip_remote_addr;
proxy_set_header X-Forwarded-Proto https;
proxy_set_header X-Forwarded-Scheme "";
proxy_set_header Forwarded "";
```

Set `client_max_body_size 51m` for the quotation virtual host and
`client_max_body_size 2k` for login with or without a trailing slash. Keep
request buffering and the approved 30-second request-body inactivity limit.
Keep the inner quotation request and connection limits, including for the
explicit login location. The application enforces its separate persisted
login rate and concurrent verification limits. Verify the behavior for
requests with and without a declared body length.

At the inner Nginx HTTP scope, classify the immediate peer and the effective
scheme. Replace the illustrative address with the verified NPM address on
the quotation network. Use that same address in the exact-IP real-IP trust
file. Add the equivalent exact entry when an approved IPv6 peer is used.

```nginx
geo $realip_remote_addr $quote_edge_peer {
    default 0;
    192.0.2.10/32 1;
}
map "$quote_edge_peer:$http_x_forwarded_proto" $quote_effective_scheme {
    default $scheme;
    "1:https" https;
}
map "$quote_edge_peer:$uri" $quote_admin_peer_denied {
    default 0;
    ~^0:/(?:api/)?admin(?:/|$) 1;
}
```

Use the return-only guard `if ($quote_admin_peer_denied) { return 403; }`
at the inner server scope. Keep `real_ip_recursive off`, the canonical
`X-Real-IP` source and existing ambiguous-address rejection. In both API
locations send `X-Real-IP` and `X-Forwarded-For` from `$remote_addr`,
`X-Forwarded-Proto` from `$quote_effective_scheme`, and clear `Forwarded`
and `X-Forwarded-Scheme`. Configure `FORWARDED_ALLOW_IPS` in the API to the
verified exact inner frontend peer on the backend network. Keep the frontend
and API off published host ports. Restrict NPM management access separately
and verify that clients cannot reach quotation services around the edge.
Treat the whole proxy path as a readiness gate until the installed build
and effective vhost have passed isolated HTTPS and rate-limit tests.

### MM-011G.3 proposal for approval after qualification

1. Record the approved frontend, API and worker IDs, archive hashes, source
   and base digests in the restricted maintenance record. These IDs are
   pending native qualification. Retain the compatible current images,
   effective pricing and profile inputs, and the previous vhost configuration.
2. Before agreeing a window, qualify the proposal using dedicated ARM64
   storage. Measure the 2 CPU / 4 GiB API, 0.5 CPU / 256 MiB frontend and
   0.5 CPU / 192 MiB worker envelope, including the 512 MiB API scratch and
   16 MiB worker scratch mounts. Confirm the existing 60-second slicer
   deadline, measured journal and buffer peaks, disk reserves and the
   approved retention and payload budgets. Keep all limits provisional
   until the measurements and headroom are reviewed.
3. Keep the stores and their working files on persistent local storage.
   Share only the commercial store between the API and worker, align
   effective page, payload and retention settings, and preserve the
   worker-only credential mount and private RPC destination. Provision
   separate owner-only administration and managed configuration stores.
   Protect any existing separately approved analytics store.
4. Close quote ingress, pause worker delivery, drain active jobs and stop
   API writers. Record leases and receipt baselines. Make and verify a
   coordinated recovery point for the SQLite stores and matching Odoo
   PostgreSQL database and filestore. Preserve the original live state and
   retain later writes for reconciliation if rollback is required.
5. With ingress closed, stage the reviewed vhost policy and load the
   verified images without rebuilding. Bootstrap configuration from the
   approved effective JSON and initialize the immutable library from exact
   profile bytes. Verify options and price parity. Provision the private
   administrator interactively or verify the existing store. Revoke
   restored sessions before serving administration.
6. Start the API, verify health and options, then start the matching
   frontend and validate HTTPS, the private route families, administrator
   sessions and a representative quote. Verify both portals and unrelated
   services. Compare CRM and email receipts, Message-IDs, stored bodies,
   original bindings and held events before resuming the existing private
   CRM scope and reopening private ingress. Keep public forms, email,
   analytics, attribution and marketing disabled.
7. Roll back or hold on an invalid checkpoint, resource or lock pressure,
   price/profile mismatch, insecure proxy/session behavior, unhealthy
   services, changed receipts or unexplained leases. Use the approved
   previous frontend/API/worker with the rehearsed legacy JSON inputs
   and compatible commercial schema. Reconcile uncertain deliveries by
   lookup before resuming. Protect any post-checkpoint records and avoid
   replay. Require approval before restoring any production data.

| Stage | Approval and service order |
| --- | --- |
| Inventory | MM-011G.2A verified the previously approved deployment and recorded discrepancies and qualifications still required. Keep detailed evidence in the operator record. |
| Candidate qualification | Approve the exact artifact source and private build or transfer if needed, the private HTTPS chain and the isolated rehearsal. Finish the matrix for writes and recovery in isolation. Record acceptable thresholds and verified rollback targets. Complete the separate licensing and dependency dispositions that apply to the artifacts. |
| Maintenance authorization | Obtain approval for the scope, tested artifacts, proxy and storage changes, operating limits, recovery checkpoints, service interruption and rollback triggers. Agree a window using measured rehearsal times and live headroom. Resolve the key rotation separately when needed for continuity. |
| Quiesce and checkpoint | Close affected quote and admin ingress, pause worker delivery, drain quote jobs and stop API writers and cleanup. Record outstanding RPC states. Keep unrelated services operational under the verified checkpoint method. Create and verify a fresh source and destination checkpoint and preserve prior app artifacts and inputs. |
| Stage storage and ingress | With external ingress closed, provision protected directories and stage the reviewed private proxy policy. Use the approved backend image and runtime user to bootstrap configuration and initialize profiles as required. Provision the fresh administrator interactively and verify scope of an existing store if reusing it. |
| Start application | Start the matching backend with approved switches only after the store checks. Check internal health and options. Replace the frontend and verify anonymous quotation, private HTTPS trust, admin shell and protected routes with agreed bounded checks. Keep measurement, attribution, commerce and mail gates in place. |
| Restore private service | Compare receipt and queue evidence before unpausing eligible delivery. Verify bindings and reconcile unresolved leased work before resuming the previously approved CRM scope. Reopen private ingress and observe resource, health, price/profile and route evidence. Maintain the recovery copies and record actual results. |
| Roll back or hold | Stop or roll back on failed checkpoint verification, missing price/profile parity, failed proxy or cookie checks, inability to keep the surface private, persistent lock or resource problems, version or destination mismatches, unexplained receipt/lease changes or shared-service degradation. If no rehearsed compatible rollback safely preserves later writes or delivery state, hold affected services and reconcile before resuming. |

### Release boundaries and deferred work

Mandatory private rollout gates are a verified private ingress and trusted
HTTPS chain, approved immutable artifacts, dependency and licensing review for
those artifacts, compatible private storage with measured headroom and
contention evidence, a successful recovery rehearsal, exact approved pricing
and profile provenance, preservation of commercial evidence and authorization
for the actual maintenance. Until qualification closes these gates, the
consolidated deployment remains pending.

Keep public forms and manufacturing requests, transactional email, production
measurement, campaign attribution and marketing disabled. Continue only the
previously approved private CRM scope. Retain all original delivery policies
and held history. Pin the verified template version 2 policy fingerprint in
the private worker before any separately approved future email admission. Keep
relay privacy, synchronous SMTP rejection, template rendering, ownership
verification, abuse protection and legitimate-request admission as email
release gates. MM-008B soak and boundary checks, analytics consent and erasure,
MM-012 pricing and VAT, MM-013 commercial pilot and template refinements, and
MM-014 public release approval remain open as applicable. Configuration diff
readability, integration summaries and heartbeat, analytics charts and period
presets, more profiles, per-operator accounts and MFA are separate enhancements.
[Roadmap and release gates](ROADMAP.md) ·
[Email activation gates](TRANSACTIONAL_EMAIL.md#public-release-gates) ·
[Analytics activation gates](COMMERCIAL_ANALYTICS.md#future-integrations-and-release-gates)

### Authorization to begin MM-011G.2B

> I authorize MM-011G.2B to build or use the candidate artifacts and create,
> run and restore a dedicated writable qualification stack outside production
> using synthetic fixtures, private test TLS and strictly isolated delivery.
> The authorization covers the focused load, failure and rollback checks in
> this plan. Keep the environment disconnected from production Odoo and
> external email and delivery services. Production data copies, production
> access or changes, publication, key rotation and MM-011G.3 require separate
> approval.

### Authorization for controlled Odoo API key rotation

> I authorize the separate rotation of the production quote worker's Odoo API
> key for the same dedicated Portal identity and installation. Pause the
> worker, account for its current leases, create and install a time-limited
> replacement through the private worker-only secret channel, and verify
> the existing scoped receipt lookup before resuming the approved CRM scope.
> Keep email disabled and revoke the old key only after verification. Preserve
> the company, sales team, gateway, destination and historical event bindings.
> This approval covers no application deploy or unrelated Odoo change.
