#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 3 ] || [ "$#" -gt 5 ]; then
    printf 'Usage: %s <backend_image> <frontend_image> <state_path> [bind|volume] [memory_report_file]\n' "$0" >&2
    exit 2
fi

backend=$1
frontend=$2
state=$3
storage_type=${4:-bind}
memory_report=${5:-}
case "$storage_type" in
    bind|volume) ;;
    *) exit 2 ;;
esac
prefix="mm011g-${state##*/}"
network="$prefix-stl"
api="$prefix-api"
proxy="$prefix-proxy"
client="$prefix-client"
current_phase="setup"

cleanup() {
    local exit_code=$?
    trap - EXIT INT TERM
    if [ "$exit_code" -ne 0 ]; then
        printf 'max-stl FAILED during phase "%s" (exit code %d).\n' "$current_phase" "$exit_code" >&2
        docker logs --tail 30 "$api" >&2 || true
        docker logs --tail 30 "$proxy" >&2 || true
    fi
    docker rm -f "$client" "$proxy" "$api" >/dev/null 2>&1 || true
    docker network rm "$network" >/dev/null 2>&1 || true
    exit "$exit_code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

current_phase="network-create"
docker network create --internal --ipv6=false -o com.docker.network.bridge.gateway_mode_ipv4=isolated "$network" >/dev/null
test "$(docker network inspect -f '{{.Internal}} {{.EnableIPv6}} {{index .Options "com.docker.network.bridge.gateway_mode_ipv4"}}' "$network")" = 'true false isolated'

current_phase="start-services"
docker run -d --pull=never --init --name "$api" --network "$network" --network-alias backend \
    --cpus 2 --memory 4g --pids-limit 96 --user 10001:10001 \
    --tmpfs /project/tmp:uid=10001,gid=10001,mode=0700,size=512m \
    --mount "type=$storage_type,source=$state,target=/state" \
    -e APP_ENV=development -e COMMERCIAL_STORAGE_DIR=/state -e COMMERCIAL_LEAD_CAPTURE_ENABLED=true \
    -e COMMERCIAL_REQUESTS_ENABLED=true -e COMMERCIAL_MAX_DATABASE_BYTES=67108864 \
    -e COMMERCIAL_MAX_MANUFACTURING_BYTES=268435456 -e OPENBLAS_NUM_THREADS=1 "$backend" >/dev/null
docker run -d --pull=never --name "$proxy" --network "$network" --network-alias frontend \
    --cpus 0.5 --memory 256m --pids-limit 48 "$frontend" >/dev/null

current_phase="wait-health"
for attempt in $(seq 1 36); do
    if docker exec "$api" curl -fs -o /dev/null --max-time 2 http://frontend/api/health; then
        break
    fi
    test "$attempt" -lt 36
    sleep 1
done

current_phase="run-max-stl-client"
# This client sees only the synthetic bridge. It mounts the fixture DB read-only.
timeout 7m docker run --rm --pull=never --name "$client" --network "$network" --user 10001:10001 \
    --cpus 0.5 --memory 512m --pids-limit 48 -e OPENBLAS_NUM_THREADS=1 \
    --mount "type=$storage_type,source=$state,target=/persist,readonly" \
    --mount "type=bind,source=$PWD/tools/qualification/max_stl.py,target=/tmp/qualification.py,readonly" \
    "$backend" python -B /tmp/qualification.py

current_phase="record-cgroup-memory"
if [ -n "$memory_report" ]; then
    : > "$memory_report"
fi
for role_and_container in "api:$api" "proxy:$proxy"; do
    role="${role_and_container%%:*}"
    container="${role_and_container#*:}"
    peak=$(docker exec "$container" sh -ec 'cat /sys/fs/cgroup/memory.peak')
    line="${role} cgroup_memory_peak_bytes=${peak}"
    printf '%s\n' "$line"
    if [ -n "$memory_report" ]; then
        printf '%s\n' "$line" >> "$memory_report"
    fi
done
