#!/usr/bin/env bash
set -euo pipefail

free_bytes() {
    df -B1 --output=avail "$1" | tail -1 | tr -d ' '
}

preflight() {
    test "$(uname -m)" = aarch64
    case "$(docker info --format '{{.Architecture}}')" in
      aarch64|arm64) ;;
      *) return 1 ;;
    esac
    docker_root=$(docker info --format '{{.DockerRootDir}}')
    printf 'Architecture: %s. CPUs: %s.\n' "$(uname -m)" "$(nproc)"
    grep -E '^Mem(Total|Available):' /proc/meminfo
    docker info --format 'Docker {{.ServerVersion}} storage {{.Driver}} cgroups {{.CgroupVersion}}'
    printf 'Docker filesystem: %s; available bytes: %s\n' \
        "$(findmnt -n -o FSTYPE --target "$docker_root")" "$(free_bytes "$docker_root")"
    printf 'Workspace filesystem: %s; available bytes: %s\n' \
        "$(findmnt -n -o FSTYPE --target "$RUNNER_TEMP")" "$(free_bytes "$RUNNER_TEMP")"
}

require_space() {
    local minimum=$1 path
    for path in "$RUNNER_TEMP" "$docker_root"; do
        if [ "$(free_bytes "$path")" -lt "$minimum" ]; then
            echo "Insufficient free space at this checkpoint. Use the independent ARM64 lab."
            exit 1
        fi
    done
}

# These public registry index digests preserve the exact selected images for both architectures.
python_base='python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7'
node_base='node:24-alpine@sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54'

preflight
if [ "$1" = preflight ]; then
    exit 0
fi
test "$1" = candidate
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test -z "$(git status --porcelain --untracked-files=all)"
test "$(findmnt -n -o FSTYPE --target "$RUNNER_TEMP")" = ext4
require_space $((7 * 1024**3))

scratch=$(mktemp -d "$RUNNER_TEMP/mm011g.XXXXXXXX")
persistent="$scratch/persistent"
capacity="$scratch/${scratch##*/}-capacity"
sudo install -d -m 0700 -o 10001 -g 10001 "$persistent" "$capacity"
evidence="$RUNNER_TEMP/mm011g-evidence"
mkdir -m 0700 "$evidence"

asset=syft_1.42.3_linux_arm64.tar.gz
curl --fail --silent --show-error --location --retry 2 --max-time 120 \
    "https://github.com/anchore/syft/releases/download/v1.42.3/$asset" -o "$scratch/$asset"
printf '%s  %s\n' dc630590c953347789d08f8ebf57c7d8094db89100785fcd94b1cddeac791804 "$scratch/$asset" | sha256sum --check
tar -xzf "$scratch/$asset" -C "$scratch" syft

# Sequential builds on this disposable VM. Repository Dockerfiles remain the
# source of truth; resolve floating bases in copies outside the build context.
for part in backend frontend worker; do
    case "$part" in
      backend) file=backend/Dockerfile; tag=mymachines-3d-quote-backend:latest ;;
      frontend) file=frontend/Dockerfile; tag=mymachines-3d-quote-frontend:latest ;;
      worker) file=backend/worker.Dockerfile; tag=mm011g-worker:local ;;
    esac
    pinned="$scratch/$part.Dockerfile"
    sed -e "s|^FROM python:3.13-slim$|FROM $python_base|" \
        -e "s|^FROM node:24-alpine AS build$|FROM $node_base AS build|" "$file" > "$pinned"
    awk '/^FROM / && $2 !~ /@sha256:[0-9a-f]{64}$/ { exit 1 }' "$pinned"
    require_space $((3 * 1024**3))
    timeout 25m docker buildx build --platform linux/arm64 --load --provenance=false \
        --label "org.opencontainers.image.revision=$GITHUB_SHA" --iidfile "$scratch/$part.iid" \
        --metadata-file "$scratch/$part.build.json" --tag "$tag" -f "$pinned" .
    image=$(docker image inspect -f '{{.Id}}' "$tag")
    test "$(docker image inspect -f '{{.Os}}/{{.Architecture}}' "$image")" = linux/arm64
    printf '%s\n' "$image" > "$scratch/$part.image-id"
    docker image inspect -f '{{.Id}} {{.Os}}/{{.Architecture}} {{.Size}} {{index .Config.Labels "org.opencontainers.image.revision"}}' \
        "$image" > "$evidence/$part.image.txt"
    awk '/^FROM / { print $2 }' "$pinned" > "$evidence/$part.bases.txt"
    jq --arg iid "$(cat "$scratch/$part.iid")" \
      '{buildkit_id: $iid, config_digest: ."containerimage.config.digest", manifest_digest: ."containerimage.digest"}' \
      "$scratch/$part.build.json" > "$evidence/$part.digests.json"
done

backend=$(cat "$scratch/backend.image-id")
frontend=$(cat "$scratch/frontend.image-id")
worker=$(cat "$scratch/worker.image-id")
docker run --rm -i --pull=never --network none "$frontend" sh -e <<'SH'
test "$(nginx -v 2>&1)" = "nginx version: nginx/1.30.8"
packages=$(awk -F: '
    $1 == "P" { name = $2 }
    $1 == "V" && (name == "nginx" || name == "alpine-release" || name == "libssl3") { print name, $2 }
' /lib/apk/db/installed)
printf '%s\n' "$packages"
printf '%s\n' "$packages" | grep -Fxq 'nginx 1.30.8-r1'
SH
docker run --rm --pull=never --network none "$backend" python -c '
import json
from pathlib import Path
assert json.loads(Path("/opt/orca/quote-build.json").read_text()) == {"version": "2.4.2", "architecture": "arm64"}
'
backend/tests/run_nginx_abuse_tests.sh
python3 backend/tests/run_commercial_checks.py --isolated-gateway
require_space $((3 * 1024**3))
tools/qualification/max-stl.sh "$backend" "$frontend" "$capacity"

# Writable persistent ext4 for SQLite and a separate bounded slicing workspace.
docker run --rm --pull=never --network none --user 10001:10001 --cpus 2 --memory 4g \
    --pids-limit 96 --tmpfs /project/tmp:uid=10001,gid=10001,mode=0700,size=512m \
    --mount "type=bind,source=$persistent,target=/persist" \
    --mount "type=bind,source=$PWD/backend/tests,target=/tests,readonly" \
    -e TMPDIR=/persist -e PYTHONPATH=/app:/tests -e OPENBLAS_NUM_THREADS=1 \
    "$backend" python -B -m unittest -v \
      test_configuration_management.ConfigurationTests.test_real_quote_pins_revision_and_historical_receipt_across_activation \
      test_managed_profiles.ManagedProfileTests.test_migration_is_atomic_and_unavailable_history_is_retained \
      test_managed_profiles.ManagedProfileTests.test_real_calibration_quote_activation_and_rollback_pin_exact_bytes \
      test_temp_storage.TestTempStorage.test_inherited_slicer_lock_survives_abrupt_backend_exit

docker run --rm --pull=never --network none --read-only --cpus 0.5 --memory 192m \
    --pids-limit 32 --cap-drop ALL --security-opt no-new-privileges \
    --tmpfs /tmp:uid=10001,gid=10001,mode=0700,size=16m \
    --mount "type=bind,source=$persistent,target=/persist" \
    --mount "type=bind,source=$PWD/backend/tests,target=/tests,readonly" \
    -e TMPDIR=/persist -e PYTHONPATH=/app:/tests \
    "$worker" python -B -m unittest -v \
      test_commercial_delivery.TestOutbox.test_lease_fencing_with_competing_workers_and_recovery \
      test_commercial_delivery.TestOutbox.test_existing_schema_allows_parallel_readers_during_writer_contention \
      test_commercial_delivery.TestOutbox.test_contended_finish_recovers_by_lookup_after_lease_expiry \
      test_commercial_delivery.TestOutbox.test_transient_claim_contention_retries_only_lock_acquisition \
      test_commercial_delivery.TestMigration.test_concurrent_initialization_exposes_only_the_complete_schema

# Same image IDs throughout. Catalog runtime packages offline; additional
# browser/native inventories and vulnerability disposition are separate gates.
for part in backend frontend worker; do
    image=$(cat "$scratch/$part.image-id")
    require_space $((2 * 1024**3))
    SYFT_CHECK_FOR_APP_UPDATE=false SYFT_PYTHON_ENABLE_LICENSE_REMOTE_LOOKUP=false \
        timeout 12m "$scratch/syft" scan "docker:$image" -o "spdx-json=$evidence/$part.spdx.json"
done
(cd "$evidence" && sha256sum -- *.spdx.json *.image.txt *.bases.txt *.digests.json > SHA256SUMS)
printf 'Candidate checks exercised by this job completed. See the qualification matrix for outstanding checks.\n'
