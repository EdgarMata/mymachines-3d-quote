#!/usr/bin/env bash
set -euo pipefail

# Standalone ARM64 runner capability and storage preflight survey.
# Distinguishes confirmed capabilities from unverified ones and isolates any
# temporary mutation behind explicit logging and guaranteed teardown.

allow_isolated_probe=true
for arg in "$@"; do
    case "$arg" in
      --no-probes)
          allow_isolated_probe=false
          ;;
      -h|--help)
          cat <<'USAGE'
Usage: tools/qualification/preflight-arm64.sh [--no-probes]

Surveys an ARM64 Linux host or GitHub-hosted runner for qualification readiness.
By default runs one isolated, trap-cleaned temporary Docker network probe to
verify bridge gateway_mode_ipv4=isolated support. Pass --no-probes for strictly
read-only inspection (leaves isolated bridge gateway capability UNVERIFIED).
USAGE
          exit 0
          ;;
      *)
          printf 'Unknown option: %s\n' "$arg" >&2
          exit 2
          ;;
    esac
done

probe_network=""
current_phase="initialization"
missing_required=()

cleanup() {
    local exit_code=$?
    trap - EXIT INT TERM
    if [ -n "$probe_network" ]; then
        if ! docker network rm "$probe_network" >/dev/null 2>&1; then
            printf 'WARNING: failed to remove temporary probe network %s.\n' "$probe_network" >&2
        fi
    fi
    if [ "$exit_code" -ne 0 ]; then
        printf 'PREFLIGHT FAILED during phase "%s" (exit code %d).\n' "$current_phase" "$exit_code" >&2
    fi
    exit "$exit_code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

free_bytes() {
    df -B1 --output=avail "$1" | tail -1 | tr -d '[:space:]'
}

format_gib() {
    awk -v bytes="$1" 'BEGIN { printf "%.2f GiB", bytes / 1073741824 }'
}

current_phase="required-commands"
printf '=== Required commands ===\n'
required_cmds=(awk bash curl df docker findmnt git jq mktemp python3 sed sha256sum sudo tar timeout)
for cmd in "${required_cmds[@]}"; do
    if path=$(command -v "$cmd" 2>/dev/null); then
        printf '  [CONFIRMED] %s -> %s\n' "$cmd" "$path"
    else
        printf '  [MISSING]   %s\n' "$cmd"
        missing_required+=("$cmd")
    fi
done
if [ "${#missing_required[@]}" -gt 0 ]; then
    printf 'Missing required commands: %s\n' "${missing_required[*]}" >&2
    exit 1
fi

current_phase="architecture-and-host"
printf '\n=== Host and architecture ===\n'
host_arch=$(uname -m)
printf 'Host architecture: %s\n' "$host_arch"
if [ "$host_arch" != "aarch64" ]; then
    printf 'Expected native aarch64 host architecture; observed %s.\n' "$host_arch" >&2
    exit 1
fi
printf 'CPUs: %s\n' "$(nproc)"
grep -E '^Mem(Total|Available):' /proc/meminfo || true

docker_arch=$(docker info --format '{{.Architecture}}')
printf 'Docker daemon architecture: %s\n' "$docker_arch"
case "$docker_arch" in
  aarch64|arm64) ;;
  *)
      printf 'Expected arm64/aarch64 Docker daemon; observed %s.\n' "$docker_arch" >&2
      exit 1
      ;;
esac

current_phase="docker-and-buildx"
printf '\n=== Docker engine, API and Buildx ===\n'
client_ver=$(docker version --format '{{.Client.Version}}')
client_api=$(docker version --format '{{.Client.APIVersion}}')
server_ver=$(docker version --format '{{.Server.Version}}')
server_api=$(docker version --format '{{.Server.APIVersion}}')
server_min_api=$(docker version --format '{{.Server.MinAPIVersion}}')
docker_driver=$(docker info --format '{{.Driver}}')
cgroup_ver=$(docker info --format '{{.CgroupVersion}}')
docker_root=$(docker info --format '{{.DockerRootDir}}')

printf 'Docker client: %s (API %s)\n' "$client_ver" "$client_api"
printf 'Docker server: %s (API %s, min API %s)\n' "$server_ver" "$server_api" "$server_min_api"
printf 'Docker storage driver: %s; cgroups: v%s; root: %s\n' "$docker_driver" "$cgroup_ver" "$docker_root"

buildx_status="UNAVAILABLE"
buildx_version=""
if buildx_version=$(docker buildx version 2>&1); then
    buildx_status="CONFIRMED"
    printf 'Docker Buildx: [CONFIRMED] %s\n' "$buildx_version"
    docker buildx ls || true
else
    printf 'Docker Buildx: [UNAVAILABLE] %s\n' "$buildx_version"
fi

current_phase="platform-save-load"
printf '\n=== Platform-specific image save/load capability ===\n'
save_cli_status="UNSUPPORTED"
load_cli_status="UNSUPPORTED"
if docker image save --help 2>&1 | grep -Fq -- '--platform'; then
    save_cli_status="CONFIRMED"
fi
if docker image load --help 2>&1 | grep -Fq -- '--platform'; then
    load_cli_status="CONFIRMED"
fi
printf 'docker image save --platform CLI flag: [%s]\n' "$save_cli_status"
printf 'docker image load --platform CLI flag: [%s]\n' "$load_cli_status"
printf 'Server-side save/load --platform execution: [UNVERIFIED] (requires an image artifact; verify during candidate or retention rehearsal)\n'

current_phase="sudo-and-cgroups"
printf '\n=== Privilege and cgroup telemetry ===\n'
sudo_status="UNAVAILABLE"
if sudo -n true >/dev/null 2>&1; then
    sudo_status="CONFIRMED"
fi
printf 'Non-interactive sudo (sudo -n true): [%s]\n' "$sudo_status"

host_mem_peak_status="UNVERIFIED"
host_mem_peak_detail="cgroup v2 memory.peak not readable from current process cgroup"
if [ "$cgroup_ver" = "2" ]; then
    self_cgroup_rel=$(awk -F: '$1 == "0" { print $3; exit }' /proc/self/cgroup 2>/dev/null || true)
    if [ -n "$self_cgroup_rel" ] && [ -r "/sys/fs/cgroup${self_cgroup_rel}/memory.peak" ]; then
        peak_val=$(cat "/sys/fs/cgroup${self_cgroup_rel}/memory.peak" 2>/dev/null || true)
        if [[ "$peak_val" =~ ^[0-9]+$ ]]; then
            host_mem_peak_status="CONFIRMED"
            host_mem_peak_detail="/sys/fs/cgroup${self_cgroup_rel}/memory.peak=${peak_val} bytes"
        fi
    fi
fi
printf 'Host kernel cgroup v2 memory.peak: [%s] (%s)\n' "$host_mem_peak_status" "$host_mem_peak_detail"
printf 'Container /sys/fs/cgroup/memory.peak: [UNVERIFIED] (requires starting a container; verified in candidate max-stl phase)\n'

current_phase="isolated-gateway-probe"
printf '\n=== Isolated Docker bridge gateway capability ===\n'
gateway_status="UNVERIFIED"
if [ "$allow_isolated_probe" = true ]; then
    probe_network="mm011g-preflight-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-0}-$$"
    printf '[TEMPORARY MUTATION - ISOLATED PROBE] Creating and immediately removing disposable Docker network %s.\n' "$probe_network"
    if docker network create --internal --ipv6=false \
        -o com.docker.network.bridge.gateway_mode_ipv4=isolated "$probe_network" >/dev/null; then
        observed=$(docker network inspect \
            -f '{{.Internal}} {{.EnableIPv6}} {{index .Options "com.docker.network.bridge.gateway_mode_ipv4"}}' \
            "$probe_network")
        if [ "$observed" = "true false isolated" ]; then
            gateway_status="CONFIRMED"
            printf 'Isolated bridge gateway probe: [CONFIRMED] (%s)\n' "$observed"
        else
            gateway_status="UNSUPPORTED"
            printf 'Isolated bridge gateway probe: [UNSUPPORTED] (observed: %s)\n' "$observed" >&2
        fi
        docker network rm "$probe_network" >/dev/null
        probe_network=""
        printf '[TEMPORARY MUTATION - ISOLATED PROBE] Disposable network removed.\n'
    else
        probe_network=""
        gateway_status="UNSUPPORTED"
        printf 'Isolated bridge gateway probe: [UNSUPPORTED] (docker network create failed)\n' >&2
    fi
else
    printf 'Isolated bridge gateway probe: [UNVERIFIED] (skipped via --no-probes; requires temporary Docker network creation)\n'
fi

current_phase="storage-pools"
printf '\n=== Storage paths and physical pool identification ===\n'
runner_temp_path="${RUNNER_TEMP:-}"
workspace_path="${GITHUB_WORKSPACE:-$PWD}"

declare -a labels=("Docker root" "RUNNER_TEMP" "/tmp" "GITHUB_WORKSPACE")
declare -a paths=("$docker_root" "$runner_temp_path" "/tmp" "$workspace_path")
declare -A pool_source=()
declare -A pool_target=()
declare -A pool_fstype=()
declare -A pool_avail=()
declare -A pool_members=()
declare -a pool_order=()
runner_temp_fstype="UNAVAILABLE"

for i in "${!labels[@]}"; do
    label="${labels[$i]}"
    path="${paths[$i]}"
    if [ -z "$path" ] || [ ! -e "$path" ]; then
        printf '  %-18s path=%s [UNAVAILABLE]\n' "$label:" "${path:-<unset>}"
        continue
    fi
    src=$(findmnt -n -o SOURCE --target "$path")
    tgt=$(findmnt -n -o TARGET --target "$path")
    fstype=$(findmnt -n -o FSTYPE --target "$path")
    majmin=$(findmnt -n -o MAJ:MIN --target "$path")
    avail=$(free_bytes "$path")
    printf '  %-18s path=%s SOURCE=%s TARGET=%s FSTYPE=%s AVAIL=%s (%s)\n' \
        "$label:" "$path" "$src" "$tgt" "$fstype" "$avail" "$(format_gib "$avail")"
    if [ "$label" = "RUNNER_TEMP" ]; then
        runner_temp_fstype="$fstype"
    fi
    pool_key="${majmin}|${fstype}"
    if [ -z "${pool_members[$pool_key]+x}" ]; then
        pool_order+=("$pool_key")
        pool_source["$pool_key"]="$src"
        pool_target["$pool_key"]="$tgt"
        pool_fstype["$pool_key"]="$fstype"
        pool_avail["$pool_key"]="$avail"
        pool_members["$pool_key"]="$label"
    else
        pool_members["$pool_key"]="${pool_members[$pool_key]}, $label"
        if [[ ",${pool_target[$pool_key]}," != *",$tgt,"* ]]; then
            pool_target["$pool_key"]="${pool_target[$pool_key]},$tgt"
        fi
    fi
done

printf '\n=== Unique storage pools (each shared pool counted once) ===\n'
for key in "${pool_order[@]}"; do
    avail="${pool_avail[$key]}"
    printf '  Pool DEV=%s SOURCE=%s TARGET=%s FSTYPE=%s AVAIL=%s (%s) | Shared by: %s\n' \
        "${key%%|*}" "${pool_source[$key]}" "${pool_target[$key]}" "${pool_fstype[$key]}" \
        "$avail" "$(format_gib "$avail")" "${pool_members[$key]}"
done
printf 'Note: Host/hypervisor physical backing outside this VM cannot be independently measured from inside the guest.\n'

current_phase="capability-summary"
printf '\n=== Capability status summary ===\n'
printf '  Native ARM64 host & Docker daemon:       CONFIRMED (%s / %s)\n' "$host_arch" "$docker_arch"
printf '  Required commands:                       CONFIRMED\n'
printf '  Docker Buildx CLI:                       %s\n' "$buildx_status"
printf '  save/load --platform CLI flags:          save=%s load=%s\n' "$save_cli_status" "$load_cli_status"
printf '  save/load --platform server execution:   UNVERIFIED\n'
printf '  Isolated Docker bridge gateway:          %s\n' "$gateway_status"
printf '  Non-interactive sudo:                    %s\n' "$sudo_status"
printf '  Host kernel cgroup v2 memory.peak:       %s\n' "$host_mem_peak_status"
printf '  Container cgroup memory.peak:            UNVERIFIED\n'
printf '  RUNNER_TEMP filesystem type:             %s (candidate requires ext4)\n' "$runner_temp_fstype"
printf '  SQLite contention on runner ext4 bind:   UNVERIFIED (tested only in candidate mode)\n'

if [ "$buildx_status" != "CONFIRMED" ] || [ "$gateway_status" = "UNSUPPORTED" ]; then
    printf 'Mandatory runner capability check failed (buildx=%s, isolated_gateway=%s).\n' \
        "$buildx_status" "$gateway_status" >&2
    exit 1
fi

printf 'ARM64 preflight survey completed.\n'
