# CARE Lab Connect

Lab Connect is a standalone laboratory instrument service. It runs its own Care UI console, web API, worker and PostgreSQL database. A dedicated, facility-scoped CARE service account reads orders and sends preliminary results through stock CARE HTTP APIs. The laboratory keeps its ordinary CARE installation, barcode labels and clinical review workflow.

| Reference instrument | Transport | Workflows |
| --- | --- | --- |
| OHC Reference CBC, sim-1.0 | Synthetic HL7 2.5.1 subset over MLLP/TCP | Scan a tube for its ordered assays, push an order, receive results |
| OHC Reference Chemistry, sim-1.0 | Synthetic ASTM-style frames over 9600 8N1 serial | Receive results |

## Connect an existing CARE site

Install Lab Connect on its own host or container platform, provision a CARE service account in the laboratory’s organization, and configure the CARE API URL, facility UUID and laboratory order locations. Give technicians local Lab Connect accounts. They sign in to the console to commission devices, approve mappings, monitor the worklist and resolve exceptions. Clinical staff review and release reports in CARE with their own accounts. [Standalone installation and permissions](docs/standalone.md) · [Operator walkthrough](docs/frontend.md)

## Try the synthetic lab

On Linux x86-64 with Docker Compose, Python 3.13, uv, Node 24, Make, Git, Chromium, FFmpeg and OpenSSL:

```sh
make verify
```

The synthetic lab starts two independent applications. Lab Connect opens at `http://127.0.0.1:3000`. Stock CARE opens at `http://localhost:3001`. Lab Connect’s synthetic operator credentials are in `.standalone-demo/operator.json`. The separate synthetic CARE reviewer credentials are in `.standalone-demo/care-actor.json`. The private state directory is excluded from Git and container builds.

| Command | What it does |
| --- | --- |
| `make setup` | Install the standalone Python runtime, compile the console and migrate its dedicated local database |
| `make demo` | Provision the synthetic stock CARE site, start both apps, and exercise the analyzer and browser workflows |
| `make interactive` | Open a live bench. Enter `scan`, `push` or `chemistry` to run a fresh tube |
| `make test` | Set up the standalone app, build the native agent and run the software tests |
| `make acceptance` | Run the wire and browser journeys against the prepared synthetic lab |
| `make stop` / `make teardown` | Stop this synthetic deployment or remove its dedicated demo volumes and credentials |

## Implementation

| Component | Source |
| --- | --- |
| Application, permissions, migrations and delivery ledger | [Standalone app](standalone) · [Server settings](lc_server) |
| Stock CARE HTTP connector and clinical reconciliation | [CARE client](standalone/care_api.py) · [Worker](standalone/clinical_results.py) |
| Operator console | [Care UI frontend](frontend) |
| Local transport and custody | [Go edge agent](agent) · [Native installers](deploy/agent) |
| Interface definitions and model-specific evidence | [Standalone OpenAPI](contracts/standalone-openapi-v1.json) · [Profiles](profiles) · [Independent simulators](simulators) |
| Production containers and synthetic acceptance | [Deployment](deploy/standalone) · [Live tests](tests/standalone_acceptance) |

[Walkthrough video](evidence/standalone-walkthrough.mp4) · [Verification](docs/verification.md) · [API contract](docs/standalone-contract.md) · [Profile author guide](docs/profiles.md) · [Physical qualification form](docs/bench-signoff.md)

The previous embedded CARE plugin is available for existing installations through `make -f deploy/legacy.mk`. Its registration, tables and event journal belong only to that deployment. [Legacy installation](docs/install.md)
