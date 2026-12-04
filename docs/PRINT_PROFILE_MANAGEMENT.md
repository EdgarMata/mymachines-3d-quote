# Managed OrcaSlicer profiles

MM-011D adds a protected profile library to the optional configuration
manager. Profile installation saves an immutable version for later selection.
Activating the shared configuration draft is the step that changes quotation
inputs.

## Supported presets and dependencies

Select the Printers, Filaments or Processes category before choosing one
UTF-8 JSON preset. This supports the full CLI-style single-preset shape used
in the approved repository profiles. The document declares `type`, `name`
and `from`. Choose a safe JSON basename using letters, digits, underscores,
dots or hyphens. The original source is retained byte for byte.

- Printers use a complete single-nozzle FFF preset with `type: machine`,
  `from: User` (or `user`), a 0.4 mm nozzle and the approved inheritance
  name `Prusa MK3S 0.4 nozzle`. It must include its printable polygon,
  height and nozzle. The current policy qualifies that printer family only.
  Its bundled parent and common machine preset are checked against the
  pinned hashes from the OrcaSlicer 2.4.2 release.
- Filaments use standalone `type: filament` and `from: system` presets
  with one material ID, diameter and density, and explicit compatible
  printer names.
- Processes use standalone `type: process` and `from: system` presets
  with a layer height and explicit compatible printer names.

Export defensively from OrcaSlicer and verify the resulting file against
the preview. User-presets containing only differences from a parent,
other ancestry, archives, multi-preset bundles and project files require
a future policy. The approved examples under `profiles/` demonstrate the
accepted shapes. Two legacy samples lacking a complete category and
technical settings are illustrative and are outside this support contract.
The application records the approved upstream resource hashes, engine version
and architecture. It requires the same build and dependencies for a store
restore. [Pinned OrcaSlicer settings definitions](https://github.com/OrcaSlicer/OrcaSlicer/blob/v2.4.2/src/libslic3r/PrintConfig.cpp)
and [CLI source](https://github.com/OrcaSlicer/OrcaSlicer/blob/v2.4.2/src/OrcaSlicer.cpp)
describe the upstream formats.

## Capabilities and validation

The field allowlist in `profile_policy.py` is based on the approved CLI
presets. The parser accepts one flat object of short text fields and flat
text arrays. Unknown settings, duplicate names, invalid Unicode, non-finite
numbers, external paths, variable output paths and unsupported dependencies
are rejected. Printer-host settings may only match the inert values in the
reviewed presets. The policy admits the reviewed printer G-code templates
and bounded simple G/M/T instructions. Host post-processing commands are
outside the supported fields. The application stores no physical printer
connection and keeps generated G-code in the isolated quotation workspace.

The sensitive material cost is substituted into a temporary copy of the
filament before slicing. Profile prices have no authority over the commercial
configuration. Managed slicing passes only the fixed process environment
and private workspace variables to the verified AppImage launcher. The
existing timeout, captured output limits and process-group reaping apply.
A child file limit bounds each managed output file to 64 MiB. Managed
errors and test results omit filesystem locations and raw engine output.

The upload preview verifies structure and metadata. Saving an association
checks the entire catalogue, including printer envelope and nozzle,
material identity, compatible printer declarations and quality layer
height. These checks are independent of successful slicing.

## Operator workflow

1. Open **Print Profiles**, choose a category and select a single JSON file.
2. Select **Preview profile** to see the format and fingerprint checks.
   **Install profile version** records the original bytes and metadata.
3. Create or open the shared draft. Select a version and a configuration
   target, then save the association. Machines and Materials also list
   installed compatible-category versions in their profile controls.
4. A process version can replace the profile of an existing quality or
   create a quality with a stable ID and display label. Use Materials to
   make a new quality available for selected materials. Use the existing
   Machines editor to mark a ready machine as eligible for quotations.
5. Choose an eligible machine, material and quality from the saved draft.
   Run the controlled 12 × 12 × 6 mm calibration box. Only engine
   identity, fingerprints, elapsed print time, filament mass and layer
   count are returned on success. A successful result qualifies only the
   precise source profile combination for this engine and calibration
   fixture. The protection of its workspace is identical to quotations.
6. Run a test for each newly eligible combination. Validation checks the
   stored technical proofs before activation. A combination already eligible
   in an activated schema-1 revision retains its previous status only while
   all three original references and their fingerprints match that revision.
   Migration records this distinction. Entries found only in a saved draft
   and new managed references require calibration. Test evidence does not
   establish physical print quality or production qualification.
7. Validate the shared draft and compare it with the active configuration
   in **Configuration History**. Activate deliberately. A failed
   validation leaves the active configuration intact.

A material or quality continues to have one profile reference across all
eligible printers. Where printers require different presets for the same
material or quality, the current catalogue cannot express that combination.
The validator rejects incompatible assignments.

## Private storage and lifecycle

Profiles live in the existing owner-only `configuration.sqlite3`, separate
from credentials, sessions, customer files and commercial and analytics data.
The database schema is version 2 when managed profiles are initialized. The
configuration document remains version 1 and the commercial database remains
version 3.

A profile identity is its category and original basename. The version ID is
derived from that identity and the SHA-256 of the original bytes. References
have the form `managed-<version>.json`. Same-name imports with different
bytes create distinct immutable versions. Identical bytes share one stored
object even when entered under different names. The library stores display
metadata, upload time, actor, references, retirement state and calibration
evidence. The single administrator role provides operator attribution.
Content and qualification evidence are append-only. Retirement removes the
version from new choices while retaining the original bytes. Versions
referenced by a draft or retained revision cannot be retired. There is no
physical deletion or garbage collection.

The limits are 256 KiB for an individual preset, 2 MiB for a configuration's
combined profile inputs, 256 versions, 24 MiB of unique profile bytes and 512
successful calibration records. The SQLite main file has a 48 MiB page
budget. The existing revision and audit bounds still apply. Allow additional
disk space for the SQLite journal, consistent backups and temporary slicing
workspaces. Capacity failures
roll back writes. The import operation admits up to two concurrent validation
requests. There is one controlled calibration at a time per API process,
at least ten seconds between new runs for a private store, and a shared
processing limit with quotations. A previously recorded result can be read
through the same calibration action. This deployment continues to use one
Uvicorn worker.

## Initialization, activation and recovery

JSON-only installations and managed configuration stores at version 1
remain available with the managed profile switch disabled. For a new store,
run the existing configuration bootstrap first. In an approved maintenance
window, stop managed writes and make a consistent private backup of the
version-1 database and approved profile tree. Use the pinned image and the
same private configuration path, then run:

```sh
python -m app.configuration_operator initialize-profiles
```

The operator command migrates the database atomically and requires the
active files to match their original fingerprints exactly. It retains
available approved historical bytes and reports revisions with unavailable
source bytes. It preserves revision IDs, digests, configuration, drafts,
commercial records and historical estimate snapshots. It does not repair
missing history by substituting updated presets. Start the compatible
backend with both `CONFIGURATION_MANAGEMENT_ENABLED=true` and
`MANAGED_PROFILES_ENABLED=true` after approved initialization. Starting with
an incompatible schema leaves configuration-dependent operations unavailable.
Rollback of the schema itself requires restoring the consistent version-1
backup and the original profile tree.

Each revision's existing profile-hash manifest identifies the exact BLOBs
and immutable version references. An accepted estimate pins revision,
catalogue, prices and profile bytes before processing. Import and activation
cannot affect that in-flight estimate. Source hashes, effective workspace
hashes and engine provenance are recorded in new estimate snapshots.
Historical rollback verifies the exact retained bundle against the pinned
engine and creates a new revision. History flags revisions whose original
bytes are missing. Actual availability and compatibility are checked again
during rollback.

Use a consistent SQLite backup with its originating pinned image and
configuration deployment metadata. Retain the previous legacy profile tree
for recovery. Keep administrator sessions, commercial data and analytics on
their independent recovery procedures. Qualify restore, permissions,
storage headroom, authenticated HTTPS ingress and contention on the real
private volume before production enablement.

## Private export and portability

Export an original profile from its protected version details. The retained
configuration export is still `format_version: 1` with `configuration`
and the SHA-256 manifest `profile_hashes`. A portable set consists of that
configuration JSON plus each exact original JSON file, its category and
original basename as shown in the profile library. Preserve those names
during transfer. Installing those files on a compatible initialized target
reproduces their immutable references. Older basename references also require
the corresponding legacy fingerprint bindings on the target. Where those
bindings are unavailable, associate an installed managed version through the
shared draft and qualify it. This format uses individual files.
The application does not accept or extract archives.

Recheck the transfer with the imported draft and run the required
calibrations on the target architecture. Profile exports contain the
original supplied technical values. The application's commercial prices
remain in configuration exports, which must stay operator-only. Preserve
upstream attribution, license terms
and source provenance before any redistribution. Imported operator presets
do not inherit the application's license automatically.
