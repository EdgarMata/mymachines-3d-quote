import uuid


def destination(env, name):
    from odoo import Command

    company = env["res.company"].create({"name": name})
    team = env["crm.team"].create({
        "name": f"{name} Printing", "company_id": company.id, "use_leads": True, "use_opportunities": True,
    })
    user = env["res.users"].with_context(no_reset_password=True).create({
        "name": f"{name} API", "login": f"{name.lower()}@example.test",
        "company_id": company.id, "company_ids": [Command.set(company.ids)],
        "groups_id": [Command.set([
            env.ref("base.group_portal").id,
            env.ref("my_3d_quote.group_integration").id,
        ])],
    })
    installation = env["my_3d_quote.installation"].create({
        "name": name, "company_id": company.id, "team_id": team.id, "integration_user_id": user.id,
    })
    return installation


def request(installation, kind="email_estimate", estimate=None):
    value = {
        "schema_version": 1,
        "installation_reference": installation,
        "estimate_reference": estimate or uuid.uuid4().hex,
        "request_reference": uuid.uuid4().hex,
        "kind": kind,
        "contact": {
            "email": "Synthetic@Example.test",
            "full_name": "Synthetic Tester",
            "privacy_acknowledged": True,
            "privacy_notice_version": "test-notice",
            "privacy_recorded_at": 1760000000,
            "marketing_consent": False,
        },
        "estimate": {
            "material": "PLA", "quality": "standard", "machine_id": "test_machine",
            "quantity": 2, "dimensions_mm": {"x": 20, "y": 30, "z": 4},
            "rotation_degrees": {"x": -90, "y": 0, "z": 0},
            "print_time_seconds": 280, "filament_g": 6, "filament_mm": 180, "price": 13.50, "currency": "EUR",
            "configuration_revision": "a" * 32,
            "original_stl": {"sha256": "b" * 64, "size_bytes": 684},
            "provenance": {
                "application": {"version": "0.3.0", "source_sha256": "c" * 64},
                "slicer": {"name": "OrcaSlicer", "build": {"version": "2.4.2", "architecture": "amd64"}},
                "technical_configuration_sha256": "d" * 64,
                "profiles_sha256": {"printer": "e" * 64, "process": "f" * 64, "filament": "0" * 64},
            },
        },
    }
    if kind == "manufacturing_quote":
        value["contact"].update(company="Synthetic Workshop", phone="+351 000 000 000",
                                additional_requirements="<script>Plain text</script>")
        value["manufacturing_file_reference"] = value["request_reference"]
        value["original_filename"] = "box.stl"
    return value
