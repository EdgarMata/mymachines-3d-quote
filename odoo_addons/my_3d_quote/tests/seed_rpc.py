"""Executed by Odoo shell in the disposable RPC test database."""

from datetime import datetime, timedelta
import hashlib
import json
import os

from odoo import Command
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
crm_model = env["ir.model"]._get("crm.lead")
env["base.automation"].create({
    "name": "Synthetic attachment timing observer",
    "model_id": crm_model.id,
    "trigger": "on_create_or_write",
    "filter_domain": repr([("type", "=", "opportunity"), ("email_from", "=", "attachment-timing@example.test")]),
    "action_server_ids": [Command.create({
        "name": "Verify STL is linked when CRM automation runs",
        "model_id": crm_model.id,
        "state": "code",
        "code": """
for lead in records:
    attachment = env['ir.attachment'].search([
        ('res_model', '=', 'crm.lead'), ('res_id', '=', lead.id), ('name', '=', 'timing.stl'),
    ])
    if len(attachment) != 1 or attachment.raw != b'solid timing\\nendsolid timing\\n':
        raise UserError('Expected the verified STL at CRM automation time.')
""",
    })],
})
stl = (b"solid timing\nfacet normal 0 0 1\nouter loop\n"
       b"vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid timing\n")
size = 50 * 1024 * 1024
stl_checksum = hashlib.sha1(stl.ljust(size, b" ")).hexdigest()
env["base.automation"].create({
    "name": "Synthetic 50 MiB attachment consumer",
    "model_id": crm_model.id,
    "trigger": "on_create_or_write",
    "filter_domain": repr([("type", "=", "opportunity"), ("name", "ilike", "[ffffffff]"),
                           ("team_id", "=", installation.team_id.id)]),
    "action_server_ids": [Command.create({
        "name": "Verify and remove the synthetic full-size STL",
        "model_id": crm_model.id,
        "state": "code",
        "code": f"""
expected_raw = {stl!r}.ljust({size}, b" ")
for lead in records:
    attachment = env['ir.attachment'].search([
        ('res_model', '=', 'crm.lead'), ('res_id', '=', lead.id), ('name', '=', 'complete-50-mib.stl'),
    ])
    if (len(attachment) != 1 or attachment.name != 'complete-50-mib.stl'
            or attachment.file_size != {size} or attachment.checksum != {stl_checksum!r}
            or attachment.raw != expected_raw):
        raise UserError('Expected the complete, verified 50 MiB STL at CRM automation time.')
    env['ir.config_parameter'].sudo().set_param(
        'my_3d_quote.test_50mib_verified',
        f'{{lead.id}}:{{attachment.name}}:{{attachment.file_size}}:{{attachment.checksum}}',
    )
    attachment.unlink()
""",
    })],
})
server = env["ir.mail_server"].create({
    "name": "Synthetic mail sink", "smtp_host": "127.0.0.1", "smtp_port": 9,
    "from_filter": "example.test",
})
installation.write({
    "email_enabled": True, "email_server_id": server.id, "email_sender": "quotes@example.test",
    "email_reply_to": "contact@example.test", "email_internal_recipient": "team@example.test",
    "email_customer_allowlist": "customer@example.test",
})
key = env["res.users.apikeys"].with_user(user).sudo()._generate(
    None, "Disposable test key", datetime.now() + timedelta(days=1),
)
with os.fdopen(os.open("/tmp/mm010c1-rpc.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as config:
    json.dump({"login": user.login, "uid": user.id, "key": key, "installation": installation.external_reference,
               "email_policy": installation.email_policy_reference}, config)
env.registry.signal_changes()
env.cr.commit()
