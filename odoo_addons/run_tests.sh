#!/usr/bin/env bash
# Run only against new disposable containers with no published ports or external route.
set -euo pipefail

worker_image=""
odoo_image="${ODOO_TEST_IMAGE:-odoo:18.0}"
addon_tests=(--test-enable --test-tags /my_3d_quote)
privacy_only=false
if [[ $# -eq 2 && $1 == --worker-image ]]; then
    worker_image=$2
elif [[ $# -eq 1 && $1 == --mail-privacy-only ]]; then
    addon_tests=()
    privacy_only=true
elif [[ $# -ne 0 ]]; then
    echo "Usage: $0 [--worker-image LOCAL_IMAGE | --mail-privacy-only]" >&2
    exit 2
fi

addons=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repository=$(dirname -- "$addons")
prefix="my-3d-quote-test-$$-${RANDOM}"
network="$prefix"
postgres="$prefix-pg"
odoo="$prefix-odoo"
init="$prefix-init"
mail="$prefix-mail"
worker_storage=""
password=$(python3 -c 'import secrets; print(secrets.token_hex(24))')

# The caller pulls/approves these images before running this harness.
docker image inspect "$odoo_image" postgres:16 >/dev/null
http_interface=127.0.0.1
if [[ -n $worker_image ]]; then
    docker image inspect "$worker_image" >/dev/null
    http_interface=0.0.0.0
fi
docker network create --internal "$network" >/dev/null
cleanup() {
    docker stop -t 5 "$init" "$mail" "$odoo" "$postgres" >/dev/null 2>&1 || true
    docker network rm "$network" >/dev/null 2>&1 || true
    if [[ -n $worker_storage ]]; then
        docker volume rm "$worker_storage" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker run --detach --rm --pull=never --name "$postgres" --network "$network" \
    --network-alias db --cpus 1 --memory 768m --pids-limit 128 --tmpfs /var/lib/postgresql/data:size=512m -e POSTGRES_USER=odoo \
    -e "POSTGRES_PASSWORD=$password" postgres:16 >/dev/null

odoo_args=(--rm --pull=never --network "$network" --cpus 2 --memory 2g --pids-limit 128 -e HOST=db -e USER=odoo -e "PASSWORD=$password"
    --mount "type=bind,source=$addons,target=/mnt/extra-addons,readonly")
docker run --name "$init" "${odoo_args[@]}" "$odoo_image" odoo -d quote_test -i my_3d_quote,base_automation --without-demo=all \
    "${addon_tests[@]}" --stop-after-init --http-interface=127.0.0.1 --max-cron-threads=0

# Run mail privacy checks before starting the HTTP server for RPC tests.
docker run --interactive --name "$mail" "${odoo_args[@]}" "$odoo_image" \
    sh -c 'odoo shell --no-http --max-cron-threads=0 -d quote_test --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD"' \
    < "$addons/my_3d_quote/tests/mail_privacy_scenario.py"
if "$privacy_only"; then
    exit 0
fi

# Commit automation rules and RPC credentials before the HTTP server loads its registry.
docker run --detach --name "$odoo" --network-alias odoo "${odoo_args[@]}" "$odoo_image" \
    sh -c 'odoo shell --no-http --max-cron-threads=0 -d quote_test --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD" < /mnt/extra-addons/my_3d_quote/tests/seed_rpc.py && exec odoo -d quote_test --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD" --http-interface="$1" --max-cron-threads=0' \
    _ "$http_interface" >/dev/null

# The HTTP round trip stays inside the Odoo container.
docker exec "$odoo" python3 -c '
import time
import xmlrpc.client

with xmlrpc.client.ServerProxy("http://127.0.0.1:8069/xmlrpc/2/common") as proxy:
    for _ in range(60):
        try:
            proxy.version()
            break
        except OSError:
            time.sleep(1)
    else:
        raise SystemExit("Odoo HTTP did not start")
'
docker exec "$odoo" python3 /mnt/extra-addons/my_3d_quote/tests/rpc_scenario.py

if [[ -n $worker_image ]]; then
    worker_storage="$prefix-state"
    docker volume create "$worker_storage" >/dev/null
    docker run --rm --pull=never --network none --user 0:0 \
        --mount "type=volume,source=$worker_storage,target=/persist" \
        "$worker_image" chown 10001:10001 /persist
    # Keep the disposable key in a pipe between the two test containers.
    docker exec "$odoo" cat /tmp/mm010c1-rpc.json |
        docker run --interactive --rm --pull=never --init --network "$network" --read-only \
            --cpus 1 --memory 192m --pids-limit 32 --cap-drop ALL --security-opt no-new-privileges \
            --tmpfs /tmp:uid=10001,gid=10001,mode=0700,size=16m -e PYTHONPATH=/app -e TMPDIR=/persist \
            --mount "type=volume,source=$worker_storage,target=/persist" \
            --mount "type=bind,source=$repository/backend/tests,target=/tests,readonly" \
            "$worker_image" python /tests/commercial_delivery_e2e.py
    docker exec -i "$odoo" sh -c 'odoo shell --no-http --max-cron-threads=0 -d quote_test --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD"' <<'PY'
import hashlib

stl = (b"solid timing\nfacet normal 0 0 1\nouter loop\n"
       b"vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid timing\n")
size = 50 * 1024 * 1024
expected_bytes = stl.ljust(size, b" ")
expected_sha256 = hashlib.sha256(expected_bytes).hexdigest()
expected_sha1 = hashlib.sha1(expected_bytes).hexdigest()

receipts = env["my_3d_quote.receipt"].search([("kind", "=", "manufacturing_quote")])
receipt = receipts.filtered(lambda item: item.payload.get("original_filename") == "complete-50-mib.stl")
assert len(receipt) == 1
assert receipt.payload["estimate"]["original_stl"] == {"sha256": expected_sha256, "size_bytes": size}
lead = receipt.binding_id.lead_id
assert lead.type == "opportunity"
verified = env["ir.config_parameter"].sudo().get_param("my_3d_quote.test_50mib_verified")
assert verified == f"{lead.id}:complete-50-mib.stl:{size}:{expected_sha1}", verified
assert not env["ir.attachment"].search_count([
    ("res_model", "=", "crm.lead"), ("res_id", "=", lead.id), ("name", "=", "complete-50-mib.stl"),
])
print("Verified 50 MiB automation consumption (exact bytes, SHA-256, filename) and no attachment recreation after replay.")
PY
fi
