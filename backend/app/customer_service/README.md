# Customer Service

This module uses the host owner session, CSRF checks, tenant/store scope, PostgreSQL,
and encrypted merchant model configuration. It does not read administrator model
keys or platform cookies.

## Current Delivery

All conversations in this release are `mock_only`. The three platform labels are
Douyin Life Service, Meituan restaurant in-store, and Taobao Shangou in-store.
No customer message is received from or sent to these platforms. Callback routes
return `503` and the pending adapters raise `PlatformUnavailable`.

The merchant can add simulated incoming messages, automatically generate a reply
using the configured `customer_service` model, take over manually, and maintain or
delete customer memory. Conversations, notes, store knowledge, messages, event
deduplication, and reply reservations persist in the host database.

## Model Calls

Saving settings makes no model call. Sending a simulated message with
`generate_reply: true` or selecting AI reply can call the current merchant model.
If it is unconfigured, the customer message stays pending. Complaint, refund,
allergy, safety, and manual-service requests use a handoff rule without a model
call.

Reply generation reserves a job before calling the model. It releases database
locks during network requests, then checks conversation, knowledge, and model
revisions before recording the answer. Expired in-flight requests become unknown
and do not submit another paid request automatically. A changed conversation
discards the old answer. Manual replies stop automatic replies until resumed.

## Future Official Platform Integration

Implement each adapter against verified official documentation and granted
message permissions: merchant authorization and refresh, callback signature and
replay verification, event normalization, account-to-store binding, idempotent
outbound delivery, receipts, retries, and rate limits. Route official inbound
callbacks through platform verification before binding a stored merchant account;
browser owner authentication is only for the current fail-closed placeholder.

Do not enable live delivery by renaming the mode or returning a success result
from a placeholder. Add integration tests against the official sandbox before
marking an adapter ready.
