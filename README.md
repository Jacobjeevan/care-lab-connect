# CARE Lab Connect

Lab Connect brings instrument worklists and preliminary results into a CARE facility. A technician can scan a CARE-labelled tube on the reference CBC analyzer, send an order from CARE to that analyzer, or receive results from the serial chemistry analyzer. CARE staff review the preliminary report and control release.

| Reference profile | Transport | Implemented directions |
| --- | --- | --- |
| OHC Reference CBC, sim-1.0 | HL7 2.5.1 synthetic subset over MLLP/TCP | Barcode query, pushed order, inbound result |
| OHC Reference Chemistry, sim-1.0 | Synthetic ASTM-style frames over 9600 8N1 serial | Inbound result |

## Run the synthetic lab

Use an isolated Linux x86-64 development machine with Bash, Git, Make, uv, Python 3.13, Docker with Compose v2, Node 24, Chromium, FFmpeg, OpenSSL and the native libraries required by CARE's WeasyPrint. Setup fetches the pinned sources, builds the CARE frontend and installs Go 1.25.5 when needed. The default upstream directory is adjacent to this checkout. Set `LC_UPSTREAM` to choose a different directory.

```sh
make verify
```

This runs setup, migrations, backend and frontend checks, wire tests, the race-enabled Go suite, artifact builds, live acceptance and the real CARE browser journey. The local frontend on port 3000 presents the seeded facility. Sign in with the synthetic account in `.demo/operator.json`. The CARE backend listens on loopback port 9000. The project reserves additional loopback ports 9015, 55439 and 56389.

| Command | Result |
| --- | --- |
| `make setup` | Fetch the pinned software and provision the isolated databases |
| `make seed` | Create a synthetic facility, place orders through CARE, collect and label tubes |
| `make test` | Run software checks and produce the check report |
| `make acceptance` | Exercise clinical, wire, operator and recovery workflows |
| `make interactive` | Keep a live reference bench at the prompt. Enter `scan`, `push` or `chemistry` to run another tube |
| `python3 -m tests.acceptance.playback` | Replay the recorded synthetic interaction sequence |
| `make stop` / `make teardown` | Stop the demo or remove its dedicated database volume and private state |

## How work reaches the analyzer

The CARE plugin derives assignments from the collected specimen and actual service request. Before a query reply or first push, it checks current eligibility and the facility’s approved mappings. The gateway stages exchanges locally and reports what happened on the wire. A separate worker maps durable receipts into preliminary CARE reports. During a WAN outage the gateway can accept results and returns the profile’s unavailable response to new queries.

## Repository

| Component | Location |
| --- | --- |
| Django plugin, migrations, clinical reconciliation and wire interpretation | [labconnect](labconnect) |
| CARE facility UI built with the OHC Care UI registry | [frontend](frontend) · [operator walkthrough](docs/frontend.md) |
| Go gateway, installers and service configuration | [agent](agent) · [native deployment](deploy/agent) |
| OHC-owned reference contracts and qualification vectors | [OpenAPI](contracts/openapi-v1.json) · [profiles](profiles) · [wire vectors](tests/protocol/vectors) |
| Independent analyzers and acceptance harness | [simulators](simulators) · [live tests](tests/acceptance) |

[Verification and limitations](docs/verification.md) · [Demo walkthrough](docs/demo.md) · [Installation](docs/install.md) · [Profile author guide](docs/profiles.md) · [Recovery](docs/operations.md) · [Bench sign-off](docs/bench-signoff.md)
