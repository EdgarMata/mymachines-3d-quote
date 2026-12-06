#!/usr/bin/env bash
set -euo pipefail

test "$(uname -m)" = aarch64
inventory="$RUNNER_TEMP/mm011g-evidence"
results="$RUNNER_TEMP/mm011g-scan"
mkdir -m 0700 "$results"
(cd "$inventory" && sha256sum --check --strict SHA256SUMS)
for part in frontend backend worker; do
    read -r image platform _ revision < "$inventory/$part.image.txt"
    [[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
    test "$platform" = linux/arm64
    test "$revision" = "$GITHUB_SHA"
done

# The v6 database plus its temporary import can occupy several GiB.
test "$(df -B1 --output=avail "$RUNNER_TEMP" | tail -1)" -ge $((8 * 1024**3))
scratch=$(mktemp -d "$RUNNER_TEMP/mm011g-scan.XXXXXXXX")
asset=grype_0.122.1_linux_arm64.tar.gz
curl --fail --silent --show-error --location --retry 2 --max-time 120 \
    "https://github.com/anchore/grype/releases/download/v0.122.1/$asset" -o "$scratch/$asset"
printf '%s  %s\n' 819e5be3d9516432fedb7b6b56df7306c3a16607606dfc05826eefbb00e471da "$scratch/$asset" | sha256sum --check
tar -xzf "$scratch/$asset" -C "$scratch" grype
export GRYPE_DB_CACHE_DIR="$scratch/db" GRYPE_DB_AUTO_UPDATE=false GRYPE_CHECK_FOR_APP_UPDATE=false
timeout 32m "$scratch/grype" db update
"$scratch/grype" db status -o json | jq '{schemaVersion, built, valid, scanner: "Grype 0.122.1"}' > "$results/database.json"
jq -e '.valid == true and (.built | type == "string")' "$results/database.json" >/dev/null

for part in frontend backend worker; do
    read -r image _ < "$inventory/$part.image.txt"
    timeout 3m "$scratch/grype" "sbom:$inventory/$part.spdx.json" -o json |
        jq --arg image "$image" '{image_id: $image, matches: [.matches[] | {
            package: .artifact.name, version: .artifact.version, type: .artifact.type,
            id: .vulnerability.id, severity: .vulnerability.severity, fix: .vulnerability.fix,
            namespace: .vulnerability.namespace
        }]}' > "$results/$part.findings.json"
done
echo 'Package scans completed. Review applicability, native-library gaps and licensing before approving an image.'
