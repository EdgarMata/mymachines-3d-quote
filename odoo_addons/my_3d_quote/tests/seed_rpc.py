"""Executed by Odoo shell in the disposable RPC test database."""

from datetime import datetime, timedelta
import json
import os

from odoo.addons.my_3d_quote.tests.fixtures import destination


installation = destination(env, "Concurrency")
user = installation.integration_user_id
key = env["res.users.apikeys"].with_user(user).sudo()._generate(
    None, "Disposable test key", datetime.now() + timedelta(days=1),
)
with os.fdopen(os.open("/tmp/mm010c1-rpc.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as config:
    json.dump({"login": user.login, "uid": user.id, "key": key, "installation": installation.external_reference}, config)
env.cr.commit()
