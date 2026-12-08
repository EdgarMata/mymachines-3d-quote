#!/usr/bin/env bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
mode=${1:-}
case "$mode" in
  preflight)
      exec "$script_dir/preflight-arm64.sh"
      ;;
  candidate)
      ;;
  *)
      printf 'Usage: %s <preflight|candidate>\n' "$0" >&2
      exit 2
      ;;
esac

scratch=""
persistent=""
capacity=""
builder=""
docker_root=""
current_phase="initialization"
declare -a owned_containers=()

free_bytes() {
    df -B1 --output=avail "$1" | tail -1 | tr -d '[:space:]'
}

format_gib() {
    awk -v bytes="$1" 'BEGIN { printf "%.2f GiB", bytes / 1073741824 }'
}

report_space_snapshot() {
    local path src tgt fstype majmin avail
    declare -A seen=()
    printf 'Storage snapshot (unique pools):\n'
    for path in "${RUNNER_TEMP:-}" "$docker_root" "/tmp"; do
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
        printf 'CANDIDATE FAILED during phase "%s" (exit code %d).\n' "$current_phase" "$exit_code" >&2
        report_space_snapshot >&2 || true
    fi
    if [ "${#owned_containers[@]}" -gt 0 ]; then
        docker rm -f "${owned_containers[@]}" >/dev/null 2>&1 || true
    fi
    if [ -n "$builder" ]; then
        docker buildx rm --force "$builder" >/dev/null 2>&1 || true
    fi
    if [ -n "$persistent" ]; then
        sudo -n rm -rf -- "$persistent" >/dev/null 2>&1 || true
    fi
    if [ -n "$capacity" ]; then
        sudo -n rm -rf -- "$capacity" >/dev/null 2>&1 || true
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
    local minimum=$1 label=${2:-checkpoint} path majmin fstype src tgt avail
    declare -A checked=()
    for path in "$RUNNER_TEMP" "$docker_root" "/tmp"; do
        if [ -z "$path" ] || [ ! -e "$path" ]; then
            printf 'Required storage path unavailable at %s: %s\n' "$label" "${path:-<unset>}" >&2
            exit 1
        fi
        majmin=$(findmnt -n -o MAJ:MIN --target "$path")
        fstype=$(findmnt -n -o FSTYPE --target "$path")
        if [ -n "${checked[$majmin|$fstype]+x}" ]; then
            continue
        fi
        checked["$majmin|$fstype"]=1
        avail=$(free_bytes "$path")
        src=$(findmnt -n -o SOURCE --target "$path")
        tgt=$(findmnt -n -o TARGET --target "$path")
        if [ "$avail" -lt "$minimum" ]; then
            printf 'Insufficient free space at %s on pool %s (SOURCE=%s TARGET=%s FSTYPE=%s): required %s bytes (%s), available %s bytes (%s). Use the independent ARM64 lab.\n' \
                "$label" "$majmin" "$src" "$tgt" "$fstype" "$minimum" "$(format_gib "$minimum")" "$avail" "$(format_gib "$avail")" >&2
            exit 1
        fi
    done
}

verify_candidate_tags() {
    test "$(docker image inspect -f '{{.Id}}' mymachines-3d-quote-backend:latest)" = "$backend"
    test "$(docker image inspect -f '{{.Id}}' mymachines-3d-quote-frontend:latest)" = "$frontend"
}

# All three repository Dockerfiles pin their base images by verified SHA-256 digest
# directly in Git, keeping normal CI, local builds, publication and qualification aligned.

current_phase="preflight"
timeout 2m "$script_dir/preflight-arm64.sh"
docker_root=$(docker info --format '{{.DockerRootDir}}')

current_phase="workspace-checks"
test -n "${RUNNER_TEMP:-}"
test -n "${GITHUB_SHA:-}"
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test -z "$(git status --porcelain --untracked-files=all)"
test "$(findmnt -n -o FSTYPE --target "$RUNNER_TEMP")" = ext4
require_space $((7 * 1024**3)) "candidate-start"

scratch=$(mktemp -d "$RUNNER_TEMP/mm011g.XXXXXXXX")
tmp_stage="$scratch/tmp"
mkdir -m 0700 "$tmp_stage"
export TMPDIR="$tmp_stage"
persistent="$scratch/persistent"
capacity="$scratch/${scratch##*/}-capacity"
sudo -n install -d -m 0700 -o 10001 -g 10001 "$persistent" "$capacity"
evidence="$RUNNER_TEMP/mm011g-evidence"
rm -rf -- "$evidence"
mkdir -m 0700 "$evidence"

run_token="mm011g-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-0}-$$"
builder="${run_token}-builder"
cat > "$scratch/ownership.txt" <<EOF
run_token=$run_token
github_sha=$GITHUB_SHA
scratch=$scratch
persistent=$persistent
capacity=$capacity
builder=$builder
EOF

current_phase="download-syft"
asset=syft_1.42.3_linux_arm64.tar.gz
curl --fail --silent --show-error --location --retry 2 --max-time 120 \
    "https://github.com/anchore/syft/releases/download/v1.42.3/$asset" -o "$scratch/$asset"
printf '%s  %s\n' dc630590c953347789d08f8ebf57c7d8094db89100785fcd94b1cddeac791804 "$scratch/$asset" | sha256sum --check
tar -xzf "$scratch/$asset" -C "$scratch" syft
rm -f -- "$scratch/$asset"

current_phase="create-qualification-builder"
timeout 2m docker buildx create --name "$builder" --driver docker-container --bootstrap >/dev/null

# Sequential builds on this disposable VM using the dedicated qualification builder.
# Build directly from the digest-pinned repository Dockerfiles.
for part in backend frontend worker; do
    current_phase="build-$part"
    extra_build_args=()
    case "$part" in
      backend)
          file=backend/Dockerfile
          tag=mymachines-3d-quote-backend:latest
          build_timeout=16m
          min_space=$((4 * 1024**3))
          ;;
      frontend)
          file=frontend/Dockerfile
          tag=mymachines-3d-quote-frontend:latest
          build_timeout=10m
          min_space=$((3 * 1024**3))
          extra_build_args+=(--build-arg "VITE_SOURCE_REVISION=$GITHUB_SHA")
          ;;
      worker)
          file=backend/worker.Dockerfile
          tag=mm011g-worker:local
          build_timeout=3m
          min_space=$((3 * 1024**3))
          ;;
    esac
    awk '/^FROM / && $2 !~ /@sha256:[0-9a-f]{64}$/ { exit 1 }' "$file"
    require_space "$min_space" "before-build-$part"
    timeout "$build_timeout" docker buildx build --builder "$builder" --platform linux/arm64 --load --provenance=false \
        --label "org.opencontainers.image.revision=$GITHUB_SHA" --iidfile "$scratch/$part.iid" \
        --metadata-file "$scratch/$part.build.json" --tag "$tag" "${extra_build_args[@]}" -f "$file" .
    iid=$(tr -d '[:space:]' < "$scratch/$part.iid")
    image=$(docker image inspect -f '{{.Id}}' "$tag")
    config_digest=$(jq -r '."containerimage.config.digest" // empty' "$scratch/$part.build.json")
    manifest_digest=$(jq -r '."containerimage.digest" // empty' "$scratch/$part.build.json")
    [[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
    [[ "$iid" =~ ^sha256:[0-9a-f]{64}$ ]]
    if [ "$iid" != "$image" ]; then
        test -n "$config_digest" && test -n "$manifest_digest"
        test "$iid" = "$config_digest" && test "$image" = "$manifest_digest"
    fi
    test "$(docker image inspect -f '{{.Os}}/{{.Architecture}}' "$image")" = linux/arm64
    printf '%s\n' "$image" > "$scratch/$part.image-id"
    docker image inspect -f '{{.Id}} {{.Os}}/{{.Architecture}} {{.Size}} {{index .Config.Labels "org.opencontainers.image.revision"}}' \
        "$image" > "$evidence/$part.image.txt"
    awk '/^FROM / { print $2 }' "$file" > "$evidence/$part.bases.txt"
    jq --arg image "$image" --arg iid "$iid" --arg rev "$GITHUB_SHA" \
      '{image_id: $image, buildkit_id: $iid, platform: "linux/arm64", revision: $rev,
        config_digest: ."containerimage.config.digest", manifest_digest: ."containerimage.digest"}' \
      "$scratch/$part.build.json" > "$evidence/$part.digests.json"
done

# Remove ONLY the dedicated qualification builder and its private cache volume now
# that all three final candidate images are loaded and verified by ID.
current_phase="remove-qualification-builder"
timeout 1m docker buildx rm --force "$builder" >/dev/null
builder=""
report_space_snapshot

backend=$(cat "$scratch/backend.image-id")
frontend=$(cat "$scratch/frontend.image-id")
worker=$(cat "$scratch/worker.image-id")

current_phase="verify-frontend-packages"
check_fe="${run_token}-check-fe"
owned_containers+=("$check_fe")
timeout 1m docker run --rm -i --pull=never --name "$check_fe" --network none -e "EXPECTED_SHA=$GITHUB_SHA" "$frontend" sh -e <<'SH' > "$evidence/frontend.packages.txt"
nginx_ver=$(nginx -v 2>&1)
printf '%s\n' "$nginx_ver"
test "$nginx_ver" = "nginx version: nginx/1.30.8"
packages=$(awk -F: '
    $1 == "P" { name = $2 }
    $1 == "V" && (name == "nginx" || name == "alpine-release" || name == "libssl3" || name == "libcrypto3" || name == "zlib" || name == "busybox" || name == "busybox-binsh" || name == "ssl_client") { print name, $2 }
' /lib/apk/db/installed)
printf '%s\n' "$packages"
printf '%s\n' "$packages" | grep -Fxq 'nginx 1.30.8-r1'
! grep -Fqx 'P:libxml2' /lib/apk/db/installed
apk version -t "$(printf '%s\n' "$packages" | awk '$1=="zlib"{print $2}')" "1.4-r0" | grep -Eq '^[=>]$'
apk version -t "$(printf '%s\n' "$packages" | awk '$1=="libssl3"{print $2}')" "3.5.10-r0" | grep -Eq '^[=>]$'
apk version -t "$(printf '%s\n' "$packages" | awk '$1=="libcrypto3"{print $2}')" "3.5.10-r0" | grep -Eq '^[=>]$'
apk version -t "$(printf '%s\n' "$packages" | awk '$1=="busybox"{print $2}')" "1.37.0-r32" | grep -Eq '^[=>]$'
test -s /usr/share/nginx/html/LICENSE
test -s /usr/share/nginx/html/THIRD_PARTY_NOTICES.md
test -s /usr/share/nginx/html/THIRD_PARTY_LICENSES.md
grep -Fq "$EXPECTED_SHA" /usr/share/nginx/html/assets/*.js
SH
cat "$evidence/frontend.packages.txt"

current_phase="verify-backend-orcaslicer-and-openssl"
check_be="${run_token}-check-be"
owned_containers+=("$check_be")
timeout 1m docker run --rm --pull=never --name "$check_be" --network none "$backend" python -c '
import json
from pathlib import Path
data = json.loads(Path("/opt/orca/quote-build.json").read_text())
assert data == {"version": "2.4.2", "architecture": "arm64"}, data
print(json.dumps(data, sort_keys=True))
' > "$evidence/backend.orcaslicer.json"
cat "$evidence/backend.orcaslicer.json"

for part in backend worker; do
    check_ossl="${run_token}-check-${part}-ossl"
    owned_containers+=("$check_ossl")
    target_image=$(cat "$scratch/$part.image-id")
    timeout 1m docker run --rm -i --pull=never --name "$check_ossl" --network none "$target_image" sh -e <<'SH' > "$evidence/$part.packages.txt"
dpkg-query -W -f='${Package} ${Version}\n' libssl3t64 openssl openssl-provider-legacy
for pkg in libssl3t64 openssl openssl-provider-legacy; do
    ver=$(dpkg-query -W -f='${Version}' "$pkg")
    dpkg --compare-versions "$ver" ge "3.5.10-1~deb13u1"
done
SH
    cat "$evidence/$part.packages.txt"
done

current_phase="nginx-abuse-tests"
verify_candidate_tags
timeout 4m backend/tests/run_nginx_abuse_tests.sh
verify_candidate_tags

current_phase="commercial-checks"
timeout 7m python3 backend/tests/run_commercial_checks.py --isolated-gateway
verify_candidate_tags

current_phase="max-stl"
require_space $((3 * 1024**3)) "before-max-stl"
timeout 9m "$script_dir/max-stl.sh" "$backend" "$frontend" "$capacity" bind "$evidence/max-stl.memory.txt"

current_phase="backend-persistent-unittests"
be_tests="${run_token}-be-tests"
owned_containers+=("$be_tests")
# Writable persistent ext4 for SQLite and a separate bounded slicing workspace.
timeout 7m docker run --rm --pull=never --name "$be_tests" --network none --user 10001:10001 --cpus 2 --memory 4g \
    --pids-limit 96 --tmpfs /project/tmp:uid=10001,gid=10001,mode=0700,size=512m \
    --mount "type=bind,source=$persistent,target=/persist" \
    --mount "type=bind,source=$PWD/backend/tests,target=/tests,readonly" \
    -e TMPDIR=/persist -e PYTHONPATH=/app:/tests -e OPENBLAS_NUM_THREADS=1 \
    "$backend" python -B -m unittest -v \
      test_configuration_management.ConfigurationTests.test_real_quote_pins_revision_and_historical_receipt_across_activation \
      test_managed_profiles.ManagedProfileTests.test_migration_is_atomic_and_unavailable_history_is_retained \
      test_managed_profiles.ManagedProfileTests.test_real_calibration_quote_activation_and_rollback_pin_exact_bytes \
      test_temp_storage.TestTempStorage.test_inherited_slicer_lock_survives_abrupt_backend_exit

current_phase="worker-persistent-unittests"
wk_tests="${run_token}-wk-tests"
owned_containers+=("$wk_tests")
timeout 3m docker run --rm --pull=never --name "$wk_tests" --network none --read-only --cpus 0.5 --memory 192m \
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

# Same final candidate image IDs throughout. Catalog runtime packages offline;
# browser bundles, embedded native libraries and vulnerability disposition remain separate gates.
for part in backend frontend worker; do
    current_phase="syft-scan-$part"
    image=$(cat "$scratch/$part.image-id")
    image_size=$(docker image inspect -f '{{.Size}}' "$image")
    case "$part" in
      backend) syft_timeout=6m ;;
      frontend|worker) syft_timeout=2m ;;
    esac
    # Syft exports the image tarball and unpacks layers in TMPDIR ($tmp_stage).
    needed=$((image_size * 2 + 512 * 1024**2))
    min_floor=$((2 * 1024**3))
    if [ "$needed" -lt "$min_floor" ]; then
        needed=$min_floor
    fi
    require_space "$needed" "before-syft-$part"
    SYFT_CHECK_FOR_APP_UPDATE=false SYFT_PYTHON_ENABLE_LICENSE_REMOTE_LOOKUP=false \
        TMPDIR="$tmp_stage" timeout "$syft_timeout" "$scratch/syft" scan "docker:$image" \
        -o "spdx-json=$evidence/$part.spdx.json"
    find "$tmp_stage" -mindepth 1 -delete
done

current_phase="manifest"
(
    cd "$evidence"
    LC_ALL=C sha256sum -- \
        backend.bases.txt backend.digests.json backend.image.txt backend.orcaslicer.json backend.packages.txt backend.spdx.json \
        frontend.bases.txt frontend.digests.json frontend.image.txt frontend.packages.txt frontend.spdx.json \
        max-stl.memory.txt \
        worker.bases.txt worker.digests.json worker.image.txt worker.packages.txt worker.spdx.json \
        > SHA256SUMS
)
printf 'Candidate checks exercised by this job completed. See the qualification matrix for outstanding checks.\n'
