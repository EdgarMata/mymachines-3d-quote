# Administration foundation

MM-011A introduces a shared appearance system and an operator-protected
administration shell. The public quotation flow keeps its existing inputs,
geometry handling, prices and estimate provenance.

## Shared appearance

The quotation page and administration use the existing blue MyMachines palette,
Arial-based type stack and rounded controls. Semantic CSS variables provide
surfaces, text, borders, brand and action colors, focus, state messages, radius,
spacing and shadows. Both areas share one appearance control.

The same-origin `appearance.js` bootstrap applies the theme before paint.
System is the default and follows live browser color scheme changes. Light and
Dark override the system setting. Browser storage contains one preference under
`mymachines-appearance` and synchronizes it across same-origin tabs. If storage is
unavailable, the choice lasts for the current page. Appearance is independent
of sign-in, consent and measurement.

The model, bed and grid use the shared palette. The viewer keeps the same
canvas, camera, selected file and orientation when appearance changes. Local
scene lights give the model consistent illumination in both modes. Model
dimensions and rotation remain independent of appearance.

## Routes and dashboard

The existing single-page frontend fallback supports direct navigation to
`/admin` and its sections. The frontend loads quotation and administration
entry points separately. Both areas use the same origin and the existing
`/api` forwarding convention.

| Route suffix under `/admin` | Section |
| --- | --- |
| Root | Dashboard |
| `/machines` | Machines |
| `/materials` | Materials |
| `/print-profiles` | Print Profiles |
| `/pricing` | Pricing |
| `/integrations` | Integrations |
| `/analytics` | Analytics |
| `/storage` | Storage |
| `/configuration-history` | Configuration History |
| `/security` | Security |

The dashboard reports whether the quotation API responded and the effective
availability of commercial form and measurement previews. Its activity cards
use the protected version 1 analytics report for seven UTC calendar days.
The totals count recorded, opted-in events. Worker health requires separate
operational evidence. See [private reporting](COMMERCIAL_ANALYTICS.md#private-reporting).

## Operator provisioning

Administration defaults to disabled. The backend requires all of the following
before offering sign-in.

- `ADMIN_ENABLED=true`
- `ADMIN_ORIGIN` set to the exact browser origin, without a trailing slash or
  an explicit default port. Production requires HTTPS. Plain HTTP is supported
  for loopback development.
- `ADMIN_STORAGE_DIR` set to an absolute, private location outside the project,
  public roots and commercial/analytics storage. The application OS user must
  own the directory and database.
- A credential provisioned interactively by that same OS user.

For a local Linux preview, set `ADMIN_STORAGE_DIR` in the operator shell, then
run the provisioning command with the backend on the Python path. Supply the
same directory, the actual frontend origin and `ADMIN_ENABLED=true` to the
local backend process.

```sh
PYTHONPATH=backend python -m app.admin_operator provision
PYTHONPATH=backend python -m app.admin_operator revoke-sessions
```

`provision` prompts twice with echo disabled and atomically replaces the
password and revokes existing sessions. Use a unique password with at least 15
characters and at most 256 UTF-8 bytes. The single administrator role is local
to this application. Provisioning and recovery require private access to the
backend runtime. Password verification uses Python/OpenSSL scrypt with a
random 32-byte salt, a work factor of N=2^15, r=8 and p=3, and a
constant-time digest comparison. An active verification uses approximately
32 MiB for scrypt with an OpenSSL memory ceiling of 64 MiB per call.
[OWASP Password Storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#scrypt)

## Sessions and authorization

- FastAPI authorizes protected endpoints against the private session store.
  The SPA shell is public static code. Hidden navigation carries no
  authorization authority.
- Every successful login uses a fresh random 256-bit session token and
  invalidates the previous session presented by the browser. SQLite stores
  only the token digest. Sessions have an absolute eight-hour expiry. The
  store retains at most 16 sessions and removes expired rows on session issue.
- The cookie is HttpOnly and SameSite=Strict. HTTPS uses a Secure host-only
  cookie with the `__Host-` prefix and path `/`. The digest is checked on
  protected requests. The browser keeps the separate CSRF value in memory
  for authenticated mutations. Login verifies the exact configured Origin.
  Protected reads use `require_session`. Authenticated mutations use
  `require_mutation`, which also verifies the Origin and the session-bound
  CSRF header. HTTPS administration checks the scheme reported by ASGI before
  reading credentials or looking up a session.
- Sign-in limits the JSON body to 2 KiB. A transactionally shared limiter
  admits eight credential checks per 60-second window per store. Each API
  process can run at most two verifications at once. The limiter counts across
  clients independently of request IP and forwarding headers. Its single
  record is reused at the start of the next window. A burst can delay an
  operator, so production requires private ingress.
- Admin responses carry `Cache-Control: no-store`. Invalid credentials and
  unavailable storage return generic messages. The application sends passwords
  in the sign-in body and session tokens in cookies. Keep authentication bodies,
  cookie headers and CSRF headers out of ingress, application and diagnostic
  logs.
- Logout invalidates the session in SQLite. The operator CLI can revoke all
  sessions and reject any sign-in verification already in flight. Securely
  restrict local OS access to both provisioning commands.

## Storage and deployment prerequisites

The dedicated schema version 1 database is `admin.sqlite3`. Its main file
has a 256 KiB SQLite page budget. Allow space for SQLite's transaction journal
on the private volume. The database contains the password verifier, session
digests and expiry, and one login-rate row. The backend uses the shared
private SQLite opener with an owner-only directory and owner-only files.
Use local Linux storage with reliable SQLite locking,
with permissions equivalent to directory mode `0700` and file mode `0600`.
The operator can create the final directory. Provisioning requires its parent
to exist. Keep this volume outside the public file tree, application images,
commercial and analytics SQLite stores, and future revision exports.

The existing Nginx fallback serves `/admin` and its nested pages. Requests
under `/api/admin/` use the existing general per-client API rate limit,
global rate limit and connection limits before Nginx removes the `/api`
prefix. The application's 2 KiB login limit applies after proxy buffering.

Before an approved rollout, qualify a private operator ingress for both paths
and apply a small login body limit before buffering. Require canonical HTTPS
and same-origin routing. If TLS terminates upstream, configure the ASGI
server to accept the effective HTTPS scheme only from designated, verified
proxy peers. Those peers must overwrite inbound scheme headers with verified
transport information. Keep direct backend ingress private. The current
Nginx configuration forwards its own listener scheme, so an outer TLS
terminator and an inner HTTP listener require additional approved proxy work
before the administration API can accept requests. Verify that plain HTTP and
untrusted forwarding headers are rejected.

Verify private volume ownership, restart behavior, expiry, logout and
recovery. Protect backups and revoke all sessions from the private terminal
before reopening ingress after a restore. Per-operator accounts and MFA
remain future security work.

## Configuration architecture and remaining stages

The administrative credential database is separate from application
configuration. With management enabled, Machines, Materials and Pricing show
the current active configuration or the shared draft. Create a draft to edit,
then select **Save to draft** on each changed page. **Validate configuration**
checks the entire shared draft. Open **Configuration History** to compare with
the active revision and explicitly activate. History also provides rollback,
import, export and an advanced JSON editor.

With the optional profile library initialized, **Print Profiles** lists
immutable printer, filament and process versions. Preview and install a
supported preset, associate it with the shared draft and run the relevant
controlled test slices before validation. Machine and material editors can
select installed versions. Profile access uses the same protected routes
and private revision lifecycle. See [Print profile management](PRINT_PROFILE_MANAGEMENT.md).

Unsaved edits stay in the current form. Switching records, leaving the page,
signing out or reloading a conflicting draft prompts before discarding them.
After a conflict, keep or note any local edits, reload the shared draft and
reapply the intended changes. The dashboard shows the active revision.
Pricing and technical settings share a coherent revision. See
[Configuration management](CONFIGURATION_MANAGEMENT.md) for private bootstrap,
storage, supported fields, cost indicators and API behavior.

| Stage | Scope |
| --- | --- |
| MM-011B | Immutable configuration revisions and atomic activation |
| MM-011C | Structured Machines, Materials and Pricing editors |
| MM-011D | Immutable print profiles, controlled calibration and exact bundle rollback |
| MM-011E | Read-only integration and delivery status, protected analytics reports and revisioned campaign preferences |
| MM-011F | Storage inventory, retention preferences, effective security and audit |
| MM-011G | Final validation and approved consolidated deployment |

The [project roadmap](ROADMAP.md) retains the commercial, security, privacy and
public launch gates.

## Integrations and Analytics

Integrations shows effective public capabilities and aggregate delivery states
for CRM, customer email and internal email. `GET /api/admin/integrations`
requires a session and returns `Cache-Control: no-store`. Recorded receipts are
delivery evidence as of their timestamps. The HTTP frontend has no worker
heartbeat or credential provisioning record. Installation details, API key,
destination fingerprint and Odoo email policy are owned by the private worker
or Odoo. Live diagnostics use the existing scoped private operator procedure.

Analytics reports and campaign groups use the same aggregate data as the
Dashboard. Select UTC dates and run a report explicitly. Collection status,
missing storage and empty retained intervals are shown separately. Use the
shared draft to save measurement and attribution preferences, limits and a
non-identifying campaign catalogue. Activation records the policy. The approved
deployment must apply it consistently to both processes before it takes effect.
[Commercial analytics](COMMERCIAL_ANALYTICS.md)

## Storage and Security

Storage reports SQLite page budgets and allocated sizes, nested manufacturing
and profile usage, workspace counts and available space by filesystem. The
shared draft holds requested storage settings for an approved coordinated
deployment. Security reports effective backend limits, aggregate session
counts and paginated immutable configuration operations. Recovery and proxy
qualification remain private operator tasks.
[Storage, security and audit administration](STORAGE_AND_SECURITY_ADMINISTRATION.md)
