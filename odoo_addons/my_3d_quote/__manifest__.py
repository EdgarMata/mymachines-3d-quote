{
    "name": "My-Instant 3D Quote",
    "version": "18.0.2.1.0",
    "summary": "Receive authoritative 3D printing requests in CRM",
    "author": "MyMachines",
    "license": "AGPL-3",
    "depends": ["crm", "mail", "utm"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "views/integration_views.xml",
    ],
    "post_load": "install_mail_log_filter",
    "installable": True,
}
