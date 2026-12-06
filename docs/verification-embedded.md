# Embedded release verification

The release was verified on 5 December 2026 (India Standard Time) on an isolated Debian 13 x86-64 lab. Every patient, tube and instrument in the run was synthetic. The primary release boundary includes CARE, PostgreSQL, Redis, a CARE Celery worker, the installed Go process, analyzer sockets and the CARE browser route.

## Reproduce

The final run removed this checkout’s Compose volume, gateway state and synthetic credentials with `make teardown`, used a fresh Python virtual environment, then ran `make verify`. Setup installed frontend dependencies from both npm locks and rebuilt both applications. The two pinned upstream source checkouts and download/build caches were reused. `make acceptance` exercises the live workflows independently after setup. `make interactive` leaves the agent and simulators running for another scan, push or chemistry sample.

The setup inspects real CARE registration and includes the plugin in web, worker and test settings. The isolated terminology endpoint evaluates finite synthetic ValueSets. The live flows place actual service requests and create specimens through CARE HTTP, verify native wire outcomes and read the resulting clinical report through CARE. The stock CARE unit tests use their own upstream fixtures. [Synthetic seed](../tests/acceptance/seed.py) · [Transport harness](../tests/acceptance/transport.py) · [Pinned source trace](clinical-integration-embedded.md)

| Pinned component | Tested version |
| --- | --- |
| CARE backend | `cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0` |
| CARE frontend | `ce84840af1d125808d0f202285c530648d00da0b` |
| Plugin template inspected | `bef536c65ad0cfd080ef61f44b8ac70a62feddcd` |
| Runtime | Python 3.13.5, Django 6.0, Celery 5.6.0, PostgreSQL 17.12, Redis 8.12.0 |
| Build and browser | Go 1.25.5, Node v24.22.3, npm 11.19.1, uv 0.13.9, Chromium 156.0.8078.79 |
| Checks | Ruff 0.14.14, mypy 1.19.1, Go race detector, pinned ESLint, TypeScript, Prettier and Playwright |

CPU quota was four cores and the memory limit was 16 GiB. PostgreSQL and Redis ran in digest-pinned containers. Gunicorn used two web processes with three threads each. A solo Celery worker with beat reconciled persisted receipts. The Go gateway connected over verified loopback TLS, with an interruptible forwarding relay for outage tests. The CBC used separate loopback TCP connections for inbound and pushed messages. Chemistry traversed an actual OS pseudoterminal configured as a serial port. [Environment](../evidence/environment.json) · [Database image pins](../deploy/compose.yaml)

## Clean-run checks

| Check | Outcome |
| --- | --- |
| python-format | PASS  |
| python-lint | PASS  |
| python-types | PASS  |
| care-registration | PASS  |
| migrations | PASS  |
| migration-drift | PASS  |
| schema | PASS Verified 30 registered paths and versioned schema |
| protocol | PASS Ran 10 tests in 0.015s |
| care-tests | PASS Ran 98 tests in 15.178s |
| go-format | PASS  |
| go-vet | PASS  |
| go-race | PASS  |
| native-artifacts | PASS  |
| backend-wheel | PASS  |
| wheel-install | PASS  |
| ui-format-lint-types | PASS  |
| ui-tests | PASS ℹ tests 2 |
| care-frontend-tests | PASS ℹ tests 42 |
| ui-build | PASS  |

The suite passed 98 Django tests, ten independent wire tests, 12 Go tests with the race detector, 42 CARE frontend tests and two plugin frontend tests. The upstream frontend’s ESLint needed an 8 GiB Node heap and completed with zero errors and 176 warnings. [Release run](../evidence/clean-run.json)

The executable command, working directory, duration and exit status for each row are in the check report. The Django command includes this plugin’s tests and the pinned upstream specimen, service-request and diagnostic-report API tests. Go race tests include actual disk-growth failure, interrupted/repeated serial frames and restart recovery. Schema verification resolves the live plugin routes, validates example requests with their serializers, checks the OpenAPI document against the official 3.0 schema and compares the generated file to the release artifact. [Commands and results](../evidence/checks.json) · [Go race events](../evidence/go-race.jsonl) · [Frontend checks](../evidence/frontend-checks.json)

## Live acceptance

| Scenario | Result |
| --- | --- |
| CARE cancellation before dispatch suppresses work | PASS |
| Partial CBC and late analytes become a single preliminary CARE report | PASS |
| CARE cancellation after edge lease and before confirm yields zero wire bytes | PASS |
| Independent MLLP and serial test runs, facility approvals and activation | PASS |
| Proposed correction after clinical signature leaves values intact | PASS |
| Single-use enrollment and configuration over TLS | PASS |
| Real foreign facility accession and cross-facility operator requests disclose no work | PASS |
| CARE amendment after wire delivery before native ACK opens reconciliation | PASS |
| Unknown, partial and wrong specimen type yield no work | PASS |
| Explicit dispatch, instrument ACK and matched preliminary report | PASS |
| Barcode lookup, exact panel, correlated duplicate scans and measured latency | PASS |
| Offline query unavailability, durable control custody, crash and queue recovery | PASS |
| Analyzer retransmission and reused identity are distinguished | PASS |
| An operator reconciles an uncertain outcome and authorizes a new run identity | PASS |
| Authoritative service requests and collected specimens via CARE HTTP | PASS |
| Results-only chemistry via real PTY, durable frame ACK and clinical posting | PASS |
| Lost native push ACK holds work and preserves its delivery identity | PASS |

The timeline includes a genuinely lost push ACK, a held native ACK across a CARE amendment and a canceled claim before its first write. A replay with the same custody identity and analyzer retransmission are checked separately. The offline recovery sequence checks the local log for synthetic payload and credential markers. [Live results, timings and trace](../evidence/acceptance.json)

| Additional boundary | Result and evidence |
| --- | --- |
| Second site | PASS · Distinct facility, gateway, approved definition IDs and real CBC scan using the same profile. [Evidence](../evidence/second-site.json) |
| Interactive bench | PASS · After a gateway crash, a fresh scan, pushed order and chemistry run each generated its own preliminary CARE report. [Console run](../evidence/interactive.json) |
| Staff browser | PASS · Actual CARE login, facility navigation, operator actions and native preliminary report review. [Events](../evidence/frontend-operator.json) · [Recorded journey](../evidence/console-demo.mp4) |
| Restricted logs | PASS · Scan of synthetic markers and generated secrets in web, worker, UI and terminology process output. [Results](../evidence/log-check.json) |
| PostgreSQL restore | PASS · Verified 20 restored receipt hashes and 13 observation/mapping/order links in a separate database. [Results](../evidence/restore-check.json) |
| Authority journal | PASS · Reversed and reapplied migration 0003 on a PostgreSQL clone, checking trigger counts at each step. Concurrent refresh and cancellation/reactivation between polls were also exercised. [Clinical regressions](../evidence/clinical.json) |

## Measured workload

Sixteen sequential scans of the same eligible three-assay tube traversed TCP, the gateway, TLS and CARE. The measured median was **187.82 ms**, p95 was **430.88 ms**, and the maximum was **430.88 ms** against the synthetic profile’s **5000 ms** response deadline. For this sample size the nearest-rank p95 equals the maximum.

With the WAN interrupted the CBC delivered eight control messages. The harness terminated and restarted the agent before restoring connectivity. CARE’s worker classified all eight in **3.299 s** from reconnect, or **2.43 messages/s**. These values describe this loopback workload. Field latency and capacity require measurement on the intended hardware and network. [Benchmark inputs and assertions](../tests/acceptance/run.py)

## Care UI integration verification

The Care UI update passed a clean frontend dependency install, registry and redistribution checks, TypeScript, ESLint, Prettier and a production build. All 42 CARE frontend unit tests and both plugin tests passed. Twelve signed-in Chromium checks exercised the updated remote in the real facility shell. They covered all five sections at 390px, keyboard tabs, focus and dismissal for an authorized rerun, browser history, scope of the plugin stylesheet, tube lookup, provenance and the native preliminary report. [Commands and results](../evidence/care-ui.json) · [Browser checks](../evidence/frontend-operator.json) · [Desktop](../evidence/console-desktop.png) · [Mobile](../evidence/console-mobile.png)

## Qualification matrix

| Model and firmware | Direction and transport | Implemented | Simulator evidence | Bench evidence |
| --- | --- | --- | --- | --- |
| OHC Reference CBC / sim-1.0 | Inbound results, MLLP/TCP | Yes | Pass | Pending physical qualification |
| OHC Reference CBC / sim-1.0 | Barcode queries and replies, MLLP/TCP | Yes | Pass | Pending physical qualification |
| OHC Reference CBC / sim-1.0 | Pushed orders and correlated application ACKs, MLLP/TCP | Yes | Pass | Pending physical qualification |
| OHC Reference Chemistry / sim-1.0 | Inbound results, ASTM-style serial | Yes | Pass on PTY | Pending physical port and model qualification |
| OHC Reference Chemistry / sim-1.0 | Queries and pushed orders | Unsupported by profile | Outside profile | Outside profile |
| OEM models | Any direction | No qualified OEM release profiles | No OEM claim | Exact model, firmware and host mode required |

The two reference profiles support local pre-delivery withdrawal. A change after possible presentation opens reconciliation. Neither profile claims a qualified native cancel/update command. The backend gates live activation on qualified direction-specific profile evidence and signed commissioning records. The simulated gate requires a commissioning receipt and site approvals. [Wire contract and vectors](profiles.md) · [Bench sign-off](bench-signoff.md)

## Platform gates and integration fixes

Linux and Windows amd64 installer archives were built on Linux. The Linux binary ran throughout the clinical acceptance suite. The Cloud lab lacked systemd and Windows SCM. GitHub subsequently ran the service smoke test on native Ubuntu 24.04 and Windows Server 2025 runners at commit `48f1914`. Both passed the native build, tests, service installation, TLS enrollment, configuration exchange and stop/start using the saved credentials. Physical ports and exact analyzer firmware still require bench qualification. [GitHub run](https://github.com/ohcnetwork/care-lab-connect/actions/runs/47499501721) · [Recorded job results and Cloud probes](../evidence/agent-service.json) · [Artifact checksums](../evidence/agent-SHA256SUMS)

Integration tests exposed a cross-process PostgreSQL lock conflict, a query response parser mismatch, stale draft listeners during activation and a response-code error when withdrawing in-flight work. Fixes retain exact device evidence, require positive activation, resolve the correct native response and preserve a separate reconciliation case for any earlier send. Formatting, type and schema drift failures observed during implementation were corrected before the release run.

A separate interactive run exposed a Linux serial-port lock retained after a gateway process was killed while its instrument stayed powered. The Linux receiver now uses a file-description lock released by the kernel on process exit. The regression keeps the same pseudoterminal open, restarts the process, sends a new multi-frame chemistry result and verifies it against the corresponding CARE order. [Linux driver regression](../agent/serial_linux_test.go) · [Post-restart clinical evidence](../evidence/acceptance.json)
