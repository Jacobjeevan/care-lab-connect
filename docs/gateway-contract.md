# Embedded gateway and operator contract

The independent service uses the [standalone API contract](standalone-contract.md). This page describes the earlier embedded deployment.

CARE loads the installed `labconnect` Django application through `ADDITIONAL_PLUGS`. In backend commit `cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0`, `plugs/manager.py` registers the app, `config/settings/base.py` includes it in Django and `config/urls.py` mounts the plugin's URLconf under `/api/labconnect/`. The v1 endpoint paths and payloads are in the OpenAPI document in `contracts/`. Install the plugin package into the same environment as CARE and its Celery worker. Register `labconnect.reconcile` with Celery beat. See the pinned synthetic deployment settings for an example.

## Identity and permissions

Each deployment sets a stable `LABCONNECT_TENANT` identifier. The authenticated gateway lookup includes that tenant. A gateway belongs to exactly one CARE facility. One local port/binding belongs to a single profiled instrument. Facility staff create a ten-minute enrollment credential. Enrolling consumes that credential and returns a high-entropy bearer token once. The database retains SHA-256 digests. Rotate issues a new enrollment credential and invalidates the current bearer immediately. Revoke invalidates either credential. An enrolled gateway sends requests only to its configured server using verified TLS.

The operator API checks CARE's active user and facility role on every action. Facility administrators manage enrollment and connections. Approvers need CARE's root observation-definition writing permission. Root facility diagnostic-report readers can see the dashboard. Root facility diagnostic-report writers handle test runs and reconciliation. Clinical posting independently rechecks the activating user's order and specimen permissions. The raw-receipt endpoint requires the approver role, adds an audit entry and returns a non-cacheable response. Sensitive evidence stays in restricted clinical storage.

The app registers its models in CARE's generic model-diff logger exclusion list. The core logger can otherwise emit full record values on deletion. Lab Connect retains its own action ledger and restricted evidence for these models. Clinical resources continue through CARE's existing clinical audit settings. Ordinary gateway and HTTP access logs omit exchange bodies.

## Exchanges

The gateway sends JSON over its outbound connection. The v1 path fixes the contract revision. Supplying an unsupported explicit version or unexpected top-level fields yields HTTP 400. A profile ID includes its revision. An unknown profile prevents activation. Each device in the configuration carries its profile's `gateway` block (`handler` and model `options`); the gateway serves a device only when it has that handler and knows every option. Every wire envelope carries base64 of exact bytes including its local framing. Receipt integrity checks SHA-256 of the decoded bytes. A reuse of a device-scoped edge ID must carry the same byte hash, profile, original capture instant and transport metadata. A changed envelope gets HTTP 409. The original custody ID can be read through receipt status after a retry. Processing is asynchronous and recoverable from the pending row even after a failed Celery notification. Controls, replays and unresolved clinical cases retain separate statuses.

The application verifies source assay codes against the profile revision and the exact facility observation definition. The source coding namespace is `urn:ohc:lab-connect:<profile-id>`. Its specimen, method and reported unit must match the approval. The selected core definition supplies its own clinical coding and unit. Every work revision freezes its mappings. Commissioning links the scanned barcode to a real test receipt from the same connection. Simulated activation requires the synthetic environment. Physical activation requires bench evidence in the reviewed profile and a completed facility sign-off. The two shipped reference profiles support simulated activation.

| Stored state | Evidence |
|---|---|
| available | Eligible current CARE order and collected specimen |
| claimed | Push envelope staged under a renewable-by-reclaim 30-second first-send lease |
| transmitting | Server authorized an individual transmission and recorded its exact bytes |
| sent | Edge completed the worklist response write |
| acknowledged | Positive application ACK with the native order/version identifier |
| unknown | An authorized send has no definitive outcome |
| rejected | Correlated negative instrument response |
| canceled | Authority withdrawn before possible presentation |
| reconciliation | Authority changed after possible presentation |
| reconciled | Authorized reviewer recorded the physical outcome and reason |
| completed | Clinical reconciliation linked the ordered results |

A push claim that times out before confirm can be leased again. A confirmed send cannot be reclaimed. A lost confirmation response, lost instrument ACK or late amendment requires review. The server retains the earlier attempt across revisions. A correlated late ACK closes that attempt only. The gateway cannot retry the clinical procedure automatically. A reviewer may explicitly authorize a repeat after reconciling or completing the previous run. The server allocates a new work identity with a link to the prior assignment and records the authorizing reason.

An online query rechecks the current specimen, active order and approved work. An unknown tube, revoked order or wrong facility yields the profile's no-work response. A positive authoritative withdrawal returns no-work even if an operator must still reconcile a previously issued version at the bench. When a current eligible query assignment has an uncertain exchange, or the gateway cannot confirm current authority, the native response is unavailable. The original push attempt retains its transport mode and late ACK independently of the new order revision. A repeated scan returns only eligible work using the same work/version ID. The agent's five-second deadline bounds local exchange and returns the profile's unavailability indication if central freshness cannot be confirmed. Raw transport retransmission and clinical repeats have separate identities.

A temporary HTTP 5xx or broken WAN connection leaves receipts in durable storage. Retry the exact receipt using its stable ID. Treat a replay conflict as an operator case. After any uncertain push outcome send the outcome to the server, then await reconciliation. In the demo the worker checks pending data and reconciles order pages every five seconds.

## Commissioning evidence and downtime

A simulated facility records a received commissioning run on its assigned connection and approves the mappings before enabling simulated operation. The simulator acceptance report records the separate query, push and results exchanges. These are software direction tests. For a physical activation every enabled direction needs a previously bench-qualified profile and a dated facility sign-off submitted by the authenticated approver. Include the exact profile model and firmware, selected host mode, the approver's external CARE UUID, a controlled HTTPS or URN record reference, its SHA-256 digest and a `directions` entry for each enabled direction. Each entry has the observed `role`, maximum measured `max_ms` and signed trace's `trace_sha256`. Report milliseconds for result frame custody, query turnaround and push application acceptance as applicable. The profile bounds each timing. Audit retains the submitted attestation and content addresses. Keep the signed record and associated trace in the laboratory's controlled record store.

An administrator can pause a single connection or the selected profile revision across this facility. `POST profiles/{profile}/pause/` takes `{"paused":true}` and returns the profile and hold state. `paused` in device configuration includes either hold. The dashboard identifies which hold applies. Lifting a profile hold preserves any individual source pause. A new binding to the held profile starts under the same facility hold. Inbound custody continues during a pause. The worker resumes pending records once both holds clear.
