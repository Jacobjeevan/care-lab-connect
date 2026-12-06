# Standalone deployment

Run one Lab Connect installation per CARE deployment and laboratory facility. Each installation has a separate secret, database, operator accounts, gateway identities and approved mappings. The data boundary is the existing CARE API. Install the web app and worker on the server and the native gateway on the laboratory network.

```mermaid
flowchart LR
  A[Analyzer] <-->|MLLP or serial| G[Lab gateway]
  G <-->|Outbound HTTPS| L[Lab Connect API]
  T[Lab technician] -->|Local session| L
  L <--> D[(Lab Connect PostgreSQL)]
  W[Lab Connect worker] <--> D
  L <-->|Scoped HTTPS reads| C[Stock CARE API]
  W <-->|Orders and preliminary results| C
  R[Clinical reviewer] --> U[CARE frontend]
  U --> C
```

## Provision CARE

1. Create an active CARE service account with a strong password under a person authorized to provision service accounts. Give it facility-organization membership covering the lab’s orders or encounter locations. Read the order’s actual organization and location if CARE denies access.
2. The integration needs `can_read_service_request`, `can_read_specimen`, `can_read_activity_definition`, `can_read_observation_definition`, `can_read_diagnostic_report`, `can_write_diagnostic_report` and `can_view_clinical_data`. The demo seed records the precise grants it uses. Never give the integration account administrator privileges to resolve a scope error. [Synthetic provisioning](../tests/standalone_acceptance/seed.py)
3. Configure `CARE_LOCATION_IDS` with the UUIDs of the laboratory order locations. Explicit `CARE_ENCOUNTER_IDS` are also supported. CARE’s service-request list requires an authorized location or encounter. Orders outside the configured discovery scope cannot be assumed absent from CARE.
4. Set a stable identifier for this CARE deployment in `LABCONNECT_TENANT` and the external facility UUID in `LABCONNECT_FACILITY_ID`. The optional `LABCONNECT_FACILITY_NAME` appears in the console header. Set `CARE_API_URL` to the CARE origin and `CARE_WEB_URL` to the staff web origin. The connector authenticates with the stock JWT login and refresh routes. The production settings of the pinned CARE release accept a bearer JWT. The opaque key available in some CARE configurations does not authenticate those production routes. [CARE authentication](https://github.com/ohcnetwork/care/blob/cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0/config/settings/production.py)
5. Use distinct HTTPS hostnames for CARE and Lab Connect. The machine credential stays on the server. A link to an order or report opens CARE and uses the staff member’s CARE session. The connector requests preliminary reports only. CARE's stock write grant is broader than that application policy.

## Install the service

Use the included production Compose definition on a host with Docker, or run the same image in your container platform. The image contains the compiled standalone console, supported profiles and server code. The stack creates a PostgreSQL database for Lab Connect, runs its migrations, then starts a Gunicorn web process and a separate durable-queue worker. The lab gateway uses HTTPS at `/api/labconnect/v1/edge/`.

```sh
cd /path/to/care-lab-connect
install -m 600 deploy/standalone/env.example /private/path/labconnect.env
export LABCONNECT_ENV_FILE=/private/path/labconnect.env
# Fill in the actual facility UUID, organization, origins, machine credential
# and independent random Django and PostgreSQL secrets in this file.
docker compose --env-file "$LABCONNECT_ENV_FILE" -f deploy/standalone/compose.yaml up --build -d
docker compose --env-file "$LABCONNECT_ENV_FILE" -f deploy/standalone/compose.yaml exec web \
  labconnect-server labconnect_operator supervisor --roles read review approve manage
```

The operator command prompts for a password. Grant the roles each person needs. Supply just one password on standard input with `--password-stdin` for noninteractive provisioning. Configure a TLS reverse proxy to the loopback web listener on port 8000. The proxy must replace any incoming forwarded-protocol header before setting its own. `LABCONNECT_ALLOWED_HOSTS` and `LABCONNECT_TRUSTED_ORIGINS` must match the public hostname and HTTPS origin. The service uses host-only secure session and CSRF cookies. Serve the login form, static assets and API from the same origin.

For a private CARE CA, mount its PEM certificate in the web and worker containers and set `CARE_CA_BUNDLE` to that path. Supply the CARE password through `CARE_SERVICE_PASSWORD_FILE` on a readable restricted mount, or use the credential in the private environment file. Rotate that credential in CARE and restart the web and worker after updating the deployment secret. Restrict access to the database and protect its volume and backups.

## Use the Python wheel

The production image includes the compiled console. For a Python-managed installation, use Python 3.13, install the release wheel and its [locked dependencies](../deploy/standalone/requirements.lock), copy `frontend/dist-standalone/` from the release archive to a readable static directory and set `LABCONNECT_UI_DIR` to its absolute path. Supply the same environment used by the containers. Run `labconnect-server migrate`, provision the local operator, and supervise both `gunicorn lc_server.wsgi:application` and `labconnect-server labconnect_worker`. Terminate HTTPS at the application’s dedicated hostname.

## Order freshness and result recovery

Lab Connect owns transport identities, assignments, mappings, raw receipts, operator actions and links to CARE external UUIDs in its database. CARE owns orders, specimens and clinical reports. A scan or first push checks current eligible work. A missing CARE connection causes the gateway to withhold new work while it continues buffering results. An exact accession match is followed by a facility-bound service-request and specimen check. Ambiguity requires review.

Stock CARE supplies current state over HTTP. The connector compares the service request’s `modified_date` to detect an intervening order revision, including a hold followed by reactivation. The stock specimen snapshot has no equivalent revision identifier. A specimen that becomes ineligible and then returns to its previous state between reads can be indistinguishable from an unchanged specimen. An order can also change after its last eligibility check and before transmission. Lab Connect cannot lock CARE across this interval. After possible instrument presentation, use reconciliation before authorizing a rerun.

Each clinical write is recorded locally before submission. The worker sends one analyte per request, records an opaque correlation reference and reads the report back. CARE accepts preliminary reports and computes interpretations from its definitions. It does not supply an HTTP idempotency key for new observations. If a response is lost and readback cannot establish the outcome, the worker holds the item for review. Repeating create-by-definition could create another observation. A signed report or conflicting manual value goes to the laboratory amendment workflow. Stock CARE cannot provide a cross-system transaction with concurrent human release.

## Operate and upgrade

Back up Lab Connect with PostgreSQL `pg_dump -Fc`, protect the credential store separately, and retain the gateway bbolt state as described in the [edge guide](edge-agent.md). Restore Lab Connect into a new empty database. Before reopening dispatch, reconcile its restored write intents and uncertain deliveries against the actual CARE reports and instrument logs. Restore the CARE database through its own operating procedure. [Backup and log verification](standalone-recovery.md)

To upgrade, pause dispatch, back up the local database, deploy the same release to the web app and worker, run `labconnect-server migrate` and confirm `/health/` and the facility dashboard. An embedded deployment requires a planned cutover. Pause the old gateway, reconcile outstanding receipts and uncertain sends there, keep its ledger for audit, commission new gateway identities and approve mappings in the independent installation. Scope each instrument to one active deployment during cutover.

Hardware qualification remains per exact instrument model, firmware, host mode and direction. [Bench sign-off](bench-signoff.md)
