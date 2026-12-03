# Transactional email — MM-010D

The existing private delivery worker uses the same restricted Portal
installation and certificate-verified Odoo XML-RPC transport. A separately
enabled installation profile pins a sender, reply-to, internal mailbox and
explicit Odoo outgoing server. Odoo commits one native `mail.mail` row and
its quote email receipt in the same transaction. The native mail queue owns
SMTP submission. This requires neither worker SMTP credentials nor a separate
production delivery service.

## Message content

| Intent and role | Subject and content |
| --- | --- |
| Estimate customer | **Your 3D Printing Estimate**. Estimate reference, optional name, material, quality, quantity, dimensions, time, price and currency, a non-binding estimate notice and the MyMachines reply address. |
| Manufacturing customer | **Manufacturing Quote Request Received**. Request reference and estimated technical/commercial summary, with an explicit review step and no production approval or scheduling. |
| Manufacturing internal | **New Manufacturing Quote Request**. Request reference, contact, technical summary, review notes and an optional matching CRM record ID, visible to authorized staff through their usual CRM access. |

The template uses inline styles and a single responsive column. English copy,
formatting and the HTML shell are separate from transport. Odoo generates the
plain-text MIME alternative from the escaped HTML. The renderer uses the
allowlisted authoritative request snapshot. It includes no file, download link,
internal costs, tracking pixel, authorization token or marketing subscription.

## States and recovery

New and pre-existing SQLite `email` rows are held for explicit operator
disposition. There is no bulk admission or automatic release when a switch
changes. A reviewed estimate admits its customer message. A reviewed
manufacturing request atomically admits both the customer message and its own
`email_internal` event. Both bind to the original request, frozen payload and
installation policy. Each role has a separate lease, attempts, retry schedule,
receipt and manual review result. Existing Odoo events keep their own lifecycle
and do not have to succeed before email can enter the queue.

The worker reports `accepted_by_odoo` for email events whose SQLite state is
`delivered`. This indicates durable queue acceptance. A previous attempt
always looks up the original role and request
before submitting again. Odoo deduplicates by installation, request and role
and assigns a stable Message-ID. Missing or invalid source data, authorization,
exhausted retry budgets and configuration changes require review. The worker
keeps fixed failure codes and does not print recipients, body, credentials or
remote fault strings.

Odoo exposes the native mail state through the scoped receipt. `outgoing`
means queued. `sent` indicates SMTP submission as recorded by Odoo. Native
`exception` and `cancel` require destination-side inspection. If the Odoo
mail row has been removed, its receipt still prevents a new enqueue and returns
`unknown`. An accepted queue receipt does not prove delivery to an inbox.
SMTP can accept a message and lose the reply. Do not retry ambiguous SMTP
outcomes automatically from SQLite. Compare native queue state and relay
evidence before an authorized retry of the existing Odoo message. Stable
Message-ID helps investigation and does not guarantee exactly-once SMTP.

Pending, retrying and unresolved admitted email events keep their source
request and authoritative metadata beyond ordinary local expiry. Email alone
does not extend the retention of a manufacturing STL. Unadmitted
legacy events retain the original local expiry policy. After queue acceptance,
the Odoo mail queue and ledger own remaining SMTP and retention obligations.
Coordinate destination cleanup, receipts and privacy retention before activation.

## Scoped Odoo SMTP diagnostics

The native Odoo 18 SMTP sender formats the raw SMTP exception into an
`ir.mail_server` log record. The `mail.mail` sender logs the same failure
with its exception chain, then writes the native queue failure state.
The queue wrapper can also log an exception that escapes sending.

Addon version `18.0.2.0.1` identifies quote mail from the durable email
receipt's `mail_id` association. The native `mail.mail.send()` extension
scopes the logger filter to each associated message, including the
asynchronous queue and connection setup. The scope is local to the current
execution context and derives ownership from the receipt, independent of
Odoo request context flags. A process-level filter passes through ordinary
records and filters native mail, SMTP and SQL records during a protected
send. Each quote message gets its own SMTP session, so a mixed batch may
use additional connections.

The addon logs the local queue ID, a send outcome, a fixed failure category
and a validated numeric SMTP status when available from a typed exception.
An `interrupted` outcome means an exception escaped native sending. Read
the native queue state before deciding how to handle the message. SMTP
exception chains, recipient addresses and raw relay replies are excluded
from the affected Odoo log paths. Native queue failure fields and receipt
lookup continue to work. A stored failure reason can contain relay details
and requires restricted access and retention controls. Custom mail
overrides, tracing and logs outside the scoped native sender require
separate review.

The privacy scenario exercises mixed and concurrent queues through Odoo's
native sender and a loopback SMTP receiver. The standard addon CI harness
includes it.
For focused local execution, run `odoo_addons/run_tests.sh --mail-privacy-only`
against a disposable Odoo image. Set `ODOO_TEST_IMAGE` to an already available
official image digest to check a specific Odoo build.

## Private configuration and admission

1. Upgrade both the SQLite-reading application and delivery worker so all
   processes honor admitted email retention. Upgrade the Odoo addon to
   `18.0.2.0.1` in a separately approved installation window. If both SQLite
   readers already run MM-010D, this privacy update only requires upgrading
   the Odoo addon and checking the disabled mail profile and CRM receipts.
2. In the administrator-only installation form, configure a sender and
   reply-to mailbox, one internal recipient, the exact approved customer
   mailboxes, an explicit outgoing server with a matching non-empty From
   filter, and an installation hourly limit. Review that company's server
   and relay policies, mail overrides, automated actions, logging and
   bounce behaviour in an isolated copy using a controlled sink before
   approving the profile. A server selected on a profile must be assigned
   to that company for this purpose. Keep SMTP debug, RPC payload tracing
   and SQL payload tracing off.
3. Enable the installation's mail profile and set the private worker
   `COMMERCIAL_EMAIL_POLICY_REFERENCE` to its displayed policy fingerprint.
   Use the existing worker-only Odoo secret and dedicated verified HTTPS
   route. Keep `COMMERCIAL_EMAIL_ENABLED=false` until explicitly approved.
   The worker's existing timeout, lease, retry and backoff limits apply to
   each role. Company policies and SMTP credentials remain in Odoo. A
   future protected settings panel can manage these typed settings.
4. Review held event IDs and authorization evidence privately before admitting
   a specific event. A legacy preview entry does not authorize later email.
   Keep the existing production synthetic events held, or explicitly
   suppress those exact events after operator approval. Exercise initial
   sending only with a newly approved synthetic request and authorized
   capture inbox. Do not change event IDs, payloads or destination bindings.

Run the following commands with the approved private worker overlay:

```text
python -m app.commercial_worker email-held
python -m app.commercial_worker email-suppress EVENT_ID
python -m app.commercial_worker email-admit EVENT_ID
python -m app.commercial_worker email-status
python -m app.commercial_worker email-review
python -m app.commercial_worker email-replay EVENT_ID email
python -m app.commercial_worker email-replay EVENT_ID email_internal
```

Suppress and admit are mutually exclusive for a held event. When reviewing an
admitted failure, reconcile with Odoo before restarting delivery. Keep policy
and destination stable for a replay and stop on a policy or identity conflict.
Inspect SMTP exceptions in Odoo's mail queue. Quiesce admissions and review
unresolved events before rotating the mail policy.

The Portal account gets no direct mail or CRM data permissions. Roles and
subjects are fixed, input headers are strict single mailboxes, internal
recipients come from administrator settings, and customer delivery requires an
exact mailbox on the private allowlist. Odoo caps new queue acceptance per
installation and per contact over a sliding hour. That allowlist and explicit
admission are for controlled private operation. A submitted address neither
verifies the mailbox owner nor authorizes marketing. Before any public intake,
approve privacy notices, consent, mailbox verification, rate controls and
abuse response separately. Forms, analytics, marketing and email delivery
remain disabled in the default production deployment.

### Relay verification before activation

The addon filters Odoo logs. The relay, its queue and its monitoring or log
forwarders have their own rules. Obtain approval for a controlled inbox,
sender profile and relay test. Examine the effective relay logs for one
accepted message and one deliberately rejected synthetic message, including
forwarded copies. Check for sender or recipient addresses, customer or body
markers, authentication values and raw provider replies. Verify redaction
or restricted handling under the agreed privacy policy, access controls and
retention. Separately verify envelope routing and bounce handling. Keep
activation paused until those checks pass. Use the existing receipt and queue
record before considering any retry after an ambiguous SMTP outcome.
