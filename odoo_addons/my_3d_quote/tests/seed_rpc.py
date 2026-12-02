"""Executed by Odoo shell in the disposable RPC test database."""

from datetime import datetime, timedelta
import json
import os

from odoo.addons.my_3d_quote.tests.fixtures import destination


installation = destination(env, "Concurrency")
user = installation.integration_user_id
unmatched_stage = env["crm.stage"].create({
    "name": "Unmatched automation stage",
    "team_id": installation.team_id.id,
    "sequence": 9999,
})
# The active rule enables the native CRM recompute wrapper. The stage does not
# match the synthetic requests, and the rule has no action or network effect.
env["base.automation"].create({
    "name": "Synthetic CRM stage automation",
    "model_id": env["ir.model"]._get("crm.lead").id,
    "trigger": "on_stage_set",
    "trg_field_ref": unmatched_stage.id,
    "filter_domain": repr([("stage_id", "=", unmatched_stage.id)]),
})
key = env["res.users.apikeys"].with_user(user).sudo()._generate(
    None, "Disposable test key", datetime.now() + timedelta(days=1),
)
with os.fdopen(os.open("/tmp/mm010c1-rpc.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as config:
    json.dump({"login": user.login, "uid": user.id, "key": key, "installation": installation.external_reference}, config)
env.cr.commit()
