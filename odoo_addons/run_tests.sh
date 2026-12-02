#!/usr/bin/env bash
# Run only against new disposable containers with no published ports or external route.
set -euo pipefail

addons=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
prefix="my-3d-quote-test-$$-${RANDOM}"
network="$prefix"
postgres="$prefix-pg"
odoo="$prefix-odoo"
init="$prefix-init"
password=$(python3 -c 'import secrets; print(secrets.token_hex(24))')

# The caller pulls/approves these images before running this harness.
docker image inspect odoo:18.0 postgres:16 >/dev/null
docker network create --internal "$network" >/dev/null
cleanup() {
    docker stop -t 5 "$init" "$odoo" "$postgres" >/dev/null 2>&1 || true
    docker network rm "$network" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker run --detach --rm --pull=never --name "$postgres" --network "$network" \
    --network-alias db --tmpfs /var/lib/postgresql/data -e POSTGRES_USER=odoo \
    -e "POSTGRES_PASSWORD=$password" postgres:16 >/dev/null

odoo_args=(--rm --pull=never --network "$network" -e HOST=db -e USER=odoo -e "PASSWORD=$password"
    --mount "type=bind,source=$addons,target=/mnt/extra-addons,readonly")
docker run --name "$init" "${odoo_args[@]}" odoo:18.0 odoo -d quote_test -i my_3d_quote --without-demo=all \
    --test-enable --test-tags /my_3d_quote --stop-after-init --http-interface=127.0.0.1 --max-cron-threads=0
docker run --detach --name "$odoo" "${odoo_args[@]}" odoo:18.0 odoo -d quote_test \
    --http-interface=127.0.0.1 --max-cron-threads=0 >/dev/null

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
# The entrypoint resolves database settings for the server; shell uses explicit
# flags through the local container environment.
docker exec -i "$odoo" sh -c 'odoo shell --no-http -d quote_test --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD"' \
    < "$addons/my_3d_quote/tests/seed_rpc.py"
docker exec "$odoo" python3 /mnt/extra-addons/my_3d_quote/tests/rpc_scenario.py
