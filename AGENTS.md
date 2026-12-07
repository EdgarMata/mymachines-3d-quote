# My-Instant 3D Quote — repository instructions

## Mission
Build a robust, maintainable, open-source FDM instant quotation service for MyMachines. Prioritize a working, secure MVP over new features. Public documentation, code, comments and commit messages use English; discuss work with the maintainer in European Portuguese. Explain important implementation decisions clearly, as the maintainer is learning programming.

## Working agreement
- Read `README.md` and the relevant files under `docs/` before starting. Inspect the actual repository and Git status; documentation is a snapshot, not a substitute for code.
- Preserve existing user changes. Make small, focused changes, run relevant tests, and report files changed, results and unresolved risks. Update project status when a milestone changes.
- You may edit local files and run local development/test commands within the granted permissions. Ask before committing, pushing, publishing packages, changing remote infrastructure, using SSH, deleting user data, or running destructive commands. Never force-push or expose credentials.
- Keep the public repository free of customer models, credentials, real commercial cost data, private operational details and generated output. Do not read or transmit secrets unnecessarily. Use synthetic test geometry.
- Local development and remote deployment are distinct. Do not mistake a local terminal for a VPS session. Never modify unrelated infrastructure or production services.
- Build and qualify deployment artifacts away from production. Use the same immutable artifacts for the approved import and deployment.
- Do not introduce new dependencies or architectural changes without explaining their need. Preserve the AGPL-3.0 license and applicable third-party notices.

## Engineering constraints
- React/TypeScript/Vite/Three.js frontend; FastAPI/Python/Trimesh backend; OrcaSlicer CLI for real FDM slicing; Docker Compose for deployment.
- Preserve native AMD64 and ARM64 builds, pinned OrcaSlicer release/checksums, and CI on both architectures.
- Preserve existing quotation behavior, orientation, machine selection and pricing regressions. Keep internal costs and filesystem details out of public responses. The current public repository uses demonstration pricing, not validated commercial prices.
- Prefer shared validation/service functions over duplicate endpoint logic. Bound uploads, parsing, slicing concurrency, execution time, temporary storage and response data. Treat all uploaded geometry and metadata as untrusted.
- Add regression tests for security and behavior changes. Use impact-based validation during development and establish a targeted baseline when needed to distinguish a regression. Complete all applicable integration and release checks before acceptance. Use the Docker backend when validating OrcaSlicer integration.
- Do not expose the current internal deployment publicly or execute the image publication workflow until the maintainer approves the relevant security and licensing gates.

## Development resource governance

- Before a resource-intensive operation, identify the actual execution
  environment and verify physical host space, free space on affected
  filesystems, available memory and CPU, and relevant I/O headroom. On
  Windows/WSL, measure Windows physical volumes independently of Linux
  filesystem space. Estimate peak overlap of inputs, intermediate files,
  outputs and recovery copies. Apply configured reserves and safety-stop
  thresholds to projected space. Block when the estimate, storage backing
  or necessary evidence is unavailable.
- Keep source and Git metadata on the native Linux filesystem. Prefer
  configured bulk storage for compatible large downloads, archives, caches
  and temporary output. Stop if a required destination is unavailable.
  Keep active databases and permission-, locking- and durability-sensitive
  tests on a qualified Linux filesystem. Preserve existing private storage
  and credential protections. Verify Windows ACLs before considering a
  Windows-mounted path for restricted evidence.
- Classify generated data as disposable, reusable cache or retained
  evidence. Clean current-task disposable data only inside explicitly
  owned workspaces. Reuse valid caches and preserve evidence needed for
  reproducibility, security, qualification, recovery and rollback. Obtain
  explicit approval before deleting or relocating pre-existing artifacts.
- Check identities and freshness before reusing images, layers, caches
  and downloaded dependencies. Avoid unnecessary rebuilds, parallel heavy
  work on constrained hosts and repeated diagnostics without a technical
  reason. Use focused tests during development and finish the applicable
  integration and release validation before acceptance. Preserve all
  application acceptance criteria and security standards.
- Stop safely on a resource breach. Keep useful failure evidence, leave
  active resources, shared caches and rollback material under their
  existing ownership, and verify any claimed physical space recovery.
  For resource-intensive work, report the preflight, measured peaks,
  reuse, generated artifacts, cleanup, retained evidence and remaining
  limits.
  [Development resource guide](docs/DEVELOPMENT_RESOURCES.md)

## Project status and release boundaries
[Project status](docs/PROJECT_STATUS.md) is authoritative for implementation,
validation and deployment evidence. The [roadmap](docs/ROADMAP.md) is authoritative
for milestone order and outstanding gates. Verify both before starting work.

Preserve anonymous estimates and existing security and pricing behavior. Keep
administration and commercial features within their approved activation gates.
Keep private operational evidence outside Git. Obtain explicit approval before
committing, pushing, publishing, deploying, accessing the VPS or changing Odoo.

## Documentation maintenance and milestone completion

- Review [README.md](README.md) at the end of every milestone. Update it when public-facing capabilities, installation, architecture, configuration, defaults, supported platforms or development status change.
- Update `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md` and affected specialized documentation as part of every milestone closure.
- Review `AGENTS.md` whenever the engineering workflow or permanent project constraints change.
- Complete every relevant documentation update before marking the milestone complete.
- Distinguish implemented, locally validated, CI-validated, privately deployed and publicly released functionality.
- Keep public documentation in English. Exclude private production prices, credentials, customer information and sensitive infrastructure details.
- Include documentation changes and validation in the final milestone report. If the README needs no update, explicitly report that it was reviewed and remains accurate.
