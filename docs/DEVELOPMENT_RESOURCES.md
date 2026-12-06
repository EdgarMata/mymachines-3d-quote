# Development resource governance

Use the [repository working agreement](../AGENTS.md#development-resource-governance)
before builds, load or recovery tests, vulnerability database imports,
large downloads, and image exports or imports. These development controls
preserve the existing application, security and production release gates.

## Preflight and thresholds

1. Establish which host runs the command, Docker daemon and filesystem.
   Record the physical storage backing the source, outputs, scratch, caches,
   daemon and Windows temporary files as applicable. Check available memory,
   CPU, swap and applicable I/O metrics and limits.
2. Estimate peak simultaneous allocation on every backing pool. Include
   the original archive, decompression or extraction, image layers and
   builder cache, multipart spooling, logs, database journals and any
   rollback or recovery copies. Count each shared pool once and allow for
   competing processes. Recheck projected remaining space and block work
   when reliable storage or peak estimates are missing.
3. Use an owned workspace and checkpoints before expensive phases. Monitor
   the workload where contention or additional allocation could breach a
   reserve. Stop safely, preserve the failure evidence, and confirm any
   cleanup and physical space reclaimed with fresh measurements.

On Windows/WSL, compare Windows fixed-volume available bytes with the
physical thresholds below. One decimal GB is one billion bytes. Measure
Linux filesystem capacity independently. A large ext4 `df` value can
represent room for **virtual growth** on a much smaller Windows volume.
Docker Desktop's engine path describes its own VM view. Locate its disk
image using the installed backend and selected disk image location, then
check each separately planned host or guest temporary path. A loop-backed
filesystem can bound space while sharing the same physical disk and I/O.
[Microsoft WSL disk space](https://learn.microsoft.com/en-us/windows/wsl/vhd-size) ·
[Docker Desktop storage settings](https://docs.docker.com/desktop/settings-and-maintenance/settings/)

| Windows system drive, free after planned peak | Work permitted by space policy |
| --- | --- |
| Below 5 GB | Read-only inventory and planning. Block work that increases SSD allocation. |
| 5 GB to below 10 GB | Controlled low-consumption work with a known allowance, such as small source or documentation edits. |
| 10 GB to below 20 GB | Monitored development with a measured or conservative budget. |
| 20 GB or more | Resource-aware development, including a separately budgeted heavy operation if its other checks pass. |

Use an initial configurable 20 GB projected reserve for a distinct bulk
volume. Classify the actual work before declaring its operation class.
Recheck if another project, Docker Desktop, WSL swap or Windows updates
may compete for a pool. Use the applicable job or host reserve on native
Linux. For CI, measure each fresh runner and use job-specific time, storage
and resource limits. For remote work, verify authorization and the intended
host independently. Follow the production-specific preflight and safeguards
when production operations have separately been approved.

### Read-only utility

`scripts/resource_preflight.py` requires only Linux Python and the Python
standard library. It distinguishes WSL, native Linux, CI and a remote
session. WSL uses a bounded Windows PowerShell query for fixed-volume space
and the current distribution's Windows backing. It checks the current
directory, Linux temporary directory and declared paths without creating
them. The system floors can be tightened and the bulk and filesystem
reserves configured. The utility reports storage and observable local
memory and CPU. Verify workload-specific RAM, I/O, filesystem semantics
and external Docker/cache allocations separately.

```sh
python3 -B scripts/resource_preflight.py

# After identifying the required existing directories, provide a conservative peak.
python3 -B scripts/resource_preflight.py --profile native --operation development \
  --peak-gb 2 --filesystem-reserve-gb 1 --path "$QUOTE_NATIVE_SCRATCH"

# Optional WSL example. Use the actual verified backing drive of any external store.
python3 -B scripts/resource_preflight.py --operation low --peak-gb 0.01 \
  --bulk "$QUOTE_BULK_ROOT" --windows-drive "$QUOTE_DOCKER_DRIVE"
```

Keep local paths and settings outside Git. The utility exits nonzero when
a declared path, write budget or checked capacity is unavailable or invalid.
It charges the estimated peak against every reported pool. On native Linux
and CI, identify physical backing separately, including the host filesystem
that holds any loop-device backing file. Set `--filesystem-reserve-gb` to
the applicable host or job reserve. The default of zero checks that the
declared peak fits. Verify shared pools and operation authorization before
execution.

## Storage placement and lifecycle

Keep source, Git and active or recovery-test databases on qualified
Linux filesystems. Keep SQLite journals and PostgreSQL state with their
databases and verify owner, locking, durability and exact filesystem
behaviour. Windows-mounted storage needs a separate compatibility check
for any sensitive workload. Windows ACLs control access on NTFS; Linux
`chmod` alone does not secure that storage.
[WSL file permissions](https://learn.microsoft.com/en-us/windows/wsl/file-permissions)

A configurable bulk root can contain:

| Directory | Suitable contents |
| --- | --- |
| `downloads/` | Checked upstream AppImages and tool tarballs kept as byte streams. Execute or unpack only on a compatible qualified filesystem. |
| `cache/` | Tool-specific data whose placement and ACLs have been verified. Reuse valid contents and keep shared cache ownership intact. |
| `security/` | Checked immutable advisory inputs, SBOMs and reports allowed by the destination ACLs. Use qualified Linux storage for the active Grype SQLite cache and imports. |
| `artifacts/` | Authorized immutable image or release archives with checksum, build identity and retention records. |
| `evidence/` | Reviewed reports and protected evidence. Verify Windows ACL inheritance and approved access, backup and encryption where required. Keep credentials and restricted recovery sets in their approved location. |
| `scratch/` | Owned disposable compatible bulk output. Keep executable trees, active databases and permission- or locking-sensitive tests on qualified Linux storage. |

Set `GRYPE_DB_CACHE_DIR` explicitly for a qualified cache location.
Account for simultaneous database downloads, import staging and existing
copies. Use `GRYPE_DB_AUTO_UPDATE=false` when intentionally scanning
against a previously validated and sufficiently fresh database. Treat
Python, npm and image layer stores as potentially shared. Configure
per-operation paths only after checking tool support, backing and free
space. Use npm's `--cache` or pip's `--cache-dir` to select an approved
per-operation location when supported by the installed version. Keep
`node_modules`, build workspaces and caches containing executable
trees on an appropriate filesystem for the tool and workload. Never
fall back silently to the system drive.
[Grype configuration](https://oss.anchore.com/docs/reference/grype/configuration/) ·
[npm cache setting](https://docs.npmjs.com/cli/v11/using-npm/config#cache) ·
[pip cache guidance](https://pip.pypa.io/en/stable/topics/caching/)

- **Disposable:** generated fixtures, extraction trees with reproducible
  verified inputs, scratch and superseded temporary intermediates. Clean
  only explicitly owned current-task resources after evidence capture.
- **Reusable cache:** valid image layers, immutable downloads and verified
  dependency or advisory caches. Check digest, architecture, tool version,
  integrity and age before reuse.
- **Retained evidence:** reviewed reports, identities, applicable SBOMs,
  verification manifests and recovery or rollback artifacts. Keep restricted
  evidence outside Git and public artifact retention. Hold unknown items
  for review.

## Harness integration and safe cleanup

Place an explicit preflight before resource creation. Reuse `TMPDIR` for
the commercial and Nginx fixtures and the output-directory option for the
load harness. Select a qualified native filesystem for sensitive cases.
The Odoo harness owns its disposable containers/network and bounded
PostgreSQL tmpfs. For local or CI Docker runs, record an exact run ID, host
or Docker context, workspace, container, volume and network names. Check
the available budget before each resource-intensive phase on hosted CI.
Keep existing test and deployment assertions at their current strength.

Use a unique workspace with restrictive access, a small ownership record,
bounded budgets and targeted teardown on normal exit and handled failures.
After a forced interruption, verify the recorded context, resource IDs,
owners, active use and paths before cleanup. Preserve essential logs and
manifests. Reject symlinks and unrecognised ownership. File ages, names or
exit traps alone cannot establish that cleanup is safe. Avoid broad Docker
pruning and age-based recursive deletion.

For **existing artifacts**, request explicit approval with exact paths and
reasons. For a transfer, confirm destination capacity and ACLs, copy while
keeping the source, verify both copies against the appropriate checksum
and manifest, check usability and update references. Obtain approval before
removing the original. For deletion, verify inactivity, absence of an
evidence or recovery dependency, and expected logical space recovery. Stop
if ownership, references or exact destination cannot be verified.

## Windows physical space reclamation

Removing Linux files returns logical filesystem blocks. The physical
Windows VHDX allocation can persist. Measure Linux and Windows before and
after a separately approved operation and report what changed on each layer.
Do not treat WSL move, resize, sparse mode, export or import as equivalents
of compaction.

WSL shutdown and VHDX maintenance require separate operator approval, a
verified recovery plan and capacity for recovery files. Confirm the exact
distribution and backing file, WSL and Windows feature availability, and
the impact on other workloads and Docker Desktop. In the approved window,
quiesce affected workloads, verify a recoverable backup, and check VHDX
detach or read-only requirements before any supported compaction method.
Verify distro startup, file integrity, Docker service continuity and
physical free space afterward. DiskPart compaction applies only to a
supported dynamically expanding VHD that is detached or read-only.
[WSL commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands) ·
[DiskPart compaction](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/compact-vdisk)
