#!/usr/bin/env bash
set -euo pipefail

# Offline package vulnerability scanner for retained ARM64 SPDX inventories.
# By default writes only database metadata, aggregate severity summaries (with
# explicit scope limitations) and a SHA256SUMS manifest to the output directory
# so detailed vulnerability findings are never automatically published to a
# public repository. Pass --write-detailed-findings <dir> only in an approved
# private environment.

detailed_dir=""
while [ "$#" -gt 0 ]; do
    case "$1" in
      --write-detailed-findings)
          if [ "$#" -lt 2 ]; then
              printf 'Missing directory argument for --write-detailed-findings.\n' >&2
              exit 2
          fi
          detailed_dir=$2
          shift 2
          ;;
      -h|--help)
          cat <<'USAGE'
Usage: tools/qualification/scan-inventories.sh [--write-detailed-findings <private_dir>]

Verifies checksummed ARM64 SPDX inventories and scans them with one dated Grype
database. Writes database.json, summary.json and SHA256SUMS to
$RUNNER_TEMP/mm011g-scan. Detailed per-package findings are discarded unless
--write-detailed-findings is explicitly supplied for private operator storage.
USAGE
          exit 0
          ;;
      *)
          printf 'Unknown argument: %s\n' "$1" >&2
          exit 2
          ;;
    esac
done

scratch=""
current_phase="initialization"

free_bytes() {
    df -B1 --output=avail "$1" | tail -1 | tr -d '[:space:]'
}

format_gib() {
    awk -v bytes="$1" 'BEGIN { printf "%.2f GiB", bytes / 1073741824 }'
}

report_space() {
    local path src tgt fstype majmin avail
    declare -A seen=()
    printf 'Scanner storage snapshot (unique pools):\n'
    for path in "${RUNNER_TEMP:-}" "/tmp"; do
        if [ -z "$path" ] || [ ! -e "$path" ]; then
            continue
        fi
        majmin=$(findmnt -n -o MAJ:MIN --target "$path" 2>/dev/null || echo "unknown")
        fstype=$(findmnt -n -o FSTYPE --target "$path" 2>/dev/null || echo "unknown")
        if [ -n "${seen[$majmin|$fstype]+x}" ]; then
            continue
        fi
        seen["$majmin|$fstype"]=1
        src=$(findmnt -n -o SOURCE --target "$path" 2>/dev/null || echo "unknown")
        tgt=$(findmnt -n -o TARGET --target "$path" 2>/dev/null || echo "unknown")
        avail=$(free_bytes "$path" 2>/dev/null || echo "0")
        printf '  path=%s DEV=%s SOURCE=%s TARGET=%s FSTYPE=%s AVAIL=%s (%s)\n' \
            "$path" "$majmin" "$src" "$tgt" "$fstype" "$avail" "$(format_gib "$avail")"
    done
}

cleanup() {
    local exit_code=$?
    trap - EXIT INT TERM
    if [ "$exit_code" -ne 0 ]; then
        printf 'SCAN FAILED during phase "%s" (exit code %d).\n' "$current_phase" "$exit_code" >&2
        report_space >&2 || true
    fi
    if [ -n "$scratch" ] && [ -d "$scratch" ]; then
        rm -rf -- "$scratch" >/dev/null 2>&1 || true
    fi
    exit "$exit_code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

require_space() {
    local minimum=$1 label=$2 path avail src tgt fstype
    for path in "$RUNNER_TEMP"; do
        avail=$(free_bytes "$path")
        src=$(findmnt -n -o SOURCE --target "$path")
        tgt=$(findmnt -n -o TARGET --target "$path")
        fstype=$(findmnt -n -o FSTYPE --target "$path")
        if [ "$avail" -lt "$minimum" ]; then
            printf 'Insufficient free space at %s (SOURCE=%s TARGET=%s FSTYPE=%s): required %s bytes (%s), available %s bytes (%s).\n' \
                "$label" "$src" "$tgt" "$fstype" "$minimum" "$(format_gib "$minimum")" "$avail" "$(format_gib "$avail")" >&2
            exit 1
        fi
    done
}

current_phase="architecture-and-inputs"
test "$(uname -m)" = aarch64
test -n "${RUNNER_TEMP:-}"
test -n "${GITHUB_SHA:-}"
inventory="$RUNNER_TEMP/mm011g-evidence"
results="$RUNNER_TEMP/mm011g-scan"
rm -rf -- "$results"
mkdir -m 0700 "$results"

current_phase="verify-inventory-manifest"
expected_files=(
    backend.bases.txt backend.digests.json backend.image.txt backend.orcaslicer.json backend.packages.txt backend.spdx.json
    frontend.bases.txt frontend.digests.json frontend.image.txt frontend.packages.txt frontend.spdx.json
    max-stl.memory.txt
    worker.bases.txt worker.digests.json worker.image.txt worker.packages.txt worker.spdx.json
)
test -f "$inventory/SHA256SUMS"
manifest_count=$(wc -l < "$inventory/SHA256SUMS" | tr -d '[:space:]')
test "$manifest_count" -eq "${#expected_files[@]}"
for expected in "${expected_files[@]}"; do
    test -f "$inventory/$expected"
    grep -Eq "^[0-9a-f]{64}  ${expected//./\\.}$" "$inventory/SHA256SUMS"
done
(cd "$inventory" && sha256sum --check --strict SHA256SUMS)

for part in frontend backend worker; do
    read -r image platform _ revision < "$inventory/$part.image.txt"
    [[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
    test "$platform" = linux/arm64
    test "$revision" = "$GITHUB_SHA"
    jq -e --arg image "$image" --arg rev "$GITHUB_SHA" \
        '.image_id == $image and .platform == "linux/arm64" and .revision == $rev and
         (.buildkit_id == $image or (.buildkit_id == .config_digest and .image_id == .manifest_digest))' \
        "$inventory/$part.digests.json" >/dev/null
done

current_phase="storage-preflight"
report_space
# The v6 database plus its temporary download/import staging can occupy several GiB.
require_space $((8 * 1024**3)) "grype-db-update"

scratch=$(mktemp -d "$RUNNER_TEMP/mm011g-scan.XXXXXXXX")
tmp_stage="$scratch/tmp"
mkdir -m 0700 "$tmp_stage"
export TMPDIR="$tmp_stage"

current_phase="download-grype"
asset=grype_0.122.1_linux_arm64.tar.gz
curl --fail --silent --show-error --location --retry 2 --max-time 120 \
    "https://github.com/anchore/grype/releases/download/v0.122.1/$asset" -o "$scratch/$asset"
printf '%s  %s\n' 819e5be3d9516432fedb7b6b56df7306c3a16607606dfc05826eefbb00e471da "$scratch/$asset" | sha256sum --check
tar -xzf "$scratch/$asset" -C "$scratch" grype
rm -f -- "$scratch/$asset"

current_phase="grype-db-update"
export GRYPE_DB_CACHE_DIR="$scratch/db" GRYPE_DB_AUTO_UPDATE=false GRYPE_CHECK_FOR_APP_UPDATE=false
timeout 20m "$scratch/grype" db update
find "$tmp_stage" -mindepth 1 -delete
"$scratch/grype" db status -o json | jq --arg rev "$GITHUB_SHA" \
    '{schemaVersion, built, valid, scanner: "Grype 0.122.1", revision: $rev}' > "$results/database.json"
jq -e '.valid == true and (.built | type == "string") and (.revision | length > 0)' "$results/database.json" >/dev/null
db_built=$(jq -r '.built' "$results/database.json")

require_space $((1 * 1024**3)) "grype-spdx-scans"
if [ -n "$detailed_dir" ]; then
    mkdir -p -m 0700 "$detailed_dir"
fi

summary_parts="$scratch/summary-parts.jsonl"
: > "$summary_parts"

for part in frontend backend worker; do
    current_phase="grype-scan-$part"
    read -r image _ < "$inventory/$part.image.txt"
    raw_scan="$scratch/$part.raw.json"
    timeout 3m "$scratch/grype" "sbom:$inventory/$part.spdx.json" -o json > "$raw_scan"
    jq -c --arg part "$part" --arg image "$image" --arg rev "$GITHUB_SHA" '{
        component: $part,
        image_id: $image,
        platform: "linux/arm64",
        revision: $rev,
        total_matches: (.matches | length),
        fix_available_matches: ([.matches[] | select(.vulnerability.fix.state == "fixed")] | length),
        by_severity: (
            reduce .matches[] as $m (
                {"Critical": 0, "High": 0, "Medium": 0, "Low": 0, "Negligible": 0, "Unknown": 0};
                ($m.vulnerability.severity // "Unknown") as $sev |
                .[$sev] = ((.[$sev] // 0) + 1)
            )
        )
    }' "$raw_scan" >> "$summary_parts"
    if [ -n "$detailed_dir" ]; then
        jq --arg image "$image" --arg rev "$GITHUB_SHA" --arg built "$db_built" \
            '{image_id: $image, platform: "linux/arm64", revision: $rev, database_built: $built,
              matches: [.matches[] | {
                package: .artifact.name, version: .artifact.version, type: .artifact.type,
                id: .vulnerability.id, severity: .vulnerability.severity, fix: .vulnerability.fix,
                namespace: .vulnerability.namespace
              }]}' "$raw_scan" > "$detailed_dir/$part.findings.json"
    fi
    rm -f -- "$raw_scan"
done

current_phase="write-scan-summary"
jq -s --arg rev "$GITHUB_SHA" --arg built "$db_built" '{
    revision: $rev,
    platform: "linux/arm64",
    scanner: "Grype 0.122.1",
    database_built: $built,
    detailed_findings_published: false,
    security_acceptance_status: "incomplete_review_required",
    limitations: [
        "SPDX scans of the final frontend Nginx image do not cover JavaScript dependencies bundled by Vite.",
        "SPDX scans of the backend image do not reliably identify patch provenance for native libraries extracted inside OrcaSlicer (Expat, liblzma, libmspack, zlib).",
        "Aggregate severity counts are informational only; private detailed triage, reachability review, license review and exact deployable image retention remain separate release gates."
    ],
    components: .
}' "$summary_parts" > "$results/summary.json"

(cd "$results" && LC_ALL=C sha256sum -- database.json summary.json > SHA256SUMS)
echo 'Package scans completed. Aggregate summary written without publishing detailed vulnerability findings. Review applicability, native-library gaps and licensing privately before approving any image.'
