# My-Instant 3D Quote — repository instructions

## Mission
Build a robust, maintainable, open-source FDM instant quotation service for MyMachines. Prioritize a working, secure MVP over new features. Public documentation, code, comments and commit messages use English; discuss work with the maintainer in European Portuguese. Explain important implementation decisions clearly, as the maintainer is learning programming.

## Working agreement
- Read `README.md` and the relevant files under `docs/` before starting. Inspect the actual repository and Git status; documentation is a snapshot, not a substitute for code.
- Preserve existing user changes. Make small, focused changes, run relevant tests, and report files changed, results and unresolved risks. Update project status when a milestone changes.
- You may edit local files and run local development/test commands within the granted permissions. Ask before committing, pushing, publishing packages, changing remote infrastructure, using SSH, deleting user data, or running destructive commands. Never force-push or expose credentials.
- Keep the public repository free of customer models, credentials, real commercial cost data, private operational details and generated output. Do not read or transmit secrets unnecessarily. Use synthetic test geometry.
- Local development and remote deployment are distinct. Do not mistake a local terminal for a VPS session. Never modify unrelated infrastructure or production services.
- Do not introduce new dependencies or architectural changes without explaining their need. Preserve the AGPL-3.0 license and applicable third-party notices.

## Engineering constraints
- React/TypeScript/Vite/Three.js frontend; FastAPI/Python/Trimesh backend; OrcaSlicer CLI for real FDM slicing; Docker Compose for deployment.
- Preserve native AMD64 and ARM64 builds, pinned OrcaSlicer release/checksums, and CI on both architectures.
- Preserve existing quotation behavior, orientation, machine selection and pricing regressions. Keep internal costs and filesystem details out of public responses. The current public repository uses demonstration pricing, not validated commercial prices.
- Prefer shared validation/service functions over duplicate endpoint logic. Bound uploads, parsing, slicing concurrency, execution time, temporary storage and response data. Treat all uploaded geometry and metadata as untrusted.
- Add regression tests for security and behavior changes. Run the existing test suite before and after changes; use the Docker backend when validating OrcaSlicer integration.
- Do not expose the current internal deployment publicly or execute the image publication workflow until the maintainer approves the relevant security and licensing gates.

## Current focus
See `docs/PROJECT_STATUS.md` and `docs/ROADMAP.md`. The maintainer confirms a successful
private deployment at quote.my-machines.com (frontend `2580ace`, backend `90a55fa`).
The remaining MM-008B soak/boundary qualification is not passed by implication.
MM-010A is approved: direct Odoo integration, SQLite, a future dedicated delivery
worker and small `my_3d_quote` module; n8n is optional. MM-010B.1 is committed as `5ef1a68`. Current MM-010B.2 scope adds optional
local-only lead forms, private transactional manufacturing BLOBs, idempotency and
held delivery events. Keep production actions hard-disabled until real delivery
exists. No actual CRM/email delivery, analytics provider or Settings Panel.
Preserve anonymous estimates and existing security/pricing behavior. MM-011's
protected Settings Panel is mandatory before public launch. Keep private operational
evidence outside Git. No commit, push, publication, deployment, VPS access or Odoo
changes without explicit approval.
